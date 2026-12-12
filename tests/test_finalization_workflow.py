from pathlib import Path

from openpyxl import load_workbook
import pytest

from phase7_helpers import make_ready_phase7_project
from scholarly_revision.workflows.finalization_workflow import (
    build_submission_package, generate_response_letter,
    run_final_consistency_check,
)
from scholarly_revision.services.project_workspace import sha256_file


def test_corrected_workflow_is_ready_and_updates_workbook(tmp_path: Path) -> None:
    root = make_ready_phase7_project(tmp_path)
    workbook_path = root / 'outputs' / 'Revision_Master.xlsx'
    inspected_hash = sha256_file(workbook_path)
    result = run_final_consistency_check(root)
    assert result.readiness == 'READY'
    assert result.consistency_json_path.is_file()
    assert result.consistency_csv_path.is_file()
    assert result.checklist_path.is_file()
    assert sha256_file(workbook_path) == inspected_hash
    workbook = load_workbook(workbook_path, data_only=True)
    response_headers = [cell.value for cell in workbook['Response_Map'][1]]
    assert 'Response Entry ID' in response_headers
    assert 'Unresolved Issues' in response_headers
    dashboard = {
        workbook['Dashboard'].cell(row, 1).value:
        workbook['Dashboard'].cell(row, 2).value
        for row in range(2, workbook['Dashboard'].max_row + 1)
    }
    assert dashboard['Verified responses'] == 1
    assert dashboard['Final-release readiness'] == 'READY'
    workbook.close()
    release = build_submission_package(root, 'release_v001')
    assert release.package_path.is_dir()


def test_false_scenario_blocks_workflow(tmp_path: Path) -> None:
    root = make_ready_phase7_project(tmp_path)
    (root / 'outputs' / 'Revised_Manuscript_Clean.docx').write_bytes(b'not a docx')
    result = run_final_consistency_check(root)
    assert result.readiness == 'BLOCKED'


def test_existing_response_letter_is_preserved(tmp_path: Path) -> None:
    root = make_ready_phase7_project(tmp_path)
    response = root / 'outputs' / 'Response_to_Reviewers.docx'
    package = root / 'working' / 'response_package.json'
    response_before = response.read_bytes()
    package_before = package.read_bytes()
    with pytest.raises(FileExistsError, match='already exists'):
        generate_response_letter(
            root, root / 'working' / 'completed_response.json'
        )
    assert response.read_bytes() == response_before
    assert package.read_bytes() == package_before



def _setup_local_release_retry(tmp_path):
    from scholarly_revision.models.project_state import ProjectState
    from scholarly_revision.services.orchestrator_service import OrchestratorService
    from scholarly_revision.services.project_state_service import ProjectStateService

    root = make_ready_phase7_project(tmp_path)
    states = ProjectStateService(root)
    states.initialize(root.name, actor='anonymous-author')
    for target in (
        ProjectState.INTAKE_PENDING, ProjectState.GAP_ANALYSIS_PENDING,
        ProjectState.PLAN_APPROVAL, ProjectState.REVISION_DRAFTING,
        ProjectState.TEXT_APPROVAL, ProjectState.REVISION_APPLICATION,
        ProjectState.SCIENTIFIC_QA, ProjectState.RESPONSE_PREPARATION,
        ProjectState.VISUAL_QA, ProjectState.READY_FOR_RELEASE,
    ):
        states.transition(target, action='synthetic-stage-setup', actor='anonymous-author')
    service = OrchestratorService(root.parent)
    service.registry.register(root, ProjectState.READY_FOR_RELEASE, project_id=root.name)
    return root, states, service


