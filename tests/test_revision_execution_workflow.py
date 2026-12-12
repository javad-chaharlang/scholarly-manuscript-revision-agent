from hashlib import sha256
from pathlib import Path

from openpyxl import load_workbook

from phase5_helpers import MANUSCRIPT, setup_approved_project
from scholarly_revision.services.gap_analysis_service import read_json
from scholarly_revision.workflows.revision_execution_workflow import (
    apply_approved_revisions,
    verify_revision_outputs,
)


def test_end_to_end_applies_only_six_approved_texts(tmp_path: Path) -> None:
    root = setup_approved_project(tmp_path)
    source_before = sha256(MANUSCRIPT.read_bytes()).hexdigest()
    result = apply_approved_revisions(root, MANUSCRIPT)
    assert result.applied_change_count == 6
    assert result.blocked_change_count == 4
    assert result.output_version == 'v002'
    assert sha256(MANUSCRIPT.read_bytes()).hexdigest() == source_before
    report = verify_revision_outputs(root, MANUSCRIPT)
    assert report['passed']

    changes = read_json(root / 'audit' / 'change_log.json')['changes']
    assert len(changes) == 6
    assert {item['highlight'] for item in changes} == {
        'YELLOW', 'BRIGHT_GREEN', 'VIOLET'
    }
    workbook = load_workbook(root / 'outputs' / 'Revision_Master.xlsx')
    metrics = {
        workbook['Dashboard'].cell(row, 1).value:
        workbook['Dashboard'].cell(row, 2).value
        for row in range(1, workbook['Dashboard'].max_row + 1)
    }
    assert metrics['Changes applied'] == 6
    assert metrics['Changes blocked'] == 4
    assert workbook['Change_Log'].max_row == 7


def test_stale_approved_target_stops_without_output(tmp_path: Path) -> None:
    root = setup_approved_project(tmp_path)
    payload = read_json(root / 'working' / 'revision_drafts.json')
    payload['drafts'][0]['draft']['original_text_hash'] = 'f' * 64
    from scholarly_revision.services.gap_analysis_service import write_json
    write_json(root / 'working' / 'revision_drafts.json', payload)
    import pytest
    with pytest.raises(ValueError, match='changed after researcher approval'):
        apply_approved_revisions(root, MANUSCRIPT)
    assert not (root / 'outputs' / 'Revised_Manuscript_Highlighted.docx').exists()


def test_downloadable_manuscripts_must_match_immutable_versions(tmp_path: Path) -> None:
    import pytest
    from docx import Document
    from scholarly_revision.tools.docx_clean_copy import create_clean_copy
    root = setup_approved_project(tmp_path)
    result = apply_approved_revisions(root, MANUSCRIPT)
    document = Document(result.highlighted_path)
    document.add_paragraph('Unapproved synthetic addition.')
    document.save(result.highlighted_path)
    result.clean_path.unlink()
    create_clean_copy(result.highlighted_path, result.clean_path)
    with pytest.raises(ValueError, match='downloadable_outputs_match_versions'):
        verify_revision_outputs(root, MANUSCRIPT)
    report = read_json(root / 'audit' / 'revision_output_verification_report.json')
    assert report['checks']['highlighted_clean_package_equivalent']
    assert report['checks']['output_hashes_exist_and_match']
    assert not report['checks']['downloadable_outputs_match_versions']
