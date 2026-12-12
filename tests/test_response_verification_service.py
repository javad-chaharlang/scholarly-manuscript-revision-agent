from pathlib import Path

from docx import Document

from phase7_helpers import make_ready_phase7_project
from scholarly_revision.models.response_package import (
    EvidenceStatus, LocationStatus, ResponseEntry, ResponsePackage, ResponseStatus,
)
from scholarly_revision.services.gap_analysis_service import read_json
from scholarly_revision.services.response_verification_service import verify_response_package


def test_verified_ready_response_passes(tmp_path: Path) -> None:
    root = make_ready_phase7_project(tmp_path)
    result = verify_response_package(
        root, response_letter=root / 'outputs' / 'Response_to_Reviewers.docx'
    )
    assert result.passed
    assert result.verified_count == 1


def test_invalid_page_location_and_missing_evidence_block(tmp_path: Path) -> None:
    root = make_ready_phase7_project(tmp_path)
    package = ResponsePackage.model_validate(
        read_json(root / 'working' / 'response_package.json')
    )
    entry = ResponseEntry.model_validate({
        **package.entries[0].model_dump(mode='python'),
        'response_status': ResponseStatus.APPROVED,
        'verified_locations': ['Page 9, Lines 3-4'],
        'location_status': LocationStatus.PAGE_AND_LINES_VERIFIED,
        'related_evidence_ids': ['EVIDENCE-404'],
        'evidence_status': EvidenceStatus.VERIFIED,
    })
    section = package.sections[0].model_copy(update={'entries': [entry]})
    changed = ResponsePackage.model_validate({
        **package.model_dump(mode='python'),
        'sections': [section], 'package_status': ResponseStatus.DRAFTED,
    })
    result = verify_response_package(root, changed)
    codes = {item['code'] for item in result.issues}
    assert {'INVALID_LOCATION', 'MISSING_EVIDENCE'} <= codes
    assert not result.passed


def test_docx_response_field_mismatch_blocks_verification(tmp_path: Path) -> None:
    root = make_ready_phase7_project(tmp_path)
    path = root / 'outputs' / 'Response_to_Reviewers.docx'
    document = Document(path)
    response_table = next(table for table in document.tables if len(table.rows) == 5)
    response_table.rows[1].cells[0].text = (
        "Author's response:\nAltered response text."
    )
    document.save(path)
    result = verify_response_package(root, response_letter=path)
    assert 'DOCX_AUTHOR_RESPONSE_MISMATCH' in {
        item['code'] for item in result.issues
    }
    assert not result.passed


def test_response_report_rejects_changed_source_and_disables_release(tmp_path: Path) -> None:
    from scholarly_revision.services.response_verification_service import response_report_current
    from scholarly_revision.services.final_release_service import evaluate_final_release
    from scholarly_revision.services.gap_analysis_service import write_json
    root = make_ready_phase7_project(tmp_path)
    report = read_json(root / 'audit' / 'response_verification_report.json')
    assert response_report_current(root, report)
    plan_path = root / 'working' / 'revision_plan.json'
    plan = read_json(plan_path)
    plan['synthetic_note'] = 'Changed after verification.'
    write_json(plan_path, plan)
    assert not response_report_current(root, report)
    assert not evaluate_final_release(root).release_permitted
    result = verify_response_package(root, response_letter=root / 'outputs' / 'Response_to_Reviewers.docx')
    assert not result.passed
    assert 'STALE_RESPONSE_SOURCES' in {issue['code'] for issue in result.issues}


def test_response_report_rejects_changed_downloadable_docx(tmp_path: Path) -> None:
    from scholarly_revision.services.response_verification_service import response_report_current
    root = make_ready_phase7_project(tmp_path)
    report = read_json(root / 'audit' / 'response_verification_report.json')
    assert response_report_current(root, report)
    path = root / 'outputs' / 'Response_to_Reviewers.docx'
    document = Document(path)
    document.add_paragraph('Changed synthetic content.')
    document.save(path)
    assert not response_report_current(root, report)


def test_response_snapshot_tracks_declared_evidence_bytes(tmp_path):
    from scholarly_revision.services.gap_analysis_service import write_json
    from scholarly_revision.services.response_letter_service import response_source_hashes
    from scholarly_revision.services.response_verification_service import response_report_current
    from scholarly_revision.services.final_release_service import evaluate_final_release
    def prepare_evidence(root: Path) -> None:
        source = root / 'input' / 'anonymous-evidence.txt'
        source.write_text('anonymous fixture', encoding='utf-8')
        write_json(root / 'working' / 'evidence_records.json', {'evidence_records': [{
            'evidence_id': 'E-SYN', 'evidence_type': 'synthetic', 'title': 'Anonymous evidence',
            'source_path': 'input/anonymous-evidence.txt', 'source_description': 'Synthetic fixture',
            'status': 'VERIFIED', 'verified_by': 'anonymous-reviewer', 'verified_at': '2030-01-01T00:00:00Z',
        }]})
    root = make_ready_phase7_project(tmp_path, before_response=prepare_evidence)
    source = root / 'input' / 'anonymous-evidence.txt'
    report = read_json(root / 'audit' / 'response_verification_report.json')
    assert response_report_current(root, report)
    assert 'evidence-source/E-SYN' in response_source_hashes(root)
    source.write_text('changed anonymous fixture', encoding='utf-8')
    assert not response_report_current(root, report)
    assert not evaluate_final_release(root).release_permitted


def test_existing_response_letter_cannot_be_overwritten(tmp_path):
    import pytest
    from scholarly_revision.workflows.finalization_workflow import generate_response_letter
    from scholarly_revision.services.response_verification_service import response_report_current
    root = make_ready_phase7_project(tmp_path)
    paths = [root / 'outputs' / 'Response_to_Reviewers.docx',
             root / 'working' / 'response_package.json',
             root / 'audit' / 'response_verification_report.json']
    original = [path.read_bytes() for path in paths]
    with pytest.raises(FileExistsError, match='response letter already exists'):
        generate_response_letter(root, root / 'working' / 'completed_response.json')
    assert [path.read_bytes() for path in paths] == original
    assert response_report_current(root, read_json(paths[2]))