@pytest.mark.parametrize('boundary', ['published', 'approval_event'])
def test_release_retry_recovers_published_exact_version_without_rebuilding(tmp_path, monkeypatch, boundary):
    from scholarly_revision.models.project_state import ProjectState
    from scholarly_revision.services import orchestrator_service as module
    from scholarly_revision.services.project_state_service import ProjectStateService

    root, states, service = _setup_local_release_retry(tmp_path)
    request = dict(release_name='release_v001', decision_maker='anonymous-author',
                   confirmation=f'RELEASE {root.name}', actor='anonymous-author')
    original_build = module.build_submission_package

    def stop_after_publish(path, name):
        original_build(path, name)
        raise RuntimeError('interrupted')

    def stop_after_approval_event(self, target, **kwargs):
        raise RuntimeError('interrupted')

    with monkeypatch.context() as simulated:
        if boundary == 'published':
            simulated.setattr(module, 'build_submission_package', stop_after_publish)
        else:
            simulated.setattr(ProjectStateService, 'transition', stop_after_approval_event)
        with pytest.raises(RuntimeError, match='interrupted'):
            service.final_release(root, **request)
    published = root / 'Submission_Package' / 'release_v001'
    approval_path = root / 'audit' / 'final_release_approval.json'
    prior_receipt = approval_path.read_bytes()
    prior_files = {p.name: p.read_bytes() for p in published.iterdir()}
    assert states.load().state is ProjectState.READY_FOR_RELEASE
    with pytest.raises(ValueError, match='exact saved approval'):
        service.final_release(root, **{**request, 'actor': 'other-actor'})
    with pytest.raises(ValueError, match='pending recovery'):
        service.final_release(root, **{**request, 'release_name': 'release_v002'})
    assert approval_path.read_bytes() == prior_receipt

    result = service.final_release(root, **request)
    assert result.package_path == published
    assert states.load().state is ProjectState.RELEASED
    assert approval_path.read_bytes() == prior_receipt
    assert {p.name: p.read_bytes() for p in published.iterdir()} == prior_files
    assert [event.event_type for event in states.timeline()].count('FINAL_APPROVAL_RECORDED') == 1


def test_release_retry_refuses_changed_package_without_recording_approval(tmp_path, monkeypatch):
    from scholarly_revision.models.project_state import ProjectState
    from scholarly_revision.services import orchestrator_service as module

    root, states, service = _setup_local_release_retry(tmp_path)
    request = dict(release_name='release_v001', decision_maker='anonymous-author',
                   confirmation=f'RELEASE {root.name}', actor='anonymous-author')
    original = module.build_submission_package

    def stop_after_publish(path, name):
        original(path, name)
        raise RuntimeError('interrupted')

    with monkeypatch.context() as simulated:
        simulated.setattr(module, 'build_submission_package', stop_after_publish)
        with pytest.raises(RuntimeError, match='interrupted'):
            service.final_release(root, **request)
    package = root / 'Submission_Package' / 'release_v001'
    (package / 'Revised_Manuscript_Clean.docx').write_bytes(b'edited synthetic bytes')
    with pytest.raises(ValueError, match='does not match its manifest'):
        service.final_release(root, **request)
    assert states.load().state is ProjectState.READY_FOR_RELEASE
    assert not any(event.event_type == 'FINAL_APPROVAL_RECORDED' for event in states.timeline())



@pytest.mark.parametrize('boundary', ['audit', 'registry'])
def test_explicit_retry_recovers_persisted_released_state(tmp_path, monkeypatch, boundary):
    from scholarly_revision.models.project_state import ProjectState
    from scholarly_revision.services.project_state_service import ProjectStateService

    root, states, service = _setup_local_release_retry(tmp_path)
    request = dict(release_name='release_v001', decision_maker='anonymous-author',
                   confirmation=f'RELEASE {root.name}', actor='anonymous-author')
    original_append = ProjectStateService._append

    def stop_at_release_transition(self, event):
        if event.event_type == 'STATE_TRANSITION' and event.to_state is ProjectState.RELEASED:
            raise RuntimeError('interrupted audit write')
        return original_append(self, event)

    def stop_at_registry(record):
        raise RuntimeError('interrupted registry write')

    with monkeypatch.context() as simulated:
        if boundary == 'audit':
            simulated.setattr(ProjectStateService, '_append', stop_at_release_transition)
        else:
            simulated.setattr(service, '_sync', stop_at_registry)
        with pytest.raises(RuntimeError, match='interrupted'):
            service.final_release(root, **request)
    assert states.load().state is ProjectState.RELEASED
    assert service.registry.get(root.name).state is ProjectState.READY_FOR_RELEASE
    assert service.available_actions(root)['recover_release_status']
    approval = root / 'audit' / 'final_release_approval.json'
    unchanged = approval.read_bytes(), states.state_path.read_bytes()
    with pytest.raises(ValueError, match='exact saved approval'):
        service.final_release(root, **{**request, 'decision_maker': 'wrong-approver'})
    service.final_release(root, **request)
    assert not service.available_actions(root)['recover_release_status']
    assert service.registry.get(root.name).state is ProjectState.RELEASED
    assert (approval.read_bytes(), states.state_path.read_bytes()) == unchanged
    timeline = states.timeline()
    assert [event.sequence for event in timeline] == list(range(states.load().sequence + 1))
    assert [event.event_type for event in timeline].count('FINAL_APPROVAL_RECORDED') == 1
    assert timeline[-1].to_state is ProjectState.RELEASED
    assert timeline[-1].timestamp == states.load().updated_at


