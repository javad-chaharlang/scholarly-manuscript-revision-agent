
from hashlib import sha256

import pytest
from openpyxl import load_workbook

from phase5_helpers import make_phase5_project, complete_and_import_drafts, decide_all_drafts, MANUSCRIPT
from scholarly_revision.models.project_state import ProjectState
from scholarly_revision.services.comment_approval_service import (
    APPROVAL_WORKING, APPROVAL_PACKET, build_comment_approval_template, review_record_fingerprint,
)
from scholarly_revision.services.gap_analysis_service import read_json
from scholarly_revision.services.orchestrator_service import OrchestratorService
from scholarly_revision.services.project_state_service import ProjectStateService


def test_true_empty_inventory_cannot_prepare_response_only(tmp_path):
    root = make_phase5_project(tmp_path)
    comments = read_json(root / 'working' / 'reviewer_comments.json')
    with pytest.raises(ValueError, match='non-empty drafts list'):
        build_comment_approval_template({'drafts': []}, comments, project_root=root)
    assert not (root / 'working' / APPROVAL_WORKING).exists()


def test_complete_named_exact_responses_without_selected_edits_do_not_advance(tmp_path):
    root = make_phase5_project(tmp_path)
    complete_and_import_drafts(root)
    decide_all_drafts(root)
    actor = 'Anonymous Synthetic Researcher'
    states = ProjectStateService(root)
    states.initialize(root.name, actor=actor)
    for target in (
        ProjectState.INTAKE_PENDING, ProjectState.GAP_ANALYSIS_PENDING,
        ProjectState.PLAN_APPROVAL, ProjectState.REVISION_DRAFTING,
        ProjectState.TEXT_APPROVAL,
    ):
        states.transition(target, action='synthetic-setup', actor=actor)
    orchestrator = OrchestratorService(tmp_path / 'private-workspaces')
    orchestrator.registry.register(root, ProjectState.TEXT_APPROVAL, project_id=root.name)
    original = root / 'input' / MANUSCRIPT.name
    original_digest = sha256(original.read_bytes()).hexdigest()
    assert original_digest == sha256(MANUSCRIPT.read_bytes()).hexdigest()
    orchestrator.prepare_comment_approval(root, actor=actor)
    working = root / 'working' / APPROVAL_WORKING
    proposal = read_json(working)
    expected = {}
    for idx, record in enumerate(proposal['records']):
        comment_id = record['comment_id']
        expected[comment_id] = f'Exact offline synthetic response to {comment_id}; no manuscript change requested in this test.'
        kwargs = dict(
            comment_id=comment_id, proposed_response=expected[comment_id],
            decision='APPROVE_PACKAGE', decision_maker=actor, actor=actor,
            approved_draft_ids=[], author_note='Test-only explicit response approval; no edit selected.',
            expected_review_hash=review_record_fingerprint(record),
        )
        if idx + 1 == len(proposal['records']):
            with pytest.raises(ValueError, match='no exact draft was approved'):
                orchestrator.record_comment_approval(root, **kwargs)
        else:
            assert orchestrator.record_comment_approval(root, **kwargs).state is ProjectState.TEXT_APPROVAL
    stored = read_json(working)['records']
    assert {x['comment_id']: x['approved_response'] for x in stored} == expected
    assert all(x['decision_maker'] == actor and not x['approved_draft_ids'] for x in stored)
    assert len(read_json(root / 'audit' / 'comment_approval_history.json')['decisions']) == len(expected)
    assert not (root / 'working' / APPROVAL_PACKET).exists()
    assert not (root / 'audit' / 'comment_approval_completion.json').exists()
    assert not (root / 'outputs' / 'Revised_Manuscript_Clean.docx').exists()
    assert not (root / 'outputs' / 'Revised_Manuscript_Highlighted.docx').exists()
    assert not orchestrator.available_actions(root)['apply_revisions']
    assert states.load().state is ProjectState.TEXT_APPROVAL
    assert sha256(original.read_bytes()).hexdigest() == original_digest
    with pytest.raises(ValueError, match='invalid'):
        orchestrator.apply_revisions(root, actor=actor)
    book = load_workbook(root / 'outputs' / 'Revision_Master.xlsx')
    assert 'Response_Map' in book.sheetnames


