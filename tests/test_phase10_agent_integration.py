from __future__ import annotations

import json
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from scholarly_revision.models.agent_context import ContextPolicy
from scholarly_revision.models.agent_run import AgentRunStatus
from scholarly_revision.models.agent_task import (
    AgentTaskStatus, AgentTaskType, TransmissionDecision,
)
from scholarly_revision.services.agent_output_validation_service import AgentOutputValidationService
from scholarly_revision.services.agent_run_registry import AgentRunRegistry
from scholarly_revision.services.agent_task_service import AgentTaskService
from scholarly_revision.services.codex_bridge_service import CodexBridgeService
from scholarly_revision.services.orchestrator_service import NewProjectRequest, OrchestratorService
from scholarly_revision.services.real_project_checklist_service import RealProjectChecklistService
from scholarly_revision.tools.codex_capability_detector import (
    CodexCapabilities, detect_codex_capabilities, detect_codex_executable,
)
from scholarly_revision.tools.prompt_package_builder import build_prompt_package
from scholarly_revision.tools.structured_output_reader import (
    StructuredOutputError, read_structured_output,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures'


@pytest.fixture
def project(tmp_path: Path) -> Path:
    workspace = tmp_path / 'private-workspace'
    service = OrchestratorService(workspace)
    state = service.create_project(NewProjectRequest(
        workspace_root=workspace, project_name='Synthetic Agent Project',
        manuscript_id='SYN-AGENT', manuscript_title='Anonymous synthetic manuscript',
        journal='Synthetic Journal', revision_round=1, reviewer_count=2,
        manuscript_language='English', response_language='English',
        citation_style='numeric', result_status='DRAFT',
        reviewer_file=FIXTURES / 'synthetic_reviewer_comments.docx',
        manuscript_file=FIXTURES / 'synthetic_manuscript.docx',
    ), actor='Synthetic Author')
    return Path(service.registry.get(state.project_id).project_root)


def _caps(executable: str) -> CodexCapabilities:
    return CodexCapabilities(
        executable=executable, installed=True, version='codex-cli test',
        authentication_healthy=True,
        authentication_message='Authenticated Codex session detected.',
        exec_available=True, supports_jsonl=True, supports_output_schema=True,
        supports_output_last_message=True, supports_ephemeral=True,
        supports_cd=True, supports_sandbox=True, supports_color=True,
        supports_skip_git_repo_check=True, help_text_sha256='0' * 64,
    )


def _prepared_gap(project: Path, *, comment_index: int = 0):
    service = AgentTaskService(project)
    comments = json.loads(
        (project / 'working' / 'reviewer_comments.json').read_text(encoding='utf-8')
    )
    comment = comments[comment_index]
    task = service.create_task(
        task_type=AgentTaskType.GAP_ANALYSIS,
        purpose='Assess one anonymous synthetic comment.',
        created_by='Synthetic Author',
        related_comment_ids=[comment['comment_id']],
    )
    context = service.prepare_context(task.task_id)
    return service, task, context, comment


def test_task_types_statuses_and_generated_schemas() -> None:
    assert len(AgentTaskType) == 9
    assert {'WAITING_FOR_TRANSMISSION_APPROVAL', 'AUTHOR_REVIEW', 'IMPORTED'} <= {
        item.value for item in AgentTaskStatus
    }
    for name in ('agent-task', 'agent-run', 'agent-context'):
        payload = json.loads((ROOT / 'schemas' / f'{name}.schema.json').read_text())
        assert payload['additionalProperties'] is False


def test_missing_codex_detection(monkeypatch) -> None:
    monkeypatch.setattr(shutil, 'which', lambda _: None)
    assert detect_codex_executable() is None
    caps = detect_codex_capabilities()
    assert not caps.installed and not caps.exec_available


def test_capability_detection_uses_installed_help(tmp_path: Path) -> None:
    executable = tmp_path / 'codex.exe'
    executable.write_bytes(b'anonymous test executable')
    def runner(argv, **kwargs):
        del kwargs
        if argv[-1] == '--version':
            return subprocess.CompletedProcess(argv, 0, 'codex-cli test', '')
        if argv[-2:] == ['exec', '--help']:
            return subprocess.CompletedProcess(
                argv, 0,
                'Usage: codex exec --json --output-schema --output-last-message '
                '--ephemeral --cd --sandbox --color --skip-git-repo-check', '',
            )
        return subprocess.CompletedProcess(argv, 0, 'Logged in', '')
    caps = detect_codex_capabilities(executable, runner=runner)
    assert caps.installed and caps.authentication_healthy and caps.exec_available
    assert caps.supports_jsonl and caps.supports_output_schema and caps.supports_cd


class _Process:
    pid = 101
    returncode = 0
    def __init__(self) -> None:
        self.input = None
        self.terminated = False
    def communicate(self, input=None, timeout=None):
        del timeout
        self.input = input
        return json.dumps({'ok': True}), ''
    def terminate(self):
        self.terminated = True
        self.returncode = 143
    def kill(self):
        self.returncode = 137


def test_bridge_uses_safe_argv_stdin_and_no_shell(tmp_path: Path) -> None:
    executable = str(tmp_path / 'codex.exe')
    Path(executable).write_bytes(b'test')
    schema = tmp_path / 'schema.json'
    schema.write_text('{}', encoding='utf-8')
    captured = {}
    process = _Process()
    def factory(argv, **kwargs):
        captured.update({'argv': argv, **kwargs})
        return process
    result = CodexBridgeService(
        capabilities=_caps(executable), popen_factory=factory,
    ).execute(
        prompt='anonymous prompt', working_directory=tmp_path,
        output_schema_path=schema, output_last_message_path=tmp_path / 'out.json',
    )
    assert captured['shell'] is False and captured['argv'][-1] == '-'
    assert '--cd' in captured['argv']
    assert '--skip-git-repo-check' in captured['argv']
    assert process.input == 'anonymous prompt'
    assert json.loads(result.stdout) == {'ok': True}
    assert all('anonymous prompt' != item for item in captured['argv'])


def test_bridge_cancellation_terminates_process(tmp_path: Path) -> None:
    executable = str(tmp_path / 'codex.exe')
    Path(executable).write_bytes(b'test')
    process = _Process()
    result = CodexBridgeService(
        capabilities=_caps(executable), popen_factory=lambda *a, **k: process,
    ).execute(
        prompt='anonymous', working_directory=tmp_path,
        cancellation_requested=lambda: True,
    )
    assert result.cancelled and process.terminated


def test_json_and_jsonl_reader_is_strict() -> None:
    assert read_structured_output(
        last_message_path=None, raw_stdout=json.dumps({'value': 1}), jsonl=False,
    ) == {'value': 1}
    assert read_structured_output(
        last_message_path=None,
        raw_stdout=json.dumps({
            'type': 'item.completed',
            'item': {
                'type': 'agent_message',
                'text': json.dumps({'value': 2}),
            },
        }),
        jsonl=True,
    ) == {'value': 2}
    with pytest.raises(StructuredOutputError):
        read_structured_output(
            last_message_path=None, raw_stdout='not json', jsonl=False,
        )


def test_transmission_gate_persistence_duplicate_and_prompt_hash(project: Path) -> None:
    service, task, context, _ = _prepared_gap(project)
    with pytest.raises(PermissionError):
        service.queue(task.task_id, actor='Synthetic Author')
    with pytest.raises(ValueError, match='duplicate'):
        service.create_task(
            task_type=AgentTaskType.GAP_ANALYSIS, purpose='duplicate',
            created_by='Synthetic Author',
            related_comment_ids=task.related_comment_ids,
        )
    approved = service.transmission_decision(
        task.task_id, TransmissionDecision.APPROVE_TRANSMISSION,
        actor='Synthetic Author',
    )
    run = service.queue(task.task_id, actor='Synthetic Author')
    restored = AgentRunRegistry(project).load_run(run.run_id)
    package = build_prompt_package(approved, context)
    assert restored.prompt_sha256 == package.sha256
    assert (project / 'agent_runs' / run.run_id / 'prompt_hash.txt').read_text().strip() == package.sha256
    assert (project / 'backups' / 'agent_tasks' / run.run_id).is_dir()


def test_context_custom_approval_and_sensitive_redaction(project: Path) -> None:
    service = AgentTaskService(project)
    comments = json.loads(
        (project / 'working' / 'reviewer_comments.json').read_text(encoding='utf-8')
    )
    task = service.create_task(
        task_type=AgentTaskType.GENERAL_RESEARCH_NOTE,
        purpose='Anonymous note', created_by='Synthetic Author',
        related_comment_ids=[comments[0]['comment_id']],
        context_policy=ContextPolicy.CUSTOM_AUTHOR_APPROVED_CONTEXT,
    )
    with pytest.raises(ValueError, match='explicit'):
        service.prepare_context(
            task.task_id, custom_payload={'author_email': 'person@example.org'},
        )
    context = service.prepare_context(
        task.task_id,
        custom_payload={
            'author_email': 'person@example.org',
            'note': 'Call +1 202 555 0199; path C:\\Private\\paper.docx; '
                    'sk-abcdefghijklmnop',
        },
        custom_context_approved=True,
    )
    serialized = json.dumps(context.transmitted_payload)
    assert context.transmitted_payload['author_email'] == '[REDACTED]'
    assert 'example.org' not in serialized and 'sk-' not in serialized
    assert context.redactions and context.total_character_count > 0


def test_pilot_mode_limits_scope_and_requires_named_full_approval(project: Path) -> None:
    service = AgentTaskService(project)
    comments = json.loads(
        (project / 'working' / 'reviewer_comments.json').read_text(encoding='utf-8')
    )
    with pytest.raises(ValueError, match='Pilot Mode'):
        service.create_task(
            task_type=AgentTaskType.GAP_ANALYSIS, purpose='too broad',
            created_by='Synthetic Author',
            related_comment_ids=[item['comment_id'] for item in comments[:4]],
        )
    with pytest.raises(ValueError):
        RealProjectChecklistService(project).record_pilot_approval(
            actor='', checks={},
        )


def test_gap_validation_requires_coverage_and_rejects_invented_evidence(project: Path) -> None:
    service, task, context, comment = _prepared_gap(project)
    validator = AgentOutputValidationService(project)
    valid = validator.validate(task, context, {'assessments': [{
        'comment_id': comment['comment_id'],
        'original_comment': comment['original_comment'],
        'coverage_status': 'NOT_ADDRESSED',
        'interpretation': 'Evidence is missing.',
    }]})
    assert valid.valid
    assert not validator.validate(task, context, {'assessments': []}).valid
    note = service.create_task(
        task_type=AgentTaskType.GENERAL_RESEARCH_NOTE,
        purpose='Check evidence IDs', created_by='Synthetic Author',
        related_comment_ids=[comment['comment_id']],
    )
    note_context = service.prepare_context(note.task_id)
    invented = validator.validate(note, note_context, {'notes': [{
        'record_id': 'NOTE-A', 'related_comment_ids': [comment['comment_id']],
        'analysis': 'Evidence is absent.', 'evidence_ids': ['E-FAKE'],
        'uncertainties': ['Source unavailable.'],
    }]})
    assert not invented.valid
    assert 'INVENTED_EVIDENCE' in {item['code'] for item in invented.errors}


def test_unknown_comment_and_additional_fields_rejected(project: Path) -> None:
    service, _, _, comment = _prepared_gap(project)
    note = service.create_task(
        task_type=AgentTaskType.GENERAL_RESEARCH_NOTE,
        purpose='Strict note', created_by='Synthetic Author',
        related_comment_ids=[comment['comment_id']],
    )
    context = service.prepare_context(note.task_id)
    result = AgentOutputValidationService(project).validate(note, context, {
        'notes': [{
            'record_id': 'NOTE-B', 'related_comment_ids': ['R9-C99'],
            'analysis': 'Unknown link.', 'evidence_ids': [], 'uncertainties': [],
            'unsupported': True,
        }],
    })
    assert not result.valid


def test_interrupted_run_requires_recovery_not_resume(project: Path) -> None:
    service, task, _, _ = _prepared_gap(project)
    service.transmission_decision(
        task.task_id, TransmissionDecision.APPROVE_TRANSMISSION,
        actor='Synthetic Author',
    )
    run = service.queue(task.task_id, actor='Synthetic Author')
    registry = AgentRunRegistry(project)
    old = run.created_at
    registry.save_run(registry.load_run(run.run_id).model_copy(update={
        'status': AgentRunStatus.RUNNING, 'updated_at': old,
        'started_at': old, 'worker_pid': 99999999,
    }))
    recovered = registry.recover_interrupted(stale_seconds=0)
    assert recovered == [run.run_id]
    assert registry.load_run(run.run_id).status is AgentRunStatus.RECOVERY_REQUIRED
    assert registry.load_task(task.task_id).status is AgentTaskStatus.BLOCKED


def test_checklist_detects_immutable_intake_sources(project: Path) -> None:
    report = RealProjectChecklistService(project).evaluate()
    by_id = {item['check_id']: item for item in report['items']}
    assert by_id['source_files_copied_and_hashed']['complete']
    assert by_id['comments_extracted']['complete']
    assert not by_id['release_permitted']['complete']


def test_no_api_key_direct_api_telemetry_or_agent_word_mutation() -> None:
    paths = list((ROOT / 'src').rglob('*.py')) + list((ROOT / 'scripts').glob('*.py'))
    text = '\n'.join(path.read_text(encoding='utf-8') for path in paths)
    assert 'OPENAI_API_KEY' not in text
    assert 'from openai import' not in text and 'import openai' not in text
    assert 'import opentelemetry' not in text.casefold()
    assert 'sentry_sdk' not in text.casefold()
    agent_sources = '\n'.join(
        path.read_text(encoding='utf-8')
        for path in (ROOT / 'src' / 'scholarly_revision').rglob('agent*.py')
    )
    assert 'Document(' not in agent_sources
    assert 'docx_revision_applier' not in agent_sources


def test_agent_task_ui_exposes_gates_and_disables_run(project: Path) -> None:
    testing = pytest.importorskip('streamlit.testing.v1')
    _, task, _, _ = _prepared_gap(project)
    def page(raw_project):
        from pathlib import Path
        from scholarly_revision.services.orchestrator_service import OrchestratorService
        from scholarly_revision.ui.pages.agent_tasks_v9 import render
        selected = Path(raw_project)
        render(OrchestratorService(selected.parent), raw_project, 'Synthetic Author')
    app = testing.AppTest.from_function(
        page, args=(str(project),), default_timeout=30,
    ).run(timeout=30)
    assert not app.exception
    buttons = {item.label: item for item in app.button}
    assert {'Prepare Context', 'Review Context', 'Run with Codex',
            'Retry with Instruction'} <= set(buttons)
    assert buttons['Run with Codex'].disabled
    assert any(
        task.task_id in option
        for box in app.selectbox for option in box.options
    )


@pytest.mark.parametrize('when', ['before_approval', 'after_approval'])
def test_changed_context_blocks_transmission_or_queue(project, when):
    service, task, context, _ = _prepared_gap(project)
    if when == 'after_approval':
        service.transmission_decision(task.task_id, TransmissionDecision.APPROVE_TRANSMISSION,
                                      actor='Synthetic Author')
    changed = context.model_copy(update={'exclusions': [*context.exclusions, 'Synthetic change']})
    service.registry.save_context(changed)
    with pytest.raises(ValueError, match='context changed'):
        if when == 'before_approval':
            service.transmission_decision(task.task_id, TransmissionDecision.APPROVE_TRANSMISSION,
                                          actor='Synthetic Author')
        else:
            service.queue(task.task_id, actor='Synthetic Author')
    assert service.registry.runs() == []


def test_stale_review_fingerprint_blocks_approval(project):
    service, task, _, _ = _prepared_gap(project)
    _, fingerprint = service.registry.load_context_snapshot(task.task_id)
    service.prepare_context(task.task_id)
    with pytest.raises(ValueError, match='reviewed context changed'):
        service.transmission_decision(task.task_id, TransmissionDecision.APPROVE_TRANSMISSION,
                                      actor='Synthetic Author', expected_context_sha256=fingerprint)
    assert service.registry.load_task(task.task_id).status is AgentTaskStatus.WAITING_FOR_TRANSMISSION_APPROVAL


@pytest.mark.parametrize('name', ['prompt.txt', 'output_schema.json', 'context_manifest.json'])
def test_tampered_queued_artifacts_never_reach_provider(project, monkeypatch, name):
    from scholarly_revision.services import agent_worker_service as worker
    service, task, _, _ = _prepared_gap(project)
    service.transmission_decision(task.task_id, TransmissionDecision.APPROVE_TRANSMISSION,
                                  actor='Synthetic Author')
    run = service.queue(task.task_id, actor='Synthetic Author')
    path = service.registry.run_dir(run.run_id) / name
    path.write_text('anonymous changed artifact', encoding='utf-8')
    def forbidden(*args, **kwargs):
        pytest.fail('provider detection must not be reached for a changed queued artifact')
    monkeypatch.setattr(worker, 'detect_codex_capabilities', forbidden)
    assert worker.AgentWorkerService(project)._execute(task.task_id, run.run_id) == 2
    assert service.registry.load_run(run.run_id).failure_code == 'SOURCE_HASH_MISMATCH'


@pytest.mark.parametrize('outcome', ['valid', 'invalid', 'timeout', 'cancelled'])
def test_model_provider_port_runs_full_local_validation(project, monkeypatch, outcome):
    from ejris.core import ModelProvider, MockProvider
    from scholarly_revision.services import agent_worker_service as worker
    service, task, _, comment = _prepared_gap(project)
    payload = {'assessments': [{
        'comment_id': comment['comment_id'], 'original_comment': comment['original_comment'],
        'coverage_status': 'NOT_ADDRESSED', 'interpretation': 'Synthetic evidence is absent.',
    }]}
    provider = MockProvider(json.dumps(payload) if outcome != 'invalid' else 'malformed fixture',
                            timed_out=outcome == 'timeout')
    assert isinstance(provider, ModelProvider)
    def forbidden(*args, **kwargs):
        pytest.fail('offline provider must never detect Codex')
    monkeypatch.setattr(worker, 'detect_codex_capabilities', forbidden)
    executor = worker.AgentWorkerService(project, provider=provider)
    with pytest.raises(ValueError, match='queued task'):
        executor.run(task.task_id)
    assert provider.calls == 0
    service.transmission_decision(task.task_id, TransmissionDecision.APPROVE_TRANSMISSION,
                                  actor='Synthetic Author')
    run = service.queue(task.task_id, actor='Synthetic Author')
    if outcome == 'cancelled':
        service.cancel(task.task_id, actor='Synthetic Author')
    result = executor.run(task.task_id)
    saved = service.registry.load_run(run.run_id)
    receipt = json.loads((service.registry.run_dir(run.run_id) / 'provider_receipt.json').read_text())
    assert receipt['provider_id'] == 'mock' and receipt['synthetic'] is True
    assert receipt['external'] is False and receipt['prompt_sha256'] == run.prompt_sha256
    assert saved.codex_version is None and saved.codex_pid is None
    assert provider.calls == 1
    if outcome == 'valid':
        assert result == 0
        assert saved.status is AgentRunStatus.AUTHOR_REVIEW
        assert saved.validation_passed is True
        assert saved.author_decision is None
        with pytest.raises(PermissionError, match='explicit'):
            service.mark_imported(task.task_id, actor='Synthetic Author')
    else:
        assert result == 2
        assert saved.status is (AgentRunStatus.CANCELLED if outcome == 'cancelled' else AgentRunStatus.FAILED)
        assert saved.validation_passed is False
        assert saved.failure_code == {'invalid': 'MALFORMED_OUTPUT', 'timeout': 'TASK_TIMEOUT', 'cancelled': 'USER_CANCELLED'}[outcome]


def test_injected_provider_never_falls_back_to_background_codex(project):
    from ejris.core import MockProvider
    from scholarly_revision.services.agent_worker_service import AgentWorkerService
    service, task, _, _ = _prepared_gap(project)
    service.transmission_decision(task.task_id, TransmissionDecision.APPROVE_TRANSMISSION,
                                  actor='Synthetic Author')
    service.queue(task.task_id, actor='Synthetic Author')
    with pytest.raises(ValueError, match='no background fallback'):
        AgentWorkerService(project, provider=MockProvider('{}')).start_background(task.task_id)
    assert service.registry.load_task(task.task_id).status is AgentTaskStatus.QUEUED


@pytest.mark.parametrize('pack_id', ['general_science', 'ai_machine_learning', 'quantum_computing'])
def test_domain_pack_is_opt_in_and_bound_to_reviewed_context(project, pack_id):
    from scholarly_revision.domain_registration import DOMAIN_KEY, domain_snapshot
    service, task, original, _ = _prepared_gap(project)
    assert DOMAIN_KEY not in original.transmitted_payload
    _, old_hash = service.registry.load_context_snapshot(task.task_id)
    prepared = service.prepare_context(task.task_id, domain_pack_id=pack_id)
    assert prepared.transmitted_payload[DOMAIN_KEY] == domain_snapshot(pack_id)
    assert prepared.transmitted_payload[DOMAIN_KEY]['scientific_evidence'] is False
    assert prepared.evidence_records_included == original.evidence_records_included
    with pytest.raises(ValueError, match='reviewed context changed'):
        service.transmission_decision(task.task_id, TransmissionDecision.APPROVE_TRANSMISSION,
                                      actor='Synthetic Author', expected_context_sha256=old_hash)
    _, fingerprint = service.registry.load_context_snapshot(task.task_id)
    service.transmission_decision(task.task_id, TransmissionDecision.APPROVE_TRANSMISSION,
                                  actor='Synthetic Author', expected_context_sha256=fingerprint)
    run = service.queue(task.task_id, actor='Synthetic Author')
    prompt = (service.registry.run_dir(run.run_id) / 'prompt.txt').read_text()
    assert 'DOMAIN GUIDANCE:' in prompt
    assert prepared.transmitted_payload[DOMAIN_KEY]['checks'][0]['guidance'] in prompt


def test_unknown_domain_pack_does_not_replace_prepared_context(project):
    service, task, original, _ = _prepared_gap(project)
    with pytest.raises(ValueError, match='unregistered domain pack'):
        service.prepare_context(task.task_id, domain_pack_id='unknown')
    assert service.registry.load_context(task.task_id) == original


def test_changed_domain_guidance_requires_new_approval(project, monkeypatch):
    from scholarly_revision import domain_registration
    service, task, _, _ = _prepared_gap(project)
    service.prepare_context(task.task_id, domain_pack_id='quantum_computing')
    original = domain_registration.domain_snapshot('quantum_computing')
    changed = dict(original, version='2.0.0')
    monkeypatch.setattr(domain_registration, 'domain_snapshot', lambda pack_id: changed)
    with pytest.raises(ValueError, match='domain guidance changed'):
        service.transmission_decision(task.task_id, TransmissionDecision.APPROVE_TRANSMISSION,
                                      actor='Synthetic Author')
    assert service.registry.load_task(task.task_id).status is AgentTaskStatus.WAITING_FOR_TRANSMISSION_APPROVAL


def test_custom_payload_cannot_impersonate_domain_pack(project):
    from scholarly_revision.domain_registration import DOMAIN_KEY
    service = AgentTaskService(project)
    task = service.create_task(task_type=AgentTaskType.GENERAL_RESEARCH_NOTE,
                               purpose='Synthetic check', created_by='Synthetic Author',
                               context_policy=ContextPolicy.CUSTOM_AUTHOR_APPROVED_CONTEXT)
    with pytest.raises(ValueError, match='reserved domain guidance'):
        service.prepare_context(task.task_id, custom_payload={DOMAIN_KEY: {}},
                                custom_context_approved=True)


@pytest.mark.parametrize('when', ['before_approval', 'before_queue', 'before_execution'])
def test_selected_memory_change_or_deletion_blocks_dependent_task(project, monkeypatch, when):
    from scholarly_revision.services.project_memory_service import ProjectMemoryStore, MEMORY_CONTEXT_KEY
    from scholarly_revision.services import agent_worker_service as worker
    from ejris.core import MockProvider
    store = ProjectMemoryStore(project)
    selected = store.create(kind='METHOD_NOTE', title='Anonymous method', body='Synthetic observation', actor='Synthetic Author')
    other = store.create(kind='PREFERENCE', title='Unselected', body='Unselected synthetic text', actor='Synthetic Author')
    service, task, original, _ = _prepared_gap(project)
    assert MEMORY_CONTEXT_KEY not in original.transmitted_payload
    context = service.prepare_context(task.task_id, memory_revisions={selected: 1})
    snapshot = context.transmitted_payload[MEMORY_CONTEXT_KEY]
    assert snapshot['scientific_evidence'] is False
    assert [row['memory_id'] for row in snapshot['records']] == [selected]
    assert 'created_by' not in snapshot['records'][0]
    assert other not in json.dumps(context.transmitted_payload)
    if when != 'before_approval':
        service.transmission_decision(task.task_id, TransmissionDecision.APPROVE_TRANSMISSION, actor='Synthetic Author')
    if when == 'before_execution':
        run = service.queue(task.task_id, actor='Synthetic Author')
    if when == 'before_queue':
        store.delete(selected, expected_version=1, actor='Synthetic Author')
    else:
        store.update(selected, expected_version=1, kind='METHOD_NOTE', title='Changed', body='Changed synthetic note', actor='Synthetic Author')
    if when == 'before_approval':
        with pytest.raises(ValueError, match='memory changed'):
            service.transmission_decision(task.task_id, TransmissionDecision.APPROVE_TRANSMISSION, actor='Synthetic Author')
    elif when == 'before_queue':
        with pytest.raises(ValueError, match='memory changed'):
            service.queue(task.task_id, actor='Synthetic Author')
    else:
        provider = MockProvider('{}')
        assert worker.AgentWorkerService(project, provider=provider).run(task.task_id) == 2
        assert provider.calls == 0
        assert service.registry.load_run(run.run_id).failure_code == 'SOURCE_HASH_MISMATCH'


def test_unselected_memory_change_does_not_invalidate_selected_context(project):
    from scholarly_revision.services.project_memory_service import ProjectMemoryStore, MEMORY_CONTEXT_KEY
    store = ProjectMemoryStore(project)
    selected = store.create(kind='METHOD_NOTE', title='Anonymous', body='Contact person@example.org', actor='Synthetic Author')
    other = store.create(kind='PREFERENCE', title='Other', body='Synthetic', actor='Synthetic Author')
    service, task, _, _ = _prepared_gap(project)
    prepared = service.prepare_context(task.task_id, memory_revisions={selected: 1})
    assert prepared.transmitted_payload[MEMORY_CONTEXT_KEY]['records'][0]['body'] == 'Contact [REDACTED]'
    store.delete(other, expected_version=1, actor='Synthetic Author')
    service.transmission_decision(task.task_id, TransmissionDecision.APPROVE_TRANSMISSION, actor='Synthetic Author')
    run = service.queue(task.task_id, actor='Synthetic Author')
    prompt = (service.registry.run_dir(run.run_id) / 'prompt.txt').read_text()
    assert 'PROJECT MEMORY:' in prompt and 'person@example.org' not in prompt


def test_custom_context_cannot_inject_reserved_memory(project):
    from scholarly_revision.services.project_memory_service import MEMORY_CONTEXT_KEY
    service = AgentTaskService(project)
    task = service.create_task(task_type=AgentTaskType.GENERAL_RESEARCH_NOTE, purpose='Synthetic check',
        created_by='Synthetic Author', context_policy=ContextPolicy.CUSTOM_AUTHOR_APPROVED_CONTEXT)
    with pytest.raises(ValueError, match='reserved project memory'):
        service.prepare_context(task.task_id, custom_payload={MEMORY_CONTEXT_KEY: {}}, custom_context_approved=True)


def test_memory_selection_is_bounded_and_project_local(project):
    from scholarly_revision.services.project_memory_service import ProjectMemoryStore
    other_root = project.parent / 'anonymous_other_project'
    (other_root / 'working').mkdir(parents=True)
    foreign = ProjectMemoryStore(other_root).create(kind='GENERAL_NOTE', title='Foreign', body='Synthetic', actor='Synthetic Author')
    service, task, original, _ = _prepared_gap(project)
    with pytest.raises(ValueError, match='memory'):
        service.prepare_context(task.task_id, memory_revisions={foreign: 1})
    local = ProjectMemoryStore(project)
    ids = [local.create(kind='GENERAL_NOTE', title='Anonymous', body='Synthetic', actor='Synthetic Author') for _ in range(4)]
    with pytest.raises(ValueError, match='three'):
        service.prepare_context(task.task_id, memory_revisions=dict.fromkeys(ids, 1))
    long = local.create(kind='GENERAL_NOTE', title='Long', body='x'*12001, actor='Synthetic Author')
    with pytest.raises(ValueError, match='12000'):
        service.prepare_context(task.task_id, memory_revisions={long: 1})
    assert service.registry.load_context(task.task_id) == original


@pytest.mark.parametrize('fa,label', [(False, 'Select note revisions'), (True, 'انتخاب نسخه یادداشت')])
def test_agent_monitor_unapplied_memory_selection_blocks_transmission(project, fa, label):
    from streamlit.testing.v1 import AppTest
    from scholarly_revision.services.project_memory_service import ProjectMemoryStore
    store = ProjectMemoryStore(project)
    note = store.create(kind='METHOD_NOTE', title='Anonymous note', body='Synthetic observation',
                        actor='Synthetic Author')
    service, task, _, _ = _prepared_gap(project)
    context = service.prepare_context(task.task_id, memory_revisions={note: 1})
    app = AppTest.from_string(
        'from scholarly_revision.ui.pages.agent_tasks_v9 import render\n'
        f'render(None, {str(project)!r}, "Synthetic Author")',
    )
    app.session_state['ui_language'] = 'fa' if fa else 'en'
    app.session_state[f'show_context_{task.task_id}'] = True
    app.run(timeout=20)
    assert not app.exception
    notes = next(widget for widget in app.multiselect if widget.label == label)
    assert len(notes.value) == 1
    selected_option = notes.value[0]
    consent = next(widget for widget in app.checkbox if 'approve transmitting' in widget.label)
    consent.check().run()
    approve = lambda: app.button(key=f'approve_transmission_{task.task_id}')
    run = lambda: app.button(key=f'run_codex_{task.task_id}')
    assert not approve().disabled
    app.multiselect(key=notes.key).set_value([]).run()
    assert approve().disabled
    assert service.registry.load_context(task.task_id) == context
    app.multiselect(key=notes.key).set_value([selected_option]).run()
    assert not approve().disabled

    service.transmission_decision(task.task_id, TransmissionDecision.APPROVE_TRANSMISSION,
                                  actor='Synthetic Author')
    app.run(timeout=20)
    assert not app.exception
    assert not run().disabled
    app.multiselect(key=notes.key).set_value([]).run()
    assert run().disabled
    assert service.registry.load_context(task.task_id) == context


def _dependent_note(service, prerequisite_ids):
    return service.create_task(task_type=AgentTaskType.GENERAL_RESEARCH_NOTE,
        purpose='Anonymous dependent note', created_by='Synthetic Author',
        prerequisite_task_ids=prerequisite_ids)


def _import_prerequisite(project):
    from ejris.core import MockProvider
    from scholarly_revision.models.agent_run import AgentAuthorDecision
    from scholarly_revision.services.agent_worker_service import AgentWorkerService
    service, task, _, comment = _prepared_gap(project)
    service.transmission_decision(task.task_id, TransmissionDecision.APPROVE_TRANSMISSION, actor='Synthetic Author')
    run = service.queue(task.task_id, actor='Synthetic Author')
    provider = MockProvider(json.dumps({'assessments': [{
        'comment_id': comment['comment_id'], 'original_comment': comment['original_comment'],
        'coverage_status': 'NOT_ADDRESSED', 'interpretation': 'Synthetic review.',
    }]}))
    assert AgentWorkerService(project, provider=provider).run(task.task_id) == 0
    service.decide_output(task.task_id, AgentAuthorDecision.APPROVE_IMPORT, actor='Synthetic Author')
    service.mark_imported(task.task_id, actor='Synthetic Author')
    return service, task, run


def test_pending_prerequisite_blocks_context_and_unknown_is_rejected(project):
    service, task, _, _ = _prepared_gap(project)
    before = len(service.registry.tasks())
    with pytest.raises(ValueError, match='prerequisite artifact missing'):
        _dependent_note(service, ['TASK-UNKNOWN000'])
    assert len(service.registry.tasks()) == before
    dependent = _dependent_note(service, [task.task_id])
    with pytest.raises(ValueError, match='prerequisite not imported'):
        service.prepare_context(dependent.task_id)
    assert service.registry.load_task(dependent.task_id).status is AgentTaskStatus.CREATED


def test_imported_prerequisite_snapshot_stays_local(project):
    service, task, run = _import_prerequisite(project)
    dependent = _dependent_note(service, [task.task_id])
    context = service.prepare_context(dependent.task_id)
    assert context.prerequisite_runs == {task.task_id: run.run_id}
    assert run.run_id not in json.dumps(context.transmitted_payload)
    service.transmission_decision(dependent.task_id, TransmissionDecision.APPROVE_TRANSMISSION, actor='Synthetic Author')
    queued = service.queue(dependent.task_id, actor='Synthetic Author')
    assert run.run_id not in (service.registry.run_dir(queued.run_id) / 'prompt.txt').read_text()


@pytest.mark.parametrize('when', ['approval', 'queue', 'worker'])
def test_invalidated_prerequisite_blocks_dependent_gates(project, when):
    from ejris.core import MockProvider
    from scholarly_revision.services.agent_worker_service import AgentWorkerService
    service, task, run = _import_prerequisite(project)
    dependent = _dependent_note(service, [task.task_id])
    service.prepare_context(dependent.task_id)
    if when != 'approval':
        service.transmission_decision(dependent.task_id, TransmissionDecision.APPROVE_TRANSMISSION, actor='Synthetic Author')
    if when == 'worker':
        queued = service.queue(dependent.task_id, actor='Synthetic Author')
    record = service.registry.load_run(run.run_id)
    service.registry.save_run(record.model_copy(update={'validation_passed': False}))
    if when == 'approval':
        with pytest.raises(ValueError, match='prerequisite import'):
            service.transmission_decision(dependent.task_id, TransmissionDecision.APPROVE_TRANSMISSION, actor='Synthetic Author')
    elif when == 'queue':
        with pytest.raises(ValueError, match='prerequisite import'):
            service.queue(dependent.task_id, actor='Synthetic Author')
    else:
        provider = MockProvider('{}')
        assert AgentWorkerService(project, provider=provider).run(dependent.task_id) == 2
        assert provider.calls == 0
        assert service.registry.load_run(queued.run_id).failure_code == 'SOURCE_HASH_MISMATCH'


def test_retry_retains_dependencies(project):
    service, task, _, _ = _prepared_gap(project)
    dependent = _dependent_note(service, [task.task_id])
    service.cancel(dependent.task_id, actor='Synthetic Author')
    retry = service.retry(dependent.task_id, instruction='Retry anonymous task', actor='Synthetic Author')
    assert retry.prerequisite_task_ids == [task.task_id]
    with pytest.raises(ValueError, match='prerequisite not imported'):
        service.prepare_context(retry.task_id)



@pytest.mark.parametrize('stage', ['prompt.txt', 'output_schema.json'])
def test_failed_new_run_never_publishes_partial_run_and_can_retry(project, monkeypatch, stage):
    import hashlib

    from scholarly_revision.services import agent_run_registry as registry_module

    service, task, _, _ = _prepared_gap(project)
    actor = 'Synthetic Author'
    service.transmission_decision(
        task.task_id, TransmissionDecision.APPROVE_TRANSMISSION, actor=actor,
    )
    approval_path = service.registry.task_path(task.task_id)
    approved = approval_path.read_bytes()
    writes = registry_module._write_text if stage.endswith('.txt') else registry_module._atomic_json

    def fail_before_manifest(path, value):
        if path.name == stage:
            raise OSError('synthetic staging interruption')
        return writes(path, value)

    with monkeypatch.context() as simulated:
        simulated.setattr(registry_module, writes.__name__, fail_before_manifest)
        with pytest.raises(OSError, match='synthetic staging interruption'):
            service.queue(task.task_id, actor=actor)
    assert approval_path.read_bytes() == approved
    assert not service.registry.runs()
    assert not list(service.registry.runs_dir.iterdir())
    run = service.queue(task.task_id, actor=actor)
    run_dir = service.registry.run_dir(run.run_id)
    assert set(p.name for p in run_dir.iterdir()) == {
        'task.json', 'context_manifest.json', 'prompt.txt', 'prompt_hash.txt',
        'output_schema.json', 'author_decision.json', 'run_manifest.json',
    }
    assert hashlib.sha256((run_dir / 'prompt.txt').read_bytes()).hexdigest() == run.prompt_sha256
    assert service.registry.load_task(task.task_id).active_run_id == run.run_id
    assert not list(service.registry.runs_dir.glob('.pending-run-*'))



@pytest.mark.parametrize('damage', [None, 'prompt', 'actor', 'backup'])
def test_explicit_queue_retry_recovers_only_exact_published_run(project, monkeypatch, damage):
    from scholarly_revision.services.agent_task_service import AgentSettings, save_agent_settings

    save_agent_settings(project, AgentSettings(pilot_mode=True))
    service, task, _, _ = _prepared_gap(project)
    actor = 'Synthetic Author'
    service.transmission_decision(
        task.task_id, TransmissionDecision.APPROVE_TRANSMISSION, actor=actor,
    )
    task_path = service.registry.task_path(task.task_id)
    approved_bytes = task_path.read_bytes()

    def crash_before_task_pointer(*args):
        raise OSError('synthetic interruption after complete publication')

    with monkeypatch.context() as simulated:
        simulated.setattr(service.registry, 'save_task_if_unchanged', crash_before_task_pointer)
        with pytest.raises(OSError, match='after complete publication'):
            service.queue(task.task_id, actor=actor)
    run, = service.registry.runs()
    directory = service.registry.run_dir(run.run_id)
    assert task_path.read_bytes() == approved_bytes
    assert service.registry.load_task(task.task_id).active_run_id is None
    if damage == 'prompt':
        (directory / 'prompt.txt').write_text('changed synthetic prompt', encoding='utf-8')
    elif damage == 'backup':
        (project / 'backups' / 'agent_tasks' / run.run_id / 'prompt.txt').unlink()
        save_agent_settings(project, AgentSettings(pilot_mode=False))
    if damage:
        with pytest.raises(ValueError, match='interrupted queue'):
            service.queue(task.task_id, actor='Different Author' if damage == 'actor' else actor)
        assert task_path.read_bytes() == approved_bytes
        assert service.registry.runs() == [run]
        return
    prior_files = {p.name: p.read_bytes() for p in directory.iterdir()}
    restored = service.queue(task.task_id, actor=actor)
    assert restored == run
    assert service.registry.runs() == [run]
    assert service.registry.load_task(task.task_id).active_run_id == run.run_id
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == prior_files
    assert not (directory / 'provider_receipt.json').exists()
    with pytest.raises(PermissionError, match='explicit transmission approval'):
        service.queue(task.task_id, actor=actor)


def _validated_gap_output(project, *, comment_index=0):
    from ejris.core import MockProvider
    from scholarly_revision.services.agent_worker_service import AgentWorkerService
    service, task, _, comment = _prepared_gap(project, comment_index=comment_index)
    service.transmission_decision(task.task_id, TransmissionDecision.APPROVE_TRANSMISSION, actor='Synthetic Author')
    run = service.queue(task.task_id, actor='Synthetic Author')
    provider = MockProvider(json.dumps({'assessments': [{
        'comment_id': comment['comment_id'], 'original_comment': comment['original_comment'],
        'coverage_status': 'NOT_ADDRESSED', 'interpretation': 'Synthetic review.',
    }]}))
    assert AgentWorkerService(project, provider=provider).run(task.task_id) == 0
    return service, task, service.registry.load_run(run.run_id)


@pytest.mark.parametrize('name', ['validated_output.json', 'validation_report.json'])
@pytest.mark.parametrize('when', ['before_approval', 'after_approval'])
def test_tampered_output_never_enters_project(project, name, when):
    from scholarly_revision.models.agent_run import AgentAuthorDecision
    from scholarly_revision.workflows.agent_assisted_workflow import AgentAssistedWorkflow
    service, task, run = _validated_gap_output(project)
    if when == 'after_approval':
        service.decide_output(task.task_id, AgentAuthorDecision.APPROVE_IMPORT, actor='Synthetic Author')
    path = service.registry.run_dir(run.run_id) / name
    # Even a semantically equivalent change in bytes requires a new validation.
    path.write_bytes(path.read_bytes() + b' ')
    before = service.registry.task_path(task.task_id).read_bytes()
    if when == 'before_approval':
        with pytest.raises(ValueError, match='output or validation report changed'):
            service.decide_output(task.task_id, AgentAuthorDecision.APPROVE_IMPORT, actor='Synthetic Author')
    else:
        with pytest.raises(ValueError, match='output or validation report changed'):
            AgentAssistedWorkflow(project, OrchestratorService(project.parent)).import_approved_output(task.task_id, actor='Synthetic Author')
        with pytest.raises(ValueError, match='output or validation report changed'):
            service.mark_imported(task.task_id, actor='Synthetic Author')
    assert service.registry.task_path(task.task_id).read_bytes() == before
    assert not (project / 'working' / 'agent_gap_analysis_staging.json').exists()


def test_exact_output_review_and_import_receipt(project):
    from scholarly_revision.models.agent_run import AgentAuthorDecision
    from scholarly_revision.services.agent_output_integrity import validated_output_snapshot
    from scholarly_revision.workflows.agent_assisted_workflow import AgentAssistedWorkflow
    service, task, run = _validated_gap_output(project)
    task = service.registry.load_task(task.task_id)
    snapshot = validated_output_snapshot(service.registry, task, run)
    with pytest.raises(ValueError, match='reviewed output fingerprint changed'):
        service.decide_output(task.task_id, AgentAuthorDecision.APPROVE_IMPORT,
                              actor='Synthetic Author', expected_output_fingerprint='0'*64)
    approved = service.decide_output(task.task_id, AgentAuthorDecision.APPROVE_IMPORT,
                                    actor='Synthetic Author', expected_output_fingerprint=snapshot.fingerprint)
    assert approved.approved_output_fingerprint == snapshot.fingerprint
    with pytest.raises(ValueError, match='named author'):
        AgentAssistedWorkflow(project, OrchestratorService(project.parent)).import_approved_output(task.task_id, actor=' ')
    assert not (project / 'working' / 'agent_gap_analysis_staging.json').exists()
    decision = service.registry.run_dir(run.run_id) / 'author_decision.json'
    original = decision.read_bytes()
    changed = json.loads(original)
    changed['output_fingerprint'] = '0'*64
    decision.write_text(json.dumps(changed))
    with pytest.raises(PermissionError, match='receipt is inconsistent'):
        AgentAssistedWorkflow(project, OrchestratorService(project.parent)).import_approved_output(task.task_id, actor='Synthetic Author')
    assert not (project / 'working' / 'agent_gap_analysis_staging.json').exists()
    decision.write_bytes(original)
    result = AgentAssistedWorkflow(project, OrchestratorService(project.parent)).import_approved_output(task.task_id, actor='Synthetic Author')
    assert result.imported
    assert service.registry.load_task(task.task_id).status is AgentTaskStatus.IMPORTED


def test_legacy_unbound_validated_output_requires_new_run(project):
    from scholarly_revision.models.agent_run import AgentAuthorDecision
    service, task, run = _validated_gap_output(project)
    service.registry.save_run(run.model_copy(update={'validated_output_sha256': None}))
    with pytest.raises(ValueError, match='fingerprint missing'):
        service.decide_output(task.task_id, AgentAuthorDecision.APPROVE_IMPORT, actor='Synthetic Author')


@pytest.mark.parametrize('when', ['before_approval', 'after_approval'])
@pytest.mark.parametrize('damage', ['source', 'queued_context', 'missing_context', 'current_context'])
def test_stale_agent_context_blocks_output_without_mutation(project, when, damage):
    from scholarly_revision.models.agent_run import AgentAuthorDecision
    from scholarly_revision.workflows.agent_assisted_workflow import AgentAssistedWorkflow
    service, task, run = _validated_gap_output(project)
    if when == 'after_approval':
        service.decide_output(task.task_id, AgentAuthorDecision.APPROVE_IMPORT,
                              actor='Synthetic Author')
    directory = service.registry.run_dir(run.run_id)
    if damage == 'source':
        path = project / 'working' / 'reviewer_comments.json'
    elif damage == 'current_context':
        path = service.registry.tasks_dir / f'{task.task_id}.context.json'
    else:
        path = directory / 'context_manifest.json'
    if damage == 'missing_context':
        path.unlink()
    else:
        path.write_bytes(path.read_bytes() + b' ')
    tracked = [service.registry.task_path(task.task_id), directory / 'run_manifest.json',
               directory / 'author_decision.json']
    before = {p: p.read_bytes() for p in tracked}
    with pytest.raises(ValueError, match='agent context source changed|agent context hash changed|artifact missing'):
        if when == 'before_approval':
            service.decide_output(task.task_id, AgentAuthorDecision.APPROVE_IMPORT,
                                  actor='Synthetic Author')
        else:
            AgentAssistedWorkflow(project, OrchestratorService(project.parent)).import_approved_output(
                task.task_id, actor='Synthetic Author')
    assert {p: p.read_bytes() for p in tracked} == before
    assert not (project / 'working' / 'agent_gap_analysis_staging.json').exists()


@pytest.mark.parametrize('interruption', ['before_status', 'between_status_writes'])
@pytest.mark.parametrize('retry', ['exact', 'other_actor', 'changed_stage', 'stale_source'])
def test_retry_partial_gap_after_staging(project, monkeypatch, retry, interruption):
    from scholarly_revision.models.agent_run import AgentAuthorDecision, AgentRunStatus
    from scholarly_revision.services.project_state_service import ProjectStateService
    from scholarly_revision.workflows.agent_assisted_workflow import AgentAssistedWorkflow

    service, task, run = _validated_gap_output(project)
    actor = 'Synthetic Author'
    service.decide_output(task.task_id, AgentAuthorDecision.APPROVE_IMPORT, actor=actor)

    def interrupt(*args, **kwargs):
        raise OSError('synthetic interruption before import status')

    def gap_events():
        return [event for event in ProjectStateService(project).timeline()
                if event.event_type == 'AGENT_GAP_OUTPUT_IMPORTED']

    workspace = OrchestratorService(project.parent)
    first = AgentAssistedWorkflow(project, workspace)
    if interruption == 'between_status_writes':
        monkeypatch.setattr(first.tasks.registry, 'save_task', interrupt)
    else:
        monkeypatch.setattr(first.tasks, 'mark_imported', interrupt)
    with pytest.raises(OSError, match='synthetic interruption'):
        first.import_approved_output(task.task_id, actor=actor)
    assert service.registry.load_task(task.task_id).status is AgentTaskStatus.APPROVED
    stage = project / 'working' / 'agent_gap_analysis_staging.json'
    assert len(gap_events()) == 1
    recorded = service.registry.run_dir(run.run_id) / 'run_manifest.json'
    prior_run = recorded.read_bytes()
    expected_status = (AgentRunStatus.IMPORTED if interruption == 'between_status_writes'
                       else AgentRunStatus.APPROVED)
    assert service.registry.load_run(run.run_id).status is expected_status

    fresh = AgentAssistedWorkflow(project, workspace)
    if retry == 'changed_stage':
        stage.write_bytes(stage.read_bytes() + b' ')
    elif retry == 'stale_source':
        source = project / 'working' / 'reviewer_comments.json'
        source.write_bytes(source.read_bytes() + b' ')
    elif retry == 'other_actor':
        actor = 'Other Synthetic Author'
    before = stage.read_bytes()

    if retry == 'exact':
        result = fresh.import_approved_output(task.task_id, actor=actor)
        assert result.imported and result.staged and result.record_count == 1
        assert service.registry.load_task(task.task_id).status is AgentTaskStatus.IMPORTED
    else:
        with pytest.raises((ValueError, PermissionError), match='changed|same actor'):
            fresh.import_approved_output(task.task_id, actor=actor)
        assert service.registry.load_task(task.task_id).status is AgentTaskStatus.APPROVED
    assert stage.read_bytes() == before
    assert len(gap_events()) == 1
    if interruption == 'between_status_writes':
        assert recorded.read_bytes() == prior_run
    if retry == 'exact':
        with pytest.raises(PermissionError, match='explicit APPROVE_IMPORT'):
            fresh.import_approved_output(task.task_id, actor=actor)
    finished = [e for e in ProjectStateService(project).timeline()
                if e.event_type == 'AGENT_OUTPUT_IMPORTED']
    assert len(finished) == (1 if retry == 'exact' else 0)


@pytest.mark.parametrize('case', ['exact', 'actor', 'staging', 'source', 'approval', 'timeline'])
def test_repair_partial_gap_completion_audit_only(project, monkeypatch, case):
    from scholarly_revision.models.agent_run import AgentAuthorDecision, AgentRunStatus
    from scholarly_revision.services.project_state_service import ProjectStateService
    from scholarly_revision.workflows.agent_assisted_workflow import AgentAssistedWorkflow

    service, task, run = _validated_gap_output(project)
    actor = 'Synthetic Author'
    service.decide_output(task.task_id, AgentAuthorDecision.APPROVE_IMPORT, actor=actor)

    def interrupt(*args, **kwargs):
        raise OSError('synthetic interruption before final audit append')

    workspace = OrchestratorService(project.parent)
    first = AgentAssistedWorkflow(project, workspace)
    if case == 'timeline':
        monkeypatch.setattr(first.tasks.state, '_append', interrupt)
    else:
        monkeypatch.setattr(first.tasks.state, 'record_event', interrupt)
    with pytest.raises(OSError, match='synthetic interruption'):
        first.import_approved_output(task.task_id, actor=actor)
    assert service.registry.load_task(task.task_id).status is AgentTaskStatus.IMPORTED
    assert service.registry.load_run(run.run_id).status is AgentRunStatus.IMPORTED
    state = ProjectStateService(project)
    completion = lambda: [e for e in state.timeline() if e.event_type == 'AGENT_OUTPUT_IMPORTED']
    assert not completion()

    stage = project / 'working' / 'agent_gap_analysis_staging.json'
    directory = service.registry.run_dir(run.run_id)
    source = project / 'working' / 'reviewer_comments.json'
    receipt = directory / 'author_decision.json'
    if case == 'actor':
        actor = 'Other Synthetic Author'
    elif case in {'staging', 'source'}:
        path = stage if case == 'staging' else source
        path.write_bytes(path.read_bytes() + b' ')
    elif case == 'approval':
        decision = json.loads(receipt.read_bytes())
        decision['output_fingerprint'] = '0' * 64
        receipt.write_text(json.dumps(decision), encoding='utf-8')
    snapshot = {p: p.read_bytes() for p in (
        stage, directory / 'run_manifest.json', receipt, source,
        service.registry.task_path(task.task_id),
    )}

    fresh = AgentAssistedWorkflow(project, workspace)
    if case == 'exact':
        repair = fresh.repair_partial_gap_import_audit(task.task_id, actor=actor)
        assert repair.imported and repair.staged and repair.record_count == 1
        assert completion()[0].details['recovered_missing_audit'] is True
        with pytest.raises(ValueError, match='already recorded'):
            fresh.repair_partial_gap_import_audit(task.task_id, actor=actor)
        assert len(completion()) == 1
    else:
        audit_before = state.timeline_path.read_bytes()
        with pytest.raises((ValueError, PermissionError), match='changed|same actor|inconsistent|not continuous'):
            fresh.repair_partial_gap_import_audit(task.task_id, actor=actor)
        assert state.timeline_path.read_bytes() == audit_before
        assert not completion()
    assert all(p.read_bytes() == data for p, data in snapshot.items())


@pytest.mark.parametrize('modified', [False, True])
def test_pre_audit_gap_interruption_refuses_to_replay_uncorroborated_staging(project, monkeypatch, modified):
    from scholarly_revision.models.agent_run import AgentAuthorDecision
    from scholarly_revision.workflows.agent_assisted_workflow import AgentAssistedWorkflow

    service, task, run = _validated_gap_output(project)
    actor = 'Synthetic Author'
    service.decide_output(task.task_id, AgentAuthorDecision.APPROVE_IMPORT, actor=actor)
    orchestrator = OrchestratorService(project.parent)
    first = AgentAssistedWorkflow(project, orchestrator)

    def interrupted(*args, **kwargs):
        raise OSError('synthetic interruption before staging receipt')

    monkeypatch.setattr(first, '_event', interrupted)
    with pytest.raises(OSError, match='synthetic interruption'):
        first.import_approved_output(task.task_id, actor=actor)
    stage = project / 'working' / 'agent_gap_analysis_staging.json'
    if modified:
        stage.write_bytes(stage.read_bytes() + b' ')
    snapshot = {p: p.read_bytes() for p in (
        stage, first.state.timeline_path, first.state.state_path,
        service.registry.task_path(task.task_id),
        service.registry.run_dir(run.run_id) / 'run_manifest.json',
        service.registry.run_dir(run.run_id) / 'author_decision.json',
    )}
    fresh = AgentAssistedWorkflow(project, orchestrator)
    with pytest.raises(ValueError, match='gap staging is not backed by a current audit receipt'):
        fresh.import_approved_output(task.task_id, actor=actor)
    assert all(p.read_bytes() == data for p, data in snapshot.items())
    assert service.registry.load_task(task.task_id).status is AgentTaskStatus.APPROVED


def test_new_gap_import_can_extend_audited_staging(project):
    from scholarly_revision.models.agent_run import AgentAuthorDecision
    from scholarly_revision.workflows.agent_assisted_workflow import AgentAssistedWorkflow

    actor = 'Synthetic Author'
    workspace = OrchestratorService(project.parent)
    for index in range(2):
        service, task, _ = _validated_gap_output(project, comment_index=index)
        service.decide_output(task.task_id, AgentAuthorDecision.APPROVE_IMPORT, actor=actor)
        result = AgentAssistedWorkflow(project, workspace).import_approved_output(task.task_id, actor=actor)
        assert result.imported and result.staged