def test_recovery_leaves_audit_gap_without_prior_approval_event(tmp_path, monkeypatch):
    from scholarly_revision.models.project_state import ProjectState
    from scholarly_revision.services.project_state_service import ProjectStateService

    root, states, service = _setup_local_release_retry(tmp_path)
    request = dict(release_name='release_v001', decision_maker='anonymous-author',
                   confirmation=f'RELEASE {root.name}', actor='anonymous-author')
    original_append = ProjectStateService._append

    def stop_and_omit_approval(self, event):
        if event.event_type == 'FINAL_APPROVAL_RECORDED':
            return
        if event.to_state is ProjectState.RELEASED:
            raise RuntimeError('interrupted')
        return original_append(self, event)

    with monkeypatch.context() as simulated:
        simulated.setattr(ProjectStateService, '_append', stop_and_omit_approval)
        with pytest.raises(RuntimeError, match='interrupted'):
            service.final_release(root, **request)
    unchanged = states.timeline_path.read_bytes()
    with pytest.raises(ValueError, match='exact approval event'):
        service.final_release(root, **request)
    assert states.timeline_path.read_bytes() == unchanged
    assert service.registry.get(root.name).state is ProjectState.READY_FOR_RELEASE


@pytest.mark.parametrize('actor', ['', '   '])
def test_visual_qa_requires_named_audit_actor_before_any_write(tmp_path: Path, actor: str) -> None:
    from scholarly_revision.models.project_state import ProjectState
    from scholarly_revision.models.release import MANUAL_VISUAL_QA_ARTIFACTS
    from scholarly_revision.services.orchestrator_service import OrchestratorService
    from scholarly_revision.services.project_state_service import ProjectStateService

    root = tmp_path / 'anonymous-visual'
    outputs = root / 'outputs'
    outputs.mkdir(parents=True)
    state = ProjectStateService(root)
    state.initialize(root.name, actor='Synthetic setup')
    for target in (
        ProjectState.INTAKE_PENDING, ProjectState.GAP_ANALYSIS_PENDING,
        ProjectState.PLAN_APPROVAL, ProjectState.REVISION_DRAFTING,
        ProjectState.TEXT_APPROVAL, ProjectState.REVISION_APPLICATION,
        ProjectState.SCIENTIFIC_QA, ProjectState.RESPONSE_PREPARATION, ProjectState.VISUAL_QA,
    ):
        state.transition(target, action='synthetic-state-setup', actor='Synthetic setup')
    decisions = []
    for name in MANUAL_VISUAL_QA_ARTIFACTS:
        path = outputs / name
        path.write_text(f'Synthetic rejected artifact: {name}', encoding='utf-8')
        decisions.append({
            'artifact_name': name, 'artifact_sha256': sha256_file(path),
            'opened_successfully': False, 'repair_warning_present': True,
            'layout_acceptable': False, 'highlights_verified': False,
            'tables_and_captions_acceptable': False,
            'clean_highlight_text_equivalence_confirmed': False,
            'reviewer_notes': 'Synthetic rejection only; no approval.',
            'decision_maker': 'Synthetic reviewer',
            'decision_timestamp': '2026-01-01T00:00:00+00:00', 'decision': 'REJECTED',
        })
    service = OrchestratorService(tmp_path)
    timeline_before = state.timeline_path.read_bytes()
    state_before = state.state_path.read_bytes()
    with pytest.raises(ValueError, match='named actor'):
        service.record_visual_qa(root, {'schema_version': 1, 'decisions': decisions}, actor=actor)
    assert not (root / 'audit' / 'manual_visual_qa_decisions.json').exists()
    assert state.timeline_path.read_bytes() == timeline_before
    assert state.state_path.read_bytes() == state_before


