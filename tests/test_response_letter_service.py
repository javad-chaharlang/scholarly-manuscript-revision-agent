from pathlib import Path

import pytest

from phase5_helpers import MANUSCRIPT, setup_approved_project
from phase7_helpers import make_ready_phase7_project
from scholarly_revision.workflows.revision_execution_workflow import apply_approved_revisions
from scholarly_revision.services.gap_analysis_service import write_json
from scholarly_revision.services.response_letter_service import (
    build_response_drafting_package, import_response_draft,
)


def test_drafting_package_preserves_exact_comment_and_blank_prose(tmp_path: Path) -> None:
    root = make_ready_phase7_project(tmp_path)
    package = build_response_drafting_package(root)
    assert package['entries'][0]['exact_comment'] == (
        'Please clarify the anonymous fixture scope.'
    )
    assert package['entries'][0]['author_response'] == ''
    assert package['scientific_prose_generated_by_deterministic_code'] is False


def test_missing_unknown_altered_and_false_claim_rejected(tmp_path: Path) -> None:
    root = make_ready_phase7_project(tmp_path)
    package = build_response_drafting_package(root)
    bad = root / 'working' / 'bad_response.json'
    write_json(bad, {'entries': []})
    with pytest.raises(ValueError, match='missing response'):
        import_response_draft(root, bad)
    package['entries'][0]['comment_id'] = 'R2-C01'
    write_json(bad, package)
    with pytest.raises(ValueError, match='unknown response'):
        import_response_draft(root, bad)
    package = build_response_drafting_package(root)
    package['entries'][0]['exact_comment'] = 'Altered.'
    write_json(bad, package)
    with pytest.raises(ValueError, match='altered'):
        import_response_draft(root, bad)
    package = build_response_drafting_package(root)
    package['entries'][0]['changes_made'] = 'A revision was completed.'
    write_json(bad, package)
    with pytest.raises(ValueError, match='ChangeLog IDs'):
        import_response_draft(root, bad)


def test_shared_action_context_and_strict_registry_rejections(tmp_path: Path) -> None:
    root = setup_approved_project(tmp_path)
    apply_approved_revisions(root, MANUSCRIPT)
    package = build_response_drafting_package(root)
    entries = {item['comment_id']: item for item in package['entries']}
    assert 'ACT-0006' in entries['R1-C01']['related_action_ids']
    assert 'ACT-0006' in entries['R2-C01']['related_action_ids']
    assert 'CHG-0006' in entries['R1-C01']['related_change_ids']
    assert entries['R1-C01']['highlight'] == 'YELLOW'
    assert entries['R2-C01']['highlight'] == 'BRIGHT_GREEN'

    bad = root / 'working' / 'bad_registry_response.json'
    entries['R1-C01']['related_change_ids'] = ['CHG-404']
    write_json(bad, package)
    with pytest.raises(ValueError, match='invalid ChangeLog'):
        import_response_draft(root, bad)
    package = build_response_drafting_package(root)
    package['entries'][0]['related_evidence_ids'] = ['EVIDENCE-404']
    package['entries'][0]['evidence_status'] = 'VERIFIED'
    write_json(bad, package)
    with pytest.raises(ValueError, match='missing or unverified evidence'):
        import_response_draft(root, bad)
    package = build_response_drafting_package(root)
    reviewer = next(item for item in package['entries'] if item['comment_id'] == 'R1-C01')
    reviewer['highlight'] = 'BRIGHT_GREEN'
    write_json(bad, package)
    with pytest.raises(ValueError, match='highlight'):
        import_response_draft(root, bad)


def test_manifest_reference_registry_is_authoritative_and_unapplied_draft_excluded(tmp_path):
    from scholarly_revision.services.config_loader import load_project_manifest, save_project_manifest
    from scholarly_revision.services.response_letter_service import load_response_sources, response_support_scope
    from scholarly_revision.services.gap_analysis_service import read_json
    root = setup_approved_project(tmp_path)
    apply_approved_revisions(root, MANUSCRIPT)
    manifest_path = root / 'config' / 'project_manifest.yaml'
    manifest = load_project_manifest(manifest_path)
    name = 'anonymous-references.json'
    inputs = manifest.input_files.model_copy(update={'reference_registry': name})
    save_project_manifest(manifest.model_copy(update={'input_files': inputs}), manifest_path)
    record = {'reference_id': 'REF-SYNTHETIC', 'title': 'Anonymous reference',
              'authors': ['Anonymous author'], 'reason_added': 'Synthetic fixture',
              'requested_by_comment_ids': ['R1-C01'], 'bibliographic_verified': True}
    write_json(root / 'input' / name, {'references': [record]})
    write_json(root / 'working' / 'reference_registry.json', [{'reference_id': 'REF-SHADOW'}])
    drafts_path = root / 'working' / 'revision_drafts.json'
    payload = read_json(drafts_path)
    # Exercise the read-only scope resolver, not a post-approval mutation authorization.
    for row in payload['drafts']:
        if row['draft']['draft_id'] in {'DRAFT-0001', 'DRAFT-0010'}:
            row['draft']['reference_ids'] = ['REF-SYNTHETIC']
    write_json(drafts_path, payload)
    sources = load_response_sources(root)
    assert [item['reference_id'] for item in sources['references']] == ['REF-SYNTHETIC']
    assert response_support_scope(sources, 'R1-C01')[1] == {'REF-SYNTHETIC'}
    assert response_support_scope(sources, 'R1-C02')[1] == set()
    assert response_support_scope(sources, 'R2-C01')[1] == set()
