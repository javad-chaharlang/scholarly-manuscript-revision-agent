from datetime import datetime, UTC
from pathlib import Path

import pytest

from phase5_helpers import make_phase5_project, complete_and_import_drafts, decide_all_drafts
from scholarly_revision.models.revision_draft import RevisionDraft
from scholarly_revision.services.gap_analysis_service import read_json, write_json
from scholarly_revision.services.linked_support_service import linked_support_snapshot
from scholarly_revision.services.comment_approval_service import (
    prepare_comment_approval, record_comment_approval_decision, validate_approved_support,
)
from scholarly_revision.workflows.revision_execution_workflow import (
    prepare_revision_drafts, import_completed_revision_drafts,
)


def evidence(status='VERIFIED'):
    return {'evidence_id': 'E-SYNTHETIC', 'evidence_type': 'synthetic',
            'title': 'Anonymous evidence', 'source_description': 'Anonymous test record',
            'related_comment_ids': ['R1-C01'], 'status': status,
            'verified_by': 'synthetic-reviewer' if status == 'VERIFIED' else None,
            'verified_at': datetime(2026, 1, 1, tzinfo=UTC).isoformat() if status == 'VERIFIED' else None}


def test_manual_import_rejects_unknown_evidence(tmp_path: Path):
    root = make_phase5_project(tmp_path, action_count=1)
    prepare_revision_drafts(root)
    payload = read_json(root / 'working' / 'revision_draft_template.json')
    payload['drafts'][0]['draft'].update(proposed_text='Anonymous change.', draft_status='DRAFTED',
                                         evidence_ids=['E-SYNTHETIC'])
    path = write_json(root / 'working' / 'completed.json', payload)
    with pytest.raises(ValueError, match='unknown evidence ID'):
        import_completed_revision_drafts(root, path)
    write_json(root / 'working' / 'evidence_records.json', [evidence()])
    assert import_completed_revision_drafts(root, path).draft_count == 1


@pytest.mark.parametrize('status', ['PROVIDED', 'VERIFIED'])
def test_linked_support_is_bound_to_package(tmp_path: Path, status: str):
    root = make_phase5_project(tmp_path, action_count=1)
    complete_and_import_drafts(root)
    decide_all_drafts(root)
    path = root / 'working' / 'revision_drafts.json'
    payload = read_json(path)
    payload['drafts'][0]['draft']['evidence_ids'] = ['E-SYNTHETIC']
    write_json(path, payload)
    draft = RevisionDraft.model_validate(payload['drafts'][0]['draft'])
    source = root / 'working' / 'evidence_records.json'
    write_json(source, [evidence(status)])
    snapshot = linked_support_snapshot(root, draft)
    assert snapshot['verified'] == (status == 'VERIFIED')
    prepare_comment_approval(root)
    records = read_json(root / 'working' / 'comment_approval_working.json')['records']
    if status == 'PROVIDED':
        with pytest.raises(ValueError, match='verified linked support'):
            record_comment_approval_decision(root, comment_id='R1-C01', proposed_response='Synthetic.',
                decision='APPROVE_PACKAGE', decision_maker='synthetic-author', approved_draft_ids=[draft.draft_id])
        return
    bundle = None
    for record in records:
        _, bundle = record_comment_approval_decision(root, comment_id=record['comment_id'],
            proposed_response='Synthetic.', decision='APPROVE_PACKAGE', decision_maker='synthetic-author',
            approved_draft_ids=[draft.draft_id] if record['comment_id']=='R1-C01' else [])
    assert bundle is not None
    validate_approved_support(root, bundle, [draft])
    write_json(source, [dict(evidence(), title='Changed synthetic evidence')])
    with pytest.raises(ValueError, match='support changed'):
        validate_approved_support(root, bundle, [draft])