@pytest.mark.parametrize('previous_receipt', [False, True])
def test_final_release_stale_visual_artifact_does_not_issue_receipt(tmp_path, previous_receipt):
    from scholarly_revision.models.project_state import ProjectState

    root, states, service = _setup_local_release_retry(tmp_path)
    receipt = root / 'audit' / 'final_release_approval.json'
    if not previous_receipt:
        receipt.unlink()
    artifact = root / 'outputs' / 'Revision_Master.xlsx'
    # Valid XLSX with changed bytes (a ZIP reader accepts trailing whitespace).
    artifact.write_bytes(artifact.read_bytes() + b' ')
    snapshot = {p: p.read_bytes() for p in (root / 'audit').glob('*.json')}
    audit_before = states.timeline_path.read_bytes()
    with pytest.raises(ValueError) as error:
        service.final_release(
            root, release_name='release_v001', decision_maker='Synthetic final reviewer',
            confirmation=f'RELEASE {root.name}', actor='Synthetic final reviewer',
        )
    assert {p: p.read_bytes() for p in (root / 'audit').glob('*.json')} == snapshot
    assert states.timeline_path.read_bytes() == audit_before
    assert states.load().state is ProjectState.READY_FOR_RELEASE
    assert not (root / 'Submission_Package' / 'release_v001').exists()
    assert 'requires current visual QA' in str(error.value)


def test_failed_final_consistency_does_not_replace_existing_approval(tmp_path):
    import json
    from scholarly_revision.models.project_state import ProjectState

    root, states, service = _setup_local_release_retry(tmp_path)
    receipt = root / 'audit' / 'final_release_approval.json'
    prior = receipt.read_bytes()
    qa_path = root / 'audit' / 'scientific_qa_report.json'
    qa = json.loads(qa_path.read_bytes())
    qa['final_release_readiness'] = 'BLOCKED'
    qa_path.write_text(json.dumps(qa), encoding='utf-8')
    snapshot = {p: p.read_bytes() for p in (root / 'audit').glob('*.json')}
    with pytest.raises(ValueError, match='final release gate refused'):
        service.final_release(
            root, release_name='release_v001', decision_maker='Synthetic final reviewer',
            confirmation=f'RELEASE {root.name}', actor='Synthetic final reviewer',
        )
    assert receipt.read_bytes() == prior
    assert {p: p.read_bytes() for p in (root / 'audit').glob('*.json')} == snapshot
    assert states.load().state is ProjectState.READY_FOR_RELEASE
    assert not (root / 'Submission_Package' / 'release_v001').exists()


def test_explicit_visual_reopen_preserves_old_receipt_and_output_bytes(tmp_path):
    from scholarly_revision.models.project_state import ProjectState

    root, states, service = _setup_local_release_retry(tmp_path)
    final = root / 'audit' / 'final_release_approval.json'
    final.unlink()
    reviewed = root / 'audit' / 'manual_visual_qa_decisions.json'
    original = reviewed.read_bytes()
    workbook = root / 'outputs' / 'Revision_Master.xlsx'
    workbook.write_bytes(workbook.read_bytes() + b' ')
    snapshot = {p: p.read_bytes() for p in (root / 'outputs').iterdir() if p.is_file()}
    before = states.timeline()
    assert not service.available_actions(root)['record_visual_qa']
    assert service.available_actions(root)['reopen_visual_qa']
    with pytest.raises(ValueError, match='named audit actor'):
        service.reopen_visual_qa(root, actor=' ')
    assert not (root / 'audit' / 'manual_visual_qa_history').exists()

    record = service.reopen_visual_qa(root, actor='Synthetic UI actor')
    assert record.state is ProjectState.VISUAL_QA
    assert service.registry.get(root.name).state is ProjectState.VISUAL_QA
    hashes = root / 'audit' / 'manual_visual_qa_history'
    assert (hashes / f'{sha256_file(reviewed)}.json').read_bytes() == original == reviewed.read_bytes()
    assert all(p.read_bytes() == saved for p, saved in snapshot.items())
    assert not final.exists() and not (root / 'Submission_Package' / 'release_v001').exists()
    assert states.timeline()[:-1] == before
    assert states.timeline()[-1].action == 'reopen_visual_qa'
    assert states.timeline()[-1].details['changed_artifact_count'] == 1
    allowed = service.available_actions(root)
    assert allowed['record_visual_qa'] and not allowed['final_release']
    with pytest.raises(ValueError, match='invalid while project state is VISUAL_QA'):
        service.reopen_visual_qa(root, actor='Synthetic UI actor')