@pytest.mark.parametrize('mode', (
    'absent', 'explicit', 'modified', 'noreason', 'apply', 'collision', 'tampered_original',
    'altered_receipt', 'missing_timeline', 'symlink_alias', 'interrupt', 'partial_conflict',
    'interrupt_before_receipt', 'process_exit', 'stale_output', 'w08', 'w09',
))
def test_single_clarification_response_only_gate(tmp_path, mode):
    from pathlib import Path
    from docx import Document
    from scholarly_revision.services.orchestrator_service import NewProjectRequest
    from scholarly_revision.services.gap_analysis_service import write_json

    ask = 'Can you state the existing scale units in your response?'
    quote = 'The tabulated scale uses arbitrary units.'
    manuscript = tmp_path / 'anonymous.docx'
    doc = Document()
    doc.add_heading('Anonymous Workbook Scale', 0)
    doc.add_heading('Methods', 1)
    doc.add_paragraph(quote)
    doc.save(manuscript)
    reviewers = tmp_path / 'reviewers.docx'
    doc = Document()
    doc.add_heading('Reviewer 1', 1)
    doc.add_paragraph(f'Comment 1: {ask}')
    doc.save(reviewers)
    actor = 'Anonymous Synthetic Researcher'
    workspace = tmp_path / 'projects'
    studio = OrchestratorService(workspace)
    state = studio.create_project(NewProjectRequest(
        workspace_root=workspace, project_name='Synthetic response-only contract',
        manuscript_id='SYNTHETIC-NO-EDIT', manuscript_title='Anonymous Workbook Scale',
        journal='Synthetic Journal', revision_round=1, reviewer_count=1,
        manuscript_language='English', response_language='English', citation_style='numeric',
        result_status='DRAFT', reviewer_file=reviewers, manuscript_file=manuscript,
    ), actor=actor)
    root = Path(studio.registry.get(state.project_id).project_root)
    assert state.state is ProjectState.GAP_ANALYSIS_PENDING
    prepared = studio.prepare_gap_analysis(root, actor=actor)
    payload = read_json(prepared.gap_analysis_template_path)
    assert len(payload['assessments']) == 1
    assessment = payload['assessments'][0]
    assert assessment['comment_id'] == 'R1-C01' and assessment['original_comment'] == ask
    evidence = next(x for x in payload['manuscript_structural_elements'] if x['text'] == quote)
    assessment.update(
        coverage_status='FULLY_ADDRESSED',
        interpretation='Respond from the existing Methods paragraph; no paper change is needed.',
        manuscript_evidence=[{
            'evidence_id': 'EVID-SYN-01', 'element_ids': [evidence['element_id']],
            'description': quote, 'status': 'VERIFIED', 'location': 'Methods',
            'location_verified': True,
        }],
        author_decision_required=True, manual_review_required=False,
        verification_status='VERIFIED', target_sections=['Methods'],
        target_objects=[evidence['element_id']],
    )
    if mode != 'absent':
        assessment['action_proposals'] = [{
            'change_type': 'RESPONSE_ONLY', 'target_section': 'Methods',
            'proposed_revision_summary': 'Explain existing units in the reply without editing.',
            'rationale': 'The original already defines them exactly.',
        }]
    path = write_json(root / 'working' / 'synthetic_completed_gap.json', payload)
    result = studio.import_gap_analysis(root, path, actor=actor)
    if mode != 'absent':
        assert result.action_count == 1 and result.approval_gate_status == 'READY_FOR_REVIEW'
        plan = read_json(result.revision_plan_path)
        action_id = plan['actions'][0]['action_id']
        assert not studio.available_actions(root)['prepare_response_only_review']
        with pytest.raises(ValueError, match='invalid'):
            studio.prepare_response_only_review(root, actor=actor)
        if mode == 'noreason':
            with pytest.raises(ValueError, match='prerequisite'):
                studio.record_plan_decision(root, action_id=action_id, decision='APPROVE',
                                            decision_maker=actor, actor=actor)
            assert studio.resume(state.project_id).state is ProjectState.PLAN_APPROVAL
            assert read_json(result.revision_plan_path) == plan
            assert not (root / 'audit' / 'response_only_plan_approval.json').exists()
            return
        approved = studio.record_plan_decision(
            root, action_id=action_id, decision='APPROVE', decision_maker=actor,
            actor=actor, author_note='Explicitly approve explanation from the existing Methods paragraph.',
        )
        assert approved.state is ProjectState.REVISION_DRAFTING
        gate = read_json(root / 'audit' / 'response_only_plan_approval.json')
        assert gate['exact_response_approval_granted'] is False
        assert studio.available_actions(root)['prepare_response_only_review']
        assert not studio.available_actions(root)['prepare_revision_drafts']
        with pytest.raises(ValueError, match='cannot authorize'):
            studio.prepare_revision_drafts(root, actor=actor)
        if mode == 'modified':
            plan = read_json(result.revision_plan_path)
            plan['actions'][0]['rationale'] = 'Changed after exact named W05 approval.'
            write_json(result.revision_plan_path, plan)
            with pytest.raises(ValueError, match='differ from the approved'):
                studio.prepare_response_only_review(root, actor=actor)
            assert not (root / 'working' / 'response_only_review.json').exists()
            return
        unsigned = read_json(studio.prepare_response_only_review(root, actor=actor))
        assert unsigned['records'][0]['exact_comment'] == ask
        assert unsigned['records'][0]['researcher_approval'] is None
        assert unsigned['records'][0]['exact_response'] is None
        assert unsigned['approved_response_count'] == 0
        assert studio.resume(state.project_id).state is ProjectState.TEXT_APPROVAL
        assert not studio.available_actions(root)['record_comment_approval']
        assert not studio.available_actions(root)['apply_revisions']
        assert not (root / 'working' / 'revision_drafts.json').exists()
        assert not (root / 'outputs' / 'Revised_Manuscript_Clean.docx').exists()
        assert (root / 'input' / manuscript.name).read_bytes() == manuscript.read_bytes()
        kwargs = dict(actor=actor, decision_maker=actor, rationale='Exact synthetic explanation approved.')
        with pytest.raises(ValueError, match='absent'):
            studio.approve_response_only_exact_responses(root, reviewed_sha256='0'*64, **kwargs)
        with pytest.raises(ValueError, match='per comment'):
            studio.prepare_response_only_exact_responses(root, responses={}, actor=actor)
        exact_response = 'The original Methods section states that units are arbitrary.\nNo edit was made.'
        candidate = studio.prepare_response_only_exact_responses(
            root, responses={'R1-C01': exact_response}, actor=actor,
        )
        assert not (root / 'audit' / 'response_only_response_approval.json').exists()
        with pytest.raises(ValueError, match='fingerprint'):
            studio.approve_response_only_exact_responses(root, reviewed_sha256='0'*64, **kwargs)
        digest = sha256(candidate.read_bytes()).hexdigest()
        with pytest.raises(ValueError, match='named researcher'):
            studio.approve_response_only_exact_responses(
                root, reviewed_sha256=digest, actor=actor,
                decision_maker='Other Synthetic Actor', rationale='Changed identity.',
            )
        receipt_path = studio.approve_response_only_exact_responses(root, reviewed_sha256=digest, **kwargs)
        receipt = read_json(receipt_path)
        assert receipt['records'][0]['exact_response'] == exact_response
        assert receipt['records'][0]['exact_response_sha256'] == sha256(exact_response.encode()).hexdigest()
        assert receipt['reviewed_responses_sha256'] == digest
        assert not receipt['manuscript_edit_authorized']
        assert studio.approve_response_only_exact_responses(root, reviewed_sha256=digest, **kwargs) == receipt_path
        assert studio.resume(state.project_id).state is ProjectState.TEXT_APPROVAL
        assert not studio.available_actions(root)['apply_revisions']
        assert not (root / 'outputs' / 'Revised_Manuscript_Clean.docx').exists()
        if mode == 'explicit':
            return
        from scholarly_revision.services import response_only_application_service as application
        original = (root / 'input' / manuscript.name)
        original_data = original.read_bytes()
        clean = root / 'outputs' / 'Revised_Manuscript_Clean.docx'
        sibling = root / 'outputs' / 'unrelated.offline-test'
        sibling.write_bytes(b'outside the response-only artifact inventory')
        if mode == 'collision':
            clean.write_bytes(b'unrelated pre-existing output')
            with pytest.raises(ValueError, match='unowned'):
                studio.apply_response_only_outputs(root, actor=actor)
            assert clean.read_bytes() == b'unrelated pre-existing output'
            assert not (root / application.INTENT_FILE).exists()
            return
        if mode == 'tampered_original':
            original.write_bytes(original_data + b'different-original')
            with pytest.raises(ValueError, match='reviewed manuscript'):
                studio.apply_response_only_outputs(root, actor=actor)
            assert original.read_bytes() == original_data + b'different-original'
            assert not clean.exists() and not (root / application.INTENT_FILE).exists()
            return
        if mode == 'altered_receipt':
            receipt['rationale'] += ' Modified after the audit event.'
            write_json(receipt_path, receipt)
            with pytest.raises(ValueError, match='exact named W06 audit event'):
                studio.apply_response_only_outputs(root, actor=actor)
            assert not clean.exists() and not (root / application.INTENT_FILE).exists()
            return
        if mode == 'missing_timeline':
            timeline = root / 'audit' / 'project_timeline.jsonl'
            timeline.write_text('\n'.join(
                line for line in timeline.read_text().splitlines()
                if application.APPROVAL_EVENT not in line
            ) + '\n')
            with pytest.raises(ValueError, match='exact named W06 audit event'):
                studio.apply_response_only_outputs(root, actor=actor)
            assert not clean.exists() and not (root / application.INTENT_FILE).exists()
            return
        if mode == 'symlink_alias':
            foreign = tmp_path / 'unrelated-original.docx'
            foreign.write_bytes(b'do not overwrite')
            clean.symlink_to(foreign)
            with pytest.raises(ValueError, match='symbolic link'):
                studio.apply_response_only_outputs(root, actor=actor)
            assert clean.is_symlink() and foreign.read_bytes() == b'do not overwrite'
            assert not (root / application.INTENT_FILE).exists()
            return
        earlier_alias = root / 'outputs' / 'Revised_Manuscript_Highlighted.docx'
        if mode in {'interrupt', 'partial_conflict', 'interrupt_before_receipt'}:
            original_publish = application._publish
            def fail_publish(path, data):
                if path.name == (Path(application.VERIFICATION_FILE).name if mode == 'interrupt_before_receipt' else clean.name):
                    raise OSError('Synthetic interrupted artifact publication')
                return original_publish(path, data)
            from unittest.mock import patch
            with patch.object(application, '_publish', fail_publish):
                with pytest.raises(OSError, match='Synthetic interrupted'):
                    studio.apply_response_only_outputs(root, actor=actor)
            assert studio.resume(state.project_id).state is ProjectState.TEXT_APPROVAL
            assert (root / application.INTENT_FILE).is_file()
            assert not (root / application.VERIFICATION_FILE).exists()
            assert earlier_alias.read_bytes() == original_data
            assert clean.exists() is (mode == 'interrupt_before_receipt')
            if mode == 'partial_conflict':
                clean.write_bytes(b'recovery must not overwrite foreign bytes')
                with pytest.raises(ValueError, match='differs from transaction'):
                    studio.apply_response_only_outputs(root, actor=actor)
                assert clean.read_bytes() == b'recovery must not overwrite foreign bytes'
                assert not (root / application.VERIFICATION_FILE).exists()
                return
        if mode == 'process_exit':
            import subprocess
            import sys
            cli = '''
import os, sys
from pathlib import Path
from scholarly_revision.services import response_only_application_service as application
from scholarly_revision.services.orchestrator_service import OrchestratorService
root, workspace, actor = sys.argv[1:]
publish = application._publish
def publish_and_exit(path, payload):
    result = publish(path, payload)
    if path.name == 'Revised_Manuscript_Highlighted.docx':
        os._exit(73)
    return result
application._publish = publish_and_exit
OrchestratorService(Path(workspace)).apply_response_only_outputs(Path(root), actor=actor)
'''
            p = subprocess.run([sys.executable, '-c', cli, str(root), str(workspace), actor],
                               capture_output=True, check=False, timeout=30)
            assert p.returncode == 73, p.stderr.decode()
            assert (root / application.INTENT_FILE).is_file()
            assert earlier_alias.read_bytes() == original_data
            assert not clean.exists() and not (root / application.VERIFICATION_FILE).exists()
            assert studio.resume(state.project_id).state is ProjectState.TEXT_APPROVAL
        output_receipt = studio.apply_response_only_outputs(root, actor=actor)
        verified = read_json(output_receipt)
        assert verified['verified'] and not verified['final_release_approved']
        assert verified['applied_change_count'] == 0
        assert [k for k in verified['artifact_sha256'] if k.endswith('.docx')]
        assert sum(k.endswith('.docx') for k in verified['artifact_sha256']) == 5
        for k, expected_hash in verified['artifact_sha256'].items():
            assert sha256((root / k).read_bytes()).hexdigest() == expected_hash
            if k.endswith('.docx'):
                assert (root / k).read_bytes() == original_data
        assert earlier_alias.read_bytes() == clean.read_bytes() == original.read_bytes() == original_data
        assert sibling.read_bytes() == b'outside the response-only artifact inventory'
        assert read_json(root / 'audit' / 'change_log.json')['changes'] == []
        assert studio.resume(state.project_id).state is ProjectState.SCIENTIFIC_QA
        assert not studio.available_actions(root)['apply_revisions']
        assert not (root / 'working' / 'revision_drafts.json').exists()
        if mode == 'stale_output':
            clean.write_bytes(original_data + b'modified')
            with pytest.raises(ValueError, match='differs from transaction'):
                studio.run_scientific_qa(root, actor=actor)
            assert not (root / 'audit' / 'scientific_qa_report.json').exists()
        if mode in {'w08', 'w09'}:
            actual_qa = studio.run_scientific_qa(root, actor=actor)
            h = actual_qa.report.source_hashes
            assert h['project/response_only_verification'] == sha256(output_receipt.read_bytes()).hexdigest()
            assert h['project/response_only_w06_approval'] == sha256(receipt_path.read_bytes()).hexdigest()
            assert actual_qa.report.blocker_count == 0
            assert studio.resume(state.project_id).state is ProjectState.RESPONSE_PREPARATION
            assert not studio.available_actions(root)['final_release']
        if mode == 'w09':
            response_template = studio.prepare_response(root, actor=actor)
            templated = read_json(response_template)
            row = templated['entries'][0]
            assert row['author_response'] == exact_response and row['author_approved']
            assert row['location_status'] == 'NOT_REQUIRED' and row['related_change_ids'] == []
            for key, value in (('author_response', 'Changed after exact approval.'),
                               ('changes_made', 'An edit was made.'),
                               ('related_action_ids', [])):
                bad = read_json(response_template)
                bad['entries'][0][key] = value
                bad_path = write_json(root / 'working' / 'bad_response_candidate.json', bad)
                with pytest.raises(ValueError, match='response changed|response-only trace|changes_made requires'):
                    studio.generate_response(root, bad_path, actor=actor)
                assert not (root / 'outputs' / 'Response_to_Reviewers.docx').exists()
            generated = studio.generate_response(root, response_template, actor=actor)
            assert generated.package.entries[0].author_response == exact_response
            assert generated.package.source_hashes['response_only_w07_verification'] == sha256(output_receipt.read_bytes()).hexdigest()
            doc = Document(root / 'outputs' / 'Response_to_Reviewers.docx')
            assert any(c.text == "Author's response:\n" + exact_response
                       for t in doc.tables for r in t.rows for c in r.cells)
            assert all('submit the revised manuscript' not in p.text for p in doc.paragraphs)
            assert any('No manuscript changes were made.' in p.text for p in doc.paragraphs)
            reviewed = studio.verify_response(root, actor=actor)
            assert reviewed.passed and reviewed.verified_count == 1
            assert studio.resume(state.project_id).state is ProjectState.VISUAL_QA
            unsigned_visual = read_json(studio.prepare_visual_qa(root, actor=actor))
            assert len(unsigned_visual['decisions']) == 5
            assert all(not d['decision'] and not d['decision_maker'] and d['opened_successfully'] is None
                       and len(d['artifact_sha256']) == 64 for d in unsigned_visual['decisions'])
            assert not (root / 'audit' / 'manual_visual_qa_decisions.json').exists()
            assert not studio.available_actions(root)['final_release']
            with pytest.raises(ValueError, match='invalid'):
                studio.final_release(root, release_name='Denied-synthetic-test', actor=actor,
                                     decision_maker=actor, confirmation='')
            assert not (root / 'audit' / 'final_release_approval.json').exists()
            assert not (root / 'Submission_Package').exists()
        return
    assert result.action_count == 0 and result.approval_gate_status == 'NOT_READY'
    assert studio.resume(state.project_id).state is ProjectState.PLAN_APPROVAL
    assert not studio.available_actions(root)['prepare_comment_approval']
    assert not studio.available_actions(root)['apply_revisions']
    assert not (root / 'working' / 'revision_drafts.json').exists()
    assert not (root / 'outputs' / 'Revised_Manuscript_Clean.docx').exists()
    assert (root / 'input' / manuscript.name).read_bytes() == manuscript.read_bytes()
