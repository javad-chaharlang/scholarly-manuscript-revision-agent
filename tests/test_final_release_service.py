from pathlib import Path

from phase7_helpers import make_ready_phase7_project
from scholarly_revision.models.release import ConsistencyFinding
from scholarly_revision.services.gap_analysis_service import read_json
from scholarly_revision.services.final_release_service import evaluate_final_release


def test_ready_and_blocker_logic(tmp_path: Path) -> None:
    root = make_ready_phase7_project(tmp_path)
    assert evaluate_final_release(root).readiness.value == 'READY'
    blocker = ConsistencyFinding(
        finding_id='CONS-X', category='CHANGE_CLAIM', severity='BLOCKER',
        description='False claimed revision.',
    )
    assert evaluate_final_release(root, [blocker]).readiness.value == 'BLOCKED'


def test_ready_with_warnings_requires_explicit_approval(tmp_path: Path) -> None:
    root = make_ready_phase7_project(tmp_path)
    warning = ConsistencyFinding(
        finding_id='CONS-W', category='ARTIFACT', severity='MINOR',
        description='Anonymous non-blocking warning.',
    )
    approved = read_json(root / 'audit' / 'final_release_approval.json')
    report = evaluate_final_release(root, [warning], final_approval=approved)
    assert report.readiness.value == 'READY_WITH_WARNINGS'
    assert report.release_permitted


def test_missing_visual_rendering_records_manual_qa_gate(tmp_path: Path) -> None:
    root = make_ready_phase7_project(tmp_path)
    visual_path = root / 'audit' / 'visual_inspection.json'
    visual_path.unlink()
    (root / 'audit' / 'manual_visual_qa_decisions.json').unlink()
    report = evaluate_final_release(root)
    visual = read_json(visual_path)
    assert report.readiness.value == 'NOT_READY'
    assert not report.release_permitted
    assert visual['status'] == 'MANUAL_VISUAL_QA_REQUIRED'
    assert visual['passed'] is False
    check = next(
        item for item in report.checklist.checks
        if item.category == 'rendered Word documents visually inspected'
    )
    assert check.notes == 'MANUAL_VISUAL_QA_REQUIRED'


def test_legacy_qa_report_without_project_snapshot_cannot_release(tmp_path):
    from scholarly_revision.services.gap_analysis_service import write_json
    root = make_ready_phase7_project(tmp_path)
    path = root / 'audit' / 'scientific_qa_report.json'
    payload = read_json(path)
    payload['source_hashes'] = {key: value for key, value in payload['source_hashes'].items()
                                if not key.startswith('project/')}
    write_json(path, payload)
    report = evaluate_final_release(root)
    check = next(item for item in report.checklist.checks
                 if item.category == 'scientific QA readiness acceptable')
    assert not check.passed
    assert check.notes == 'STALE_QA_SOURCE_SNAPSHOT'
    assert not report.release_permitted


def test_missing_or_mismatched_artifact_hashes_require_new_approval(tmp_path):
    root = make_ready_phase7_project(tmp_path)
    approval = read_json(root / 'audit' / 'final_release_approval.json')
    legacy = {key: value for key, value in approval.items() if key != 'artifact_sha256'}
    stale = {**approval, 'artifact_sha256': {**approval['artifact_sha256'],
                                             'Revision_Master.xlsx': '0' * 64}}
    for record in (legacy, stale):
        report = evaluate_final_release(root, final_approval=record)
        assert not report.final_author_approved
        assert not report.release_permitted
        check = next(c for c in report.checklist.checks
                     if c.category == 'final human release approval recorded')
        assert check.notes == 'FRESH_ARTIFACT_BOUND_FINAL_APPROVAL_REQUIRED'
    assert evaluate_final_release(root, final_approval=approval).release_permitted