@pytest.mark.parametrize('mutation', ['changed', 'missing', 'outside'])
def test_declared_evidence_source_changes_invalidate_approval(tmp_path, mutation):
    from scholarly_revision.services.linked_support_service import support_inventory
    root = make_phase5_project(tmp_path, action_count=1)
    complete_and_import_drafts(root)
    decide_all_drafts(root)
    path = root / 'working' / 'revision_drafts.json'
    payload = read_json(path)
    payload['drafts'][0]['draft']['evidence_ids'] = ['E-SYNTHETIC']
    write_json(path, payload)
    draft = RevisionDraft.model_validate(payload['drafts'][0]['draft'])
    source = root / 'input' / 'synthetic-evidence.txt'
    source.write_text('anonymous synthetic evidence', encoding='utf-8')
    record = dict(evidence(), source_path='input/synthetic-evidence.txt')
    registry = root / 'working' / 'evidence_records.json'
    write_json(registry, [record])
    snapshot = linked_support_snapshot(root, draft)
    assert snapshot['verified']
    assert snapshot['records'][0]['source_status'] == 'PRESENT'
    assert len(snapshot['records'][0]['source_sha256']) == 64
    assert support_inventory(root)[0]['verified']
    prepare_comment_approval(root)
    bundle = None
    for item in read_json(root / 'working' / 'comment_approval_working.json')['records']:
        _, bundle = record_comment_approval_decision(root, comment_id=item['comment_id'],
            proposed_response='Synthetic.', decision='APPROVE_PACKAGE', decision_maker='synthetic-author',
            approved_draft_ids=[draft.draft_id] if item['comment_id']=='R1-C01' else [])
    assert bundle is not None
    validate_approved_support(root, bundle, [draft])
    if mutation == 'changed':
        source.write_text('changed anonymous evidence', encoding='utf-8')
    elif mutation == 'missing':
        source.unlink()
        assert not support_inventory(root)[0]['verified']
    else:
        outside = tmp_path / 'outside.txt'
        outside.write_text('outside project synthetic test', encoding='utf-8')
        write_json(registry, [dict(record, source_path=str(outside))])
        assert support_inventory(root)[0]['source_status'] == 'OUTSIDE_PROJECT'
    with pytest.raises(ValueError, match='support changed'):
        validate_approved_support(root, bundle, [draft])


@pytest.mark.parametrize('source_path', ['../outside.txt', 'input/../../outside.txt'])
def test_evidence_lexical_traversal_is_refused_before_hashing(tmp_path, monkeypatch, source_path):
    from scholarly_revision.models.evidence import EvidenceRecord
    from scholarly_revision.services import linked_support_service as support
    root = tmp_path / 'project'
    root.mkdir()
    def unexpected_hash(path):
        pytest.fail('must not hash a source outside the project')
    monkeypatch.setattr(support, 'sha256_file', unexpected_hash)
    record = EvidenceRecord.model_validate(dict(evidence(), source_path=source_path))
    assert support._evidence_source(root, record) == {'source_status': 'OUTSIDE_PROJECT'}


@pytest.mark.parametrize('target_inside', [True, False])
def test_evidence_symlink_directory_is_refused_before_hashing(tmp_path, monkeypatch, target_inside):
    from scholarly_revision.models.evidence import EvidenceRecord
    from scholarly_revision.services import linked_support_service as support
    root = tmp_path / 'project'
    root.mkdir()
    target = (root if target_inside else tmp_path) / 'source-directory'
    target.mkdir()
    (target / 'anonymous.txt').write_text('synthetic evidence', encoding='utf-8')
    try:
        (root / 'linked').symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('symlinks unavailable on this host')
    def unexpected_hash(path):
        pytest.fail('must not hash a symlinked source')
    monkeypatch.setattr(support, 'sha256_file', unexpected_hash)
    record = EvidenceRecord.model_validate(dict(evidence(), source_path='linked/anonymous.txt'))
    assert support._evidence_source(root, record) == {'source_status': 'SYMLINK_REFUSED'}
