'''Import only validated, explicitly approved Agent output through governed workflows.'''
from __future__ import annotations
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from scholarly_revision.models.agent_run import AgentAuthorDecision, AgentRunStatus
from scholarly_revision.models.agent_task import AgentTaskStatus, AgentTaskType
from scholarly_revision.models.enums import ApprovalState
from scholarly_revision.models.reviewer import ReviewerComment, RevisionAction
from scholarly_revision.services.agent_run_registry import AgentRunRegistry
from scholarly_revision.services.agent_output_integrity import (
    scoped_artifact_sha256, validated_output_snapshot,
)
from scholarly_revision.services.agent_task_service import AgentTaskService
from scholarly_revision.services.gap_analysis_service import read_json, write_json
from scholarly_revision.services.orchestrator_service import OrchestratorService
from scholarly_revision.services.project_state_service import ProjectStateService

@dataclass(frozen=True, slots=True)
class AgentImportResult:
    task_id: str
    task_type: str
    imported: bool
    staged: bool
    record_count: int
    message: str

class AgentAssistedWorkflow:
    def __init__(self, project_root: str | Path, orchestrator: OrchestratorService | None = None) -> None:
        self.root = Path(project_root).expanduser().resolve()
        self.registry = AgentRunRegistry(self.root)
        self.tasks = AgentTaskService(self.root)
        self.orchestrator = orchestrator or OrchestratorService()
        self.state = ProjectStateService(self.root)

    def import_approved_output(self, task_id: str, *, actor: str) -> AgentImportResult:
        actor = actor.strip()
        if not actor:
            raise ValueError('a named author is required to import agent output')
        task = self.registry.load_task(task_id)
        if task.status is not AgentTaskStatus.APPROVED or not task.active_run_id:
            raise PermissionError('Agent output requires explicit APPROVE_IMPORT before import')
        run = self.registry.load_run(task.active_run_id)
        if run.status is AgentRunStatus.IMPORTED and task.task_type is AgentTaskType.GAP_ANALYSIS:
            return self._recover_partial_gap_status(task, run, actor)
        if (
            run.status is not AgentRunStatus.APPROVED
            or run.author_decision is not AgentAuthorDecision.APPROVE_IMPORT
            or not run.validation_passed
        ):
            raise PermissionError('run is not valid and author-approved')
        snapshot = validated_output_snapshot(self.registry, task, run, require_approval=True)
        output = snapshot.data
        handlers = {
            AgentTaskType.COMMENT_INTERPRETATION: self._comments,
            AgentTaskType.REVISION_PLAN_DRAFT: self._plan,
            AgentTaskType.REVISION_TEXT_DRAFT: self._drafts,
            AgentTaskType.PREAPPLICATION_RESPONSE_DRAFT: self._preapplication_responses,
            AgentTaskType.REFERENCE_NEED_ANALYSIS: self._notes,
            AgentTaskType.SEMANTIC_QA_REVIEW: self._semantic_qa,
            AgentTaskType.RESPONSE_LETTER_DRAFT: self._responses,
            AgentTaskType.GENERAL_RESEARCH_NOTE: self._notes,
        }
        if task.task_type is AgentTaskType.GAP_ANALYSIS:
            staged, count, message = self._gap_retry_or_stage(task, run, snapshot, actor)
        else:
            staged, count, message = handlers[task.task_type](task, output, actor)
        self.tasks.mark_imported(task_id, actor=actor)
        return AgentImportResult(
            task_id=task_id, task_type=task.task_type.value, imported=True,
            staged=staged, record_count=count, message=message,
        )

    def _comments(self, task, output, actor):
        path = self.root / 'working' / 'reviewer_comments.json'
        existing = [ReviewerComment.model_validate(item) for item in read_json(path)]
        incoming = {
            item.comment_id: item
            for item in (
                ReviewerComment.model_validate(raw) for raw in output['interpretations']
            )
        }
        fields = {
            'normalized_comment', 'categories', 'priority', 'interpretation',
            'required_actions', 'target_sections', 'shared_with', 'manual_review_required',
        }
        merged = []
        for current in existing:
            candidate = incoming.get(current.comment_id)
            if candidate is None:
                merged.append(current)
                continue
            updates = {name: getattr(candidate, name) for name in fields}
            merged.append(current.model_copy(update=updates))
        write_json(path, [item.model_dump(mode='json') for item in merged])
        self._event('AGENT_INTERPRETATIONS_IMPORTED', actor, task, len(incoming))
        return False, len(incoming), 'Approved interpretations imported; manuscript unchanged.'

    def repair_partial_gap_import_audit(self, task_id: str, *, actor: str) -> AgentImportResult:
        """Explicit maintenance path; never replays import handlers or status writes."""
        actor = actor.strip()
        if not actor:
            raise ValueError('a named author is required to repair import audit')
        registered = self.registry.load_task(task_id)
        with self.registry.lock(f'import-finalize-{registered.task_id}'):
            task = self.registry.load_task(registered.task_id)
            if task.status is not AgentTaskStatus.IMPORTED or not task.active_run_id:
                raise PermissionError('audit repair requires an already imported task')
            run = self.registry.load_run(task.active_run_id)
            snapshot = validated_output_snapshot(
                self.registry, task, run, require_approval=True, recovering_partial_gap=True,
            )
            state = self.state.load()
            events = self.state.timeline()
            if (state.project_id != task.project_id or len(events) != state.sequence + 1
                    or any(event.sequence != i or event.project_id != state.project_id
                           for i, event in enumerate(events))):
                raise ValueError('project audit timeline is not continuous; manual review required')
            if any(event.event_type == 'AGENT_OUTPUT_IMPORTED'
                   and event.details.get('task_id') == task.task_id
                   and event.details.get('run_id') == run.run_id for event in events):
                raise ValueError('import completion audit already recorded')
            count = self._checked_gap_staging(task, run, snapshot, actor, events)
            if count is None:
                raise ValueError('exact partial gap staging receipt is required')
            self.state.record_event(
                event_type='AGENT_OUTPUT_IMPORTED', action='import_agent_output', actor=actor,
                details={'task_id': task.task_id, 'task_type': task.task_type.value,
                         'task_status': task.status.value, 'run_id': run.run_id,
                         'recovered_missing_audit': True},
            )
            return AgentImportResult(
                task.task_id, task.task_type.value, True, True, count,
                'Existing partial gap import verified; missing audit recorded.',
            )

    def _recover_partial_gap_status(self, task, run, actor):
        with self.registry.lock(f'import-finalize-{task.task_id}'):
            return self._finish_partial_gap_status(task, run, actor)

    def _finish_partial_gap_status(self, task, run, actor):
        snapshot = validated_output_snapshot(
            self.registry, task, run, require_approval=True, recovering_partial_gap=True,
        )
        events = self.state.timeline()
        count = self._checked_gap_staging(task, run, snapshot, actor, events)
        if count is None or any(
            event.event_type == 'AGENT_OUTPUT_IMPORTED'
            and event.details.get('task_id') == task.task_id
            and event.details.get('run_id') == run.run_id
            for event in events
        ):
            raise ValueError('split import status requires exact staging and no completion audit')
        updated = task.model_copy(update={'status': AgentTaskStatus.IMPORTED,
                                          'updated_at': datetime.now(UTC)})
        self.registry.save_task_if_unchanged(task, updated)
        self.state.record_event(
            event_type='AGENT_OUTPUT_IMPORTED', action='import_agent_output', actor=actor,
            details={'task_id': task.task_id, 'task_type': task.task_type.value,
                     'task_status': updated.status.value, 'run_id': run.run_id,
                     'recovered_split_status': True},
        )
        return AgentImportResult(task.task_id, task.task_type.value, True, True, count,
                                 'Existing exact partial gap staging verified; task status recovered.')

    def _checked_gap_staging(self, task, run, snapshot, actor, events):
        path = self.root / 'working' / 'agent_gap_analysis_staging.json'
        staged = [
            event for event in events
            if event.event_type == 'AGENT_GAP_OUTPUT_IMPORTED'
            and event.details.get('task_id') == task.task_id
            and event.details.get('run_id') == run.run_id
        ]
        count = len(snapshot.data['assessments'])
        if staged:
            if len(staged) != 1:
                raise ValueError('ambiguous partial gap staging receipt; manual review required')
            receipt = staged[0]
            if receipt.actor != actor:
                raise PermissionError('only the same actor may retry partial gap staging')
            if (receipt.project_id != task.project_id
                    or receipt.details.get('review_fingerprint') != snapshot.fingerprint
                    or receipt.details.get('record_count') != count
                    or receipt.details.get('staging_sha256') != scoped_artifact_sha256(self.root, path)):
                raise ValueError('partial gap staging or its receipt changed; manual review required')
            return count
        return None

    def _gap_retry_or_stage(self, task, run, snapshot, actor):
        state = self.state.load()
        events = self.state.timeline()
        if (state.project_id != task.project_id or len(events) != state.sequence + 1
                or any(event.sequence != i or event.project_id != state.project_id
                       for i, event in enumerate(events))):
            raise ValueError('project audit timeline is not continuous; manual review required')
        count = self._checked_gap_staging(task, run, snapshot, actor, events)
        if count is not None:
            return True, count, 'Existing exact partial gap staging verified; import status completed.'
        path = self.root / 'working' / 'agent_gap_analysis_staging.json'
        previous = next((event for event in reversed(events)
                         if event.event_type == 'AGENT_GAP_OUTPUT_IMPORTED'), None)
        if path.exists() or path.is_symlink() or previous is not None:
            if (previous is None or not previous.details.get('staging_sha256')
                    or not path.is_file()
                    or previous.details['staging_sha256'] != scoped_artifact_sha256(self.root, path)):
                raise ValueError('gap staging is not backed by a current audit receipt; manual review required')
        receipt_key = {'run_id': run.run_id, 'review_fingerprint': snapshot.fingerprint}
        return self._gap(task, snapshot.data, actor, path, receipt_key)

    def _gap(self, task, output, actor, path, receipt_key):
        current = read_json(path) if path.is_file() else {'assessments': []}
        merged = {item['comment_id']: item for item in current['assessments']}
        merged.update({item['comment_id']: item for item in output['assessments']})
        payload = {'schema_version': 1, 'assessments': list(merged.values())}
        write_json(path, payload)
        all_comments = {
            item['comment_id'] for item in read_json(
                self.root / 'working' / 'reviewer_comments.json'
            )
        }
        complete = set(merged) == all_comments
        if complete:
            self.orchestrator.import_gap_analysis(self.root, path, actor=actor)
        extra = None if complete else {
            **receipt_key, 'staging_sha256': scoped_artifact_sha256(self.root, path),
        }
        self._event('AGENT_GAP_OUTPUT_IMPORTED', actor, task, len(output['assessments']), extra=extra)
        return not complete, len(output['assessments']), (
            'All comments covered; governed gap import completed.'
            if complete else 'Approved records staged; remaining comments are still required.'
        )

    def _plan(self, task, output, actor):
        path = self.root / 'working' / 'revision_plan.json'
        plan = read_json(path) if path.is_file() else {
            'schema_version': 1, 'actions': [], 'approval_gate_status': 'READY_FOR_REVIEW',
        }
        existing = {
            item.action_id: item
            for item in (RevisionAction.model_validate(raw) for raw in plan.get('actions', []))
        }
        for raw in output['actions']:
            item = RevisionAction.model_validate(raw)
            prior = existing.get(item.action_id)
            if prior and prior.approval_state is not ApprovalState.PENDING:
                raise ValueError(f'cannot replace decided revision action: {item.action_id}')
            existing[item.action_id] = item
        plan['actions'] = [item.model_dump(mode='json') for item in existing.values()]
        plan['approval_gate_status'] = 'READY_FOR_REVIEW'
        plan['approval_inferred'] = False
        write_json(path, plan)
        self._event('AGENT_PLAN_DRAFT_IMPORTED', actor, task, len(output['actions']))
        return False, len(output['actions']), 'Draft actions imported as PENDING; Gate 1 remains open.'

    def _drafts(self, task, output, actor):
        template_path = self.root / 'working' / 'revision_draft_template.json'
        if not template_path.is_file():
            raise FileNotFoundError('prepare governed revision drafts before Agent drafting')
        template = read_json(template_path)
        template_by_action = {
            item['action_id']: item for item in template.get('drafts', [])
            if isinstance(item, dict) and item.get('action_id')
        }
        stage_path = self.root / 'working' / 'agent_revision_draft_staging.json'
        staged = read_json(stage_path) if stage_path.is_file() else {'drafts': []}
        merged = {
            item['action_id']: item for item in staged.get('drafts', [])
            if isinstance(item, dict) and item.get('action_id')
        }
        for draft in output['drafts']:
            action_id = draft['action_id']
            base = template_by_action.get(action_id)
            if base is None:
                raise ValueError(f'Agent draft is not in the prepared template: {action_id}')
            if draft['draft_id'] != base['draft']['draft_id']:
                raise ValueError(f'Agent draft changed prepared draft ID: {action_id}')
            merged[action_id] = {
                'action_id': action_id,
                'exact_reviewer_comments': base['exact_reviewer_comments'],
                'approved_action_text': base['approved_action_text'],
                'draft': draft,
            }
        package = {
            'schema_version': 1, 'source_document_hash': template['source_document_hash'],
            'drafts': list(merged.values()), 'approval_inferred': False,
        }
        write_json(stage_path, package)
        complete = set(merged) == set(template_by_action)
        if complete:
            self.orchestrator.import_revision_drafts(self.root, stage_path, actor=actor)
        self._event('AGENT_REVISION_TEXT_IMPORTED', actor, task, len(output['drafts']))
        return not complete, len(output['drafts']), (
            'All prepared drafts imported for explicit Gate 2 decisions.'
            if complete else 'Approved draft staged; remaining prepared drafts are required.'
        )

    def _responses(self, task, output, actor):
        path = self.root / 'working' / 'agent_response_staging.json'
        current = read_json(path) if path.is_file() else {'entries': []}
        merged = {item['comment_id']: item for item in current['entries']}
        merged.update({item['comment_id']: item for item in output['entries']})
        payload = {'schema_version': 1, 'entries': list(merged.values())}
        write_json(path, payload)
        expected = {
            item['comment_id'] for item in read_json(
                self.root / 'working' / 'reviewer_comments.json'
            )
        }
        complete = set(merged) == expected
        if complete:
            self.orchestrator.generate_response(self.root, path, actor=actor)
        self._event('AGENT_RESPONSE_DRAFT_IMPORTED', actor, task, len(output['entries']))
        return not complete, len(output['entries']), (
            'Complete approved response draft sent through governed generation.'
            if complete else 'Approved response entries staged; every comment must be represented.'
        )

    def _preapplication_responses(self, task, output, actor):
        path = self.root / 'working' / 'comment_approval_working.json'
        if not path.is_file():
            template = self.root / 'working' / 'comment_approval_template.json'
            if not template.is_file():
                raise FileNotFoundError(
                    'prepare comment approval before importing response drafts'
                )
            write_json(path, read_json(template))
        payload = read_json(path)
        by_comment = {
            item['comment_id']: item for item in payload.get('records', [])
        }
        for response in output['responses']:
            record = by_comment.get(response['comment_id'])
            if record is None:
                raise ValueError(
                    f"unknown comment approval record: {response['comment_id']}"
                )
            if record.get('decision'):
                raise ValueError('cannot replace a researcher-decided response')
            record['proposed_response'] = response['proposed_response']
            record['agent_uncertainties'] = response.get('uncertainties', [])
        write_json(path, payload)
        self._event(
            'AGENT_PREAPPLICATION_RESPONSE_IMPORTED',
            actor,
            task,
            len(output['responses']),
        )
        return False, len(output['responses']), (
            'Proposed responses staged for the mandatory researcher approval gate.'
        )

    def _semantic_qa(self, task, output, actor):
        path = self.root / 'audit' / 'semantic_qa_findings.json'
        current = read_json(path) if path.is_file() else {
            'lane': 'OPTIONAL_SEMANTIC', 'deterministic_qa_replaced': False, 'findings': [],
        }
        current['findings'].extend(output['findings'])
        write_json(path, current)
        self._event('AGENT_SEMANTIC_QA_IMPORTED', actor, task, len(output['findings']))
        return False, len(output['findings']), 'Semantic findings recorded separately from deterministic QA.'

    def _notes(self, task, output, actor):
        key = 'reference_needs' if 'reference_needs' in output else 'notes'
        path = self.root / 'working' / 'agent_research_notes.json'
        current = read_json(path) if path.is_file() else {'reference_needs': [], 'notes': []}
        current[key].extend(output[key])
        write_json(path, current)
        self._event('AGENT_RESEARCH_OUTPUT_IMPORTED', actor, task, len(output[key]))
        return False, len(output[key]), 'Approved research notes imported; no manuscript text changed.'

    def _event(self, event_type, actor, task, count, *, extra=None):
        self.state.record_event(
            event_type=event_type, action='import_approved_agent_output', actor=actor,
            details={'task_id': task.task_id, 'task_type': task.task_type.value,
                     'record_count': count, **(extra or {})},
        )