@pytest.mark.parametrize('case', ['fresh', 'missing', 'invalid', 'rejected', 'final-receipt', 'package'])
def test_visual_reopen_refuses_without_exact_stale_unreleased_scope(tmp_path, case):
    from scholarly_revision.models.project_state import ProjectState

    root, states, service = _setup_local_release_retry(tmp_path)
    final = root / 'audit' / 'final_release_approval.json'
    if case != 'final-receipt':
        final.unlink()
    if case != 'fresh':
        workbook = root / 'outputs' / 'Revision_Master.xlsx'
        workbook.write_bytes(workbook.read_bytes() + b' ')
    reviewed = root / 'audit' / 'manual_visual_qa_decisions.json'
    if case == 'missing':
        reviewed.unlink()
    if case == 'invalid':
        reviewed.write_bytes(b'{}')
    if case == 'rejected':
        import json
        record = json.loads(reviewed.read_bytes())
        record['decisions'][0]['decision'] = 'REJECTED'
        reviewed.write_text(json.dumps(record), encoding='utf-8')
    if case == 'package':
        (root / 'Submission_Package' / 'release_v001').mkdir(parents=True)
    before = states.timeline()
    assert not service.available_actions(root)['reopen_visual_qa']
    with pytest.raises(ValueError, match='exact stale visual review'):
        service.reopen_visual_qa(root, actor='Synthetic UI actor')
    assert states.load().state is ProjectState.READY_FOR_RELEASE
    assert states.timeline() == before
    assert not (root / 'audit' / 'manual_visual_qa_history').exists()


def test_response_verification_can_retry_interrupted_workbook_write(tmp_path, monkeypatch):
    from openpyxl.workbook.workbook import Workbook
    from scholarly_revision.models.project_state import ProjectState
    from scholarly_revision.services.orchestrator_service import OrchestratorService
    from scholarly_revision.services.project_state_service import ProjectStateService
    from scholarly_revision.services.response_verification_service import response_report_current
    from scholarly_revision.services.gap_analysis_service import read_json

    root = make_ready_phase7_project(tmp_path, stop_after_response_export=True)
    state = ProjectStateService(root)
    state.initialize(root.name, actor='Synthetic fixture')
    for target in (
        ProjectState.INTAKE_PENDING, ProjectState.GAP_ANALYSIS_PENDING,
        ProjectState.PLAN_APPROVAL, ProjectState.REVISION_DRAFTING,
        ProjectState.TEXT_APPROVAL, ProjectState.REVISION_APPLICATION,
        ProjectState.SCIENTIFIC_QA, ProjectState.RESPONSE_PREPARATION,
    ):
        state.transition(target, action='synthetic-state-setup', actor='Synthetic fixture')
    service = OrchestratorService(tmp_path)
    service.registry.register(root, ProjectState.RESPONSE_PREPARATION, project_id=root.name)
    workbook = root / 'outputs' / 'Revision_Master.xlsx'
    letter = root / 'outputs' / 'Response_to_Reviewers.docx'
    hashes = sha256_file(workbook), sha256_file(letter)
    timeline = state.timeline_path.read_bytes()

    def interrupt(self, target):
        Path(target).write_bytes(b'PK\x03\x04partial workbook')
        raise OSError('synthetic interruption during workbook update')

    with monkeypatch.context() as fault:
        fault.setattr(Workbook, 'save', interrupt)
        with pytest.raises(OSError, match='synthetic interruption'):
            service.verify_response(root, actor='Synthetic fixture')

    assert (sha256_file(workbook), sha256_file(letter)) == hashes
    assert state.timeline_path.read_bytes() == timeline
    assert not list(workbook.parent.glob('.revision-workbook-*.xlsx'))
    assert service.available_actions(root)['verify_response']

    assert service.verify_response(root, actor='Synthetic fixture').passed
    assert state.load().state is ProjectState.VISUAL_QA
    assert sha256_file(letter) == hashes[1]
    report = read_json(root / 'audit' / 'response_verification_report.json')
    assert response_report_current(root, report)
    with_workbook = load_workbook(workbook, read_only=True)
    try:
        headers, first = list(with_workbook['Response_Map'].values)[:2]
        assert dict(zip(headers, first))['Verification Status'] == 'VERIFIED'
    finally:
        with_workbook.close()
    assert not (root / 'audit' / 'manual_visual_qa_decisions.json').exists()
    assert not (root / 'audit' / 'final_release_approval.json').exists()
