'''Unified local facade over the existing deterministic revision workflows.'''

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.resources import as_file, files
from pathlib import Path
from typing import Any

from scholarly_revision.models.enums import (
    ApprovalDecision, ResultStatus, RevisionTextDecision,
)
from scholarly_revision.models.comment_approval import CommentApprovalDecision
from scholarly_revision.models.project import InputFiles
from scholarly_revision.models.release import FinalReleaseReport, ReleaseManifest
from scholarly_revision.models.project_state import ProjectState, ProjectStateRecord
from scholarly_revision.models.reviewer import ReviewerComment, RevisionAction
from scholarly_revision.models.revision_draft import (
    RevisionDraft, RevisionTextDecisionRecord,
)
from scholarly_revision.services.approval_service import approval_gate_status, record_decision
from scholarly_revision.services.config_loader import load_project_manifest, save_project_manifest
from scholarly_revision.services.comment_approval_service import (
    APPROVAL_PACKET,
    APPROVAL_TEMPLATE,
    APPROVAL_WORKING,
    eligible_draft_ids,
    invalidate_comment_approval,
    prepare_comment_approval,
    record_comment_approval_decision,
)
from scholarly_revision.services.final_release_service import current_final_release_approval
from scholarly_revision.services.gap_analysis_service import read_json, write_json
from scholarly_revision.services.manual_visual_qa_service import (
    evaluate_manual_visual_qa, import_manual_visual_qa_decisions, prepare_manual_visual_qa_template,
    preserve_visual_review_receipt, stale_approved_visual_review,
)
from scholarly_revision.services.project_registry import ProjectRegistry
from scholarly_revision.services.project_state_service import ProjectStateService
from scholarly_revision.services.project_workspace import copy_input_file, sha256_file
from scholarly_revision.services.real_project_checklist_service import (
    RealProjectChecklistService,
)
from scholarly_revision.services.qa_report_service import apply_qa_decisions, verify_qa_resolutions
from scholarly_revision.services.qa_currency_service import qa_report_current
from scholarly_revision.services.response_verification_service import response_report_current
from scholarly_revision.services.response_letter_service import load_response_sources
from scholarly_revision.services.response_only_service import (
    RESPONSES_FILE, RESPONSES_RECEIPT, REVIEW_FILE, approve_response_only_exact_responses,
    build_response_only_review, has_response_only_plan, pin_response_only_plan,
    prepare_response_only_exact_responses, prepare_response_only_review,
)
from scholarly_revision.services.revision_drafting_service import load_project_revision_sources
from scholarly_revision.services.response_only_application_service import (
    APPROVAL_EVENT, apply_response_only_outputs, response_only_approval_logged, verify_response_only_outputs,
)
from scholarly_revision.services.revision_text_approval_service import (
    record_revision_text_decision,
)
from scholarly_revision.tools.docx_reader import read_docx
from scholarly_revision.tools.release_package_builder import (
    ReleasePackageResult, read_verified_release_files,
)
from scholarly_revision.tools.workbook_builder import (
    update_comment_approval_workbook,
    update_revision_execution_workbook,
    update_revision_workbook,
)
from scholarly_revision.workflows.finalization_workflow import (
    build_submission_package, generate_response_letter,
    prepare_response_drafts, run_final_consistency_check, verify_response_letter,
)
from scholarly_revision.workflows.gap_analysis_workflow import (
    import_and_plan, prepare_gap_analysis,
)
from scholarly_revision.workflows.intake_workflow import IntakeRequest, run_intake_workflow
from scholarly_revision.workflows.revision_execution_workflow import (
    apply_approved_revisions, import_completed_revision_drafts,
    import_completed_text_decisions, prepare_revision_drafts,
    verify_revision_outputs,
)
from scholarly_revision.workflows.scientific_qa_workflow import run_scientific_qa_workflow


@dataclass(frozen=True, slots=True)
class NewProjectRequest:
    workspace_root: Path
    project_name: str
    manuscript_id: str
    manuscript_title: str
    journal: str
    revision_round: int
    reviewer_count: int
    manuscript_language: str
    response_language: str
    citation_style: str
    result_status: ResultStatus | str
    reviewer_file: Path
    manuscript_file: Path
    editor_letter: Path | None = None
    result_registry: Path | None = None
    reference_registry: Path | None = None
    response_sample: Path | None = None
    previous_manuscript: Path | None = None
    journal_template: Path | None = None


ACTION_STATES: dict[str, set[ProjectState]] = {
    'complete_intake_review': {ProjectState.INTAKE_REVIEW},
    'prepare_gap_analysis': {ProjectState.GAP_ANALYSIS_PENDING},
    'import_gap_analysis': {ProjectState.GAP_ANALYSIS_PENDING},
    'record_plan_decision': {ProjectState.PLAN_APPROVAL, ProjectState.BLOCKED},
    'prepare_revision_drafts': {ProjectState.REVISION_DRAFTING},
    'prepare_response_only_review': {ProjectState.REVISION_DRAFTING},
    'prepare_response_only_exact_responses': {ProjectState.TEXT_APPROVAL},
    'approve_response_only_exact_responses': {ProjectState.TEXT_APPROVAL},
    'apply_response_only_outputs': {ProjectState.TEXT_APPROVAL, ProjectState.REVISION_APPLICATION},
    'import_revision_drafts': {ProjectState.REVISION_DRAFTING},
    'import_text_decisions': {ProjectState.TEXT_APPROVAL},
    'prepare_comment_approval': {ProjectState.TEXT_APPROVAL},
    'record_comment_approval': {ProjectState.TEXT_APPROVAL},
    'apply_revisions': {ProjectState.REVISION_APPLICATION},
    'run_scientific_qa': {ProjectState.SCIENTIFIC_QA},
    'import_qa_decisions': {ProjectState.SCIENTIFIC_QA, ProjectState.BLOCKED},
    'prepare_response': {ProjectState.RESPONSE_PREPARATION},
    'generate_response': {ProjectState.RESPONSE_PREPARATION},
    'verify_response': {ProjectState.RESPONSE_PREPARATION},
    'prepare_visual_qa': {ProjectState.VISUAL_QA},
    'record_visual_qa': {ProjectState.VISUAL_QA, ProjectState.BLOCKED},
    'reopen_visual_qa': {ProjectState.READY_FOR_RELEASE},
    'final_release': {ProjectState.READY_FOR_RELEASE},
}


def _validate_json_file(path: Path, label: str) -> None:
    if path.suffix.lower() != '.json':
        raise ValueError(f'{label} must be a JSON file')
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f'{label} is not readable JSON') from exc
    if not isinstance(payload, (dict, list)):
        raise ValueError(f'{label} must contain a JSON object or list')


class OrchestratorService:
    '''State-aware application service; no scientific prose is generated here.'''

    def __init__(self, workspace_root: str | Path) -> None:
        self.registry = ProjectRegistry(workspace_root)

    def _services(self, project_root: str | Path) -> tuple[Path, ProjectStateService]:
        root = Path(project_root).expanduser().resolve()
        return root, ProjectStateService(root)

    def _sync(self, state: ProjectStateRecord) -> ProjectStateRecord:
        self.registry.update_state(state.project_id, state.state)
        return state

    def _require(self, project_root: str | Path, action: str) -> tuple[Path, ProjectStateService]:
        root, states = self._services(project_root)
        current = states.load()
        allowed = ACTION_STATES.get(action, set())
        if current.state not in allowed:
            raise ValueError(
                f'action {action} is invalid while project state is {current.state.value}'
            )
        if current.state is ProjectState.BLOCKED:
            required_prior = {
                'record_plan_decision': ProjectState.PLAN_APPROVAL,
                'import_qa_decisions': ProjectState.SCIENTIFIC_QA,
                'record_visual_qa': ProjectState.VISUAL_QA,
            }.get(action)
            if required_prior is None or current.blocked_from is not required_prior:
                raise ValueError(
                    f'action {action} cannot resolve blockers from '
                    f'{current.blocked_from.value if current.blocked_from else UNKNOWN}'
                )
        if action in {'prepare_revision_drafts', 'import_revision_drafts', 'import_text_decisions',
                      'prepare_comment_approval', 'record_comment_approval', 'apply_revisions'} \
                and has_response_only_plan(root):
            raise ValueError('response-only plan cannot authorize a manuscript edit workflow')
        if action in {'prepare_response', 'generate_response', 'verify_response',
                      'prepare_visual_qa', 'record_visual_qa'} and has_response_only_plan(root):
            if not qa_report_current(root, read_json(root / 'audit' / 'scientific_qa_report.json')):
                raise ValueError('response-only workflow requires current scientific QA')
            if action in {'prepare_visual_qa', 'record_visual_qa'} and not response_report_current(
                root, read_json(root / 'audit' / 'response_verification_report.json')
            ):
                raise ValueError('response-only visual review requires current response verification')
        return root, states

    @staticmethod
    def validate_new_project(request: NewProjectRequest) -> None:
        if request.revision_round < 1 or request.reviewer_count < 1:
            raise ValueError('revision round and reviewer count must be positive')
        required_text = {
            'project name': request.project_name,
            'manuscript ID': request.manuscript_id,
            'manuscript title': request.manuscript_title,
            'journal': request.journal,
            'manuscript language': request.manuscript_language,
            'response language': request.response_language,
            'citation style': request.citation_style,
        }
        for label, value in required_text.items():
            if not value.strip():
                raise ValueError(f'{label} must not be blank')
        for label, path in (
            ('reviewer file', request.reviewer_file),
            ('manuscript file', request.manuscript_file),
            ('editor letter', request.editor_letter),
            ('response sample', request.response_sample),
            ('previous manuscript', request.previous_manuscript),
            ('journal template', request.journal_template),
        ):
            if path is None:
                continue
            if path.suffix.lower() != '.docx':
                raise ValueError(f'{label} must be DOCX')
            read_docx(path)
        for label, path in (
            ('result registry', request.result_registry),
            ('reference registry', request.reference_registry),
        ):
            if path is not None:
                _validate_json_file(path, label)

    def create_project(
        self, request: NewProjectRequest, *, actor: str,
    ) -> ProjectStateRecord:
        self.validate_new_project(request)
        result = run_intake_workflow(IntakeRequest(
            workspace_root=request.workspace_root,
            project_name=request.project_name,
            manuscript_id=request.manuscript_id,
            reviewer_file=request.reviewer_file,
            manuscript_file=request.manuscript_file,
            journal=request.journal,
            reviewer_count=request.reviewer_count,
            force=False,
        ))
        root = result.workspace.root
        optional: dict[str, str | None] = {
            'editor_letter': None, 'result_registry': None,
            'reference_registry': None, 'response_sample': None,
            'previous_manuscript': None, 'journal_template': None,
        }
        for role, source in (
            ('editor_letter', request.editor_letter),
            ('result_registry', request.result_registry),
            ('reference_registry', request.reference_registry),
            ('response_sample', request.response_sample),
            ('previous_manuscript', request.previous_manuscript),
            ('journal_template', request.journal_template),
        ):
            if source is not None:
                optional[role] = copy_input_file(source, result.workspace, role).name
        manifest = load_project_manifest(result.manifest_path)
        manifest = manifest.model_copy(update={
            'manuscript_title': request.manuscript_title.strip(),
            'revision_round': request.revision_round,
            'manuscript_language': request.manuscript_language.strip(),
            'response_language': request.response_language.strip(),
            'citation_style': request.citation_style.strip(),
            'result_status': ResultStatus(request.result_status),
            'input_files': InputFiles(**{
                **manifest.input_files.model_dump(), **optional,
            }),
            'updated_at': datetime.now(UTC),
        })
        save_project_manifest(manifest, result.manifest_path)
        states = ProjectStateService(root)
        state = states.initialize(result.workspace.slug, actor=actor)
        state = states.transition(
            ProjectState.INTAKE_PENDING, action='begin_intake', actor=actor,
        )
        target = (
            ProjectState.INTAKE_REVIEW
            if result.manual_review_count or result.warnings
            else ProjectState.GAP_ANALYSIS_PENDING
        )
        state = states.transition(
            target, action='complete_intake', actor=actor,
            details={
                'comment_count': len(result.extracted_comment_ids),
                'manual_review_count': result.manual_review_count,
                'warning_count': len(result.warnings),
            },
        )
        self.registry.register(root, state.state, project_id=state.project_id)
        return state

    def resume(self, project_id: str) -> ProjectStateRecord:
        entry = self.registry.get(project_id)
        state = ProjectStateService(entry.project_root).load()
        self.registry.update_state(project_id, state.state)
        return state

    def available_actions(self, project_root: str | Path) -> dict[str, bool]:
        root = Path(project_root).expanduser().resolve()
        record = ProjectStateService(root).load()
        state = record.state
        actions = {
            action: state in allowed for action, allowed in ACTION_STATES.items()
        }
        actions['prepare_gap_analysis'] &= not (
            root / 'working' / 'gap_analysis_template.json'
        ).exists()
        response_only = has_response_only_plan(root)
        actions['prepare_response_only_review'] &= response_only
        response_review = response_only and (root / 'working' / REVIEW_FILE).is_file()
        responses = response_review and (root / 'working' / RESPONSES_FILE).is_file()
        response_receipt = root / 'audit' / RESPONSES_RECEIPT
        receipt_exists = response_receipt.exists() or response_receipt.is_symlink()
        approval_logged = False
        if responses and receipt_exists and not response_receipt.is_symlink():
            receipt_actor = read_json(response_receipt).get('actor')
            approval_logged = isinstance(receipt_actor, str) and response_only_approval_logged(
                root, sha256_file(response_receipt), receipt_actor,
            )
        actions['prepare_response_only_exact_responses'] &= response_review and not receipt_exists
        actions['apply_response_only_outputs'] &= responses and approval_logged
        actions['approve_response_only_exact_responses'] &= responses and not approval_logged
        if response_only:
            for action in ('prepare_revision_drafts', 'import_revision_drafts',
                           'import_text_decisions', 'prepare_comment_approval',
                           'record_comment_approval', 'apply_revisions'):
                actions[action] = False
        actions['prepare_revision_drafts'] &= not (
            root / 'working' / 'revision_draft_template.json'
        ).exists()
        draft_path = root / 'working' / 'revision_drafts.json'
        draft_payload = read_json(draft_path) if draft_path.is_file() else {'drafts': []}
        all_text_decided = bool(draft_payload.get('drafts')) and all(
            item.get('draft', {}).get('author_decision') is not None
            for item in draft_payload.get('drafts', [])
        )
        actions['prepare_comment_approval'] &= (
            all_text_decided
            and not (root / 'working' / APPROVAL_TEMPLATE).exists()
        )
        actions['record_comment_approval'] &= (
            all_text_decided
            and (root / 'working' / APPROVAL_WORKING).exists()
            and not (root / 'working' / APPROVAL_PACKET).exists()
        )
        actions['prepare_response'] &= not (
            root / 'working' / 'response_drafting_package.json'
        ).exists()
        actions['generate_response'] &= not (
            root / 'outputs' / 'Response_to_Reviewers.docx'
        ).exists()
        actions['prepare_visual_qa'] &= not (
            root / 'working' / 'manual_visual_qa_decision_template.json'
        ).exists()
        if state is ProjectState.BLOCKED:
            actions['record_plan_decision'] &= (
                record.blocked_from is ProjectState.PLAN_APPROVAL
            )
            actions['import_qa_decisions'] &= (
                record.blocked_from is ProjectState.SCIENTIFIC_QA
            )
            actions['record_visual_qa'] &= (
                record.blocked_from is ProjectState.VISUAL_QA
            )
        if actions['reopen_visual_qa']:
            actions['reopen_visual_qa'] = self._reopen_visual_review_snapshot(root) is not None
        actions['recover_release_status'] = (
            state is ProjectState.RELEASED and self._release_status_needs_recovery(root)
        )
        return actions

    def _release_status_needs_recovery(self, root: Path) -> bool:
        states = ProjectStateService(root)
        state = states.load()
        if state.state is not ProjectState.RELEASED:
            return False
        try:
            timeline = states.timeline()
            registered = self.registry.get(state.project_id)
        except (OSError, ValueError, KeyError):
            return False  # Do not offer a routine retry for ambiguous records.
        return registered.state is not state.state or not timeline or timeline[-1].sequence != state.sequence

    def complete_intake_review(self, project_root: str | Path, *, actor: str) -> ProjectStateRecord:
        _, states = self._require(project_root, 'complete_intake_review')
        return self._sync(states.transition(
            ProjectState.GAP_ANALYSIS_PENDING,
            action='complete_intake_review', actor=actor,
        ))

    def prepare_gap_analysis(self, project_root: str | Path, *, actor: str) -> Any:
        root, states = self._require(project_root, 'prepare_gap_analysis')
        manifest = load_project_manifest(root / 'config' / 'project_manifest.yaml')
        if not manifest.input_files.manuscript:
            raise ValueError('project manifest has no manuscript file')
        result = prepare_gap_analysis(root, root / 'input' / manifest.input_files.manuscript)
        states.record_event(
            event_type='GAP_ANALYSIS_PREPARED', action='prepare_gap_analysis', actor=actor,
            details={'comment_count': result.comment_count,
                     'structural_element_count': result.structural_element_count},
        )
        return result

    def import_gap_analysis(
        self, project_root: str | Path, analysis_file: str | Path, *, actor: str,
    ) -> Any:
        root, states = self._require(project_root, 'import_gap_analysis')
        result = import_and_plan(root, analysis_file)
        state = states.transition(
            ProjectState.PLAN_APPROVAL, action='import_gap_analysis', actor=actor,
            details={'action_count': result.action_count},
        )
        self._sync(state)
        return result

    def record_plan_decision(
        self, project_root: str | Path, *, action_id: str,
        decision: ApprovalDecision | str, decision_maker: str,
        actor: str, author_note: str | None = None,
        modified_action_text: str | None = None,
        evidence_request: str | None = None,
    ) -> ProjectStateRecord:
        root, states = self._require(project_root, 'record_plan_decision')
        if states.load().state is ProjectState.BLOCKED:
            self._sync(states.transition(
                ProjectState.PLAN_APPROVAL,
                action='resume_plan_approval', actor=actor,
            ))
        plan_path = root / 'working' / 'revision_plan.json'
        plan = record_decision(
            read_json(plan_path), action_id=action_id, decision=decision,
            decision_maker=decision_maker, author_note=author_note,
            modified_action_text=modified_action_text,
            evidence_request=evidence_request,
        )
        response_only = has_response_only_plan(root)
        if response_only and plan.get('approval_gate_status') == 'APPROVED':
            if not actor.strip():
                raise ValueError('response-only plan requires a named researcher')
            build_response_only_review(root, candidate_plan=plan)
        write_json(plan_path, plan)
        comments = [ReviewerComment.model_validate(item) for item in read_json(
            root / 'working' / 'reviewer_comments.json'
        )]
        imported = read_json(root / 'working' / 'gap_analysis_imported.json')
        from scholarly_revision.models.gap_analysis import GapAnalysisAssessment
        assessments = [GapAnalysisAssessment.model_validate(item) for item in imported['assessments']]
        actions = [RevisionAction.model_validate(item) for item in plan['actions']]
        update_revision_workbook(
            root / 'outputs' / 'Revision_Master.xlsx', comments,
            assessments, actions, str(plan['approval_gate_status']),
        )
        if response_only and plan.get('approval_gate_status') == 'APPROVED':
            pin_response_only_plan(root, actor=actor)
        states.record_event(
            event_type='PLAN_DECISION_RECORDED', action='record_plan_decision',
            actor=actor, details={'action_id': action_id,
                                  'decision': ApprovalDecision(decision).value,
                                  'decision_maker': decision_maker},
        )
        gate = approval_gate_status(actions).value
        if gate == 'APPROVED':
            return self._sync(states.transition(
                ProjectState.REVISION_DRAFTING,
                action='complete_plan_approval', actor=actor,
                details={'action_count': len(actions)},
            ))
        if gate == 'BLOCKED':
            return self._sync(states.block(
                ['One or more revision actions require additional evidence.'],
                action='evaluate_plan_approval', actor=actor,
            ))
        return states.load()

    def prepare_response_only_review(self, project_root: str | Path, *, actor: str) -> Path:
        root, states = self._require(project_root, 'prepare_response_only_review')
        if not actor.strip():
            raise ValueError('response-only review preparation requires a named researcher')
        path = prepare_response_only_review(root)
        self._sync(states.transition(
            ProjectState.TEXT_APPROVAL, action='prepare_response_only_review', actor=actor,
            details={'mode': 'RESPONSE_ONLY', 'review_sha256': sha256_file(path),
                     'approval_granted': False},
        ))
        return path

    def prepare_response_only_exact_responses(
        self, project_root: str | Path, *, responses: dict[str, str], actor: str,
        replace_reviewed_sha256: str | None = None,
    ) -> Path:
        root, _ = self._require(project_root, 'prepare_response_only_exact_responses')
        return prepare_response_only_exact_responses(
            root, responses=responses, actor=actor, replace_reviewed_sha256=replace_reviewed_sha256,
        )

    def approve_response_only_exact_responses(
        self, project_root: str | Path, *, reviewed_sha256: str, actor: str,
        decision_maker: str, rationale: str,
    ) -> Path:
        root, states = self._require(project_root, 'approve_response_only_exact_responses')
        # Independent audit binding; this does not advance into document application or grant release.
        path = approve_response_only_exact_responses(
            root, reviewed_sha256=reviewed_sha256, actor=actor,
            decision_maker=decision_maker, rationale=rationale,
        )
        digest = sha256_file(path)
        if not response_only_approval_logged(root, digest, actor):
            if any(e.event_type == APPROVAL_EVENT for e in states.timeline()):
                raise ValueError('a different response-only response approval event already exists')
            states.record_event(event_type=APPROVAL_EVENT, action='approve_response_only_exact_responses',
                                actor=actor, details={'mode': 'RESPONSE_ONLY', 'approval_sha256': digest})
        return path

    def apply_response_only_outputs(self, project_root: str | Path, *, actor: str) -> Path:
        root, states = self._require(project_root, 'apply_response_only_outputs')
        path = apply_response_only_outputs(root, actor=actor)
        report = verify_response_only_outputs(root)
        details = {'mode': 'RESPONSE_ONLY', 'applied_change_count': 0,
                   'output_verification_sha256': sha256_file(path),
                   'source_document_sha256': report['source_document_sha256']}
        if states.load().state is ProjectState.TEXT_APPROVAL:
            self._sync(states.transition(
                ProjectState.REVISION_APPLICATION, action='complete_response_only_application',
                actor=actor, details=details,
            ))
        self._sync(states.transition(
            ProjectState.SCIENTIFIC_QA, action='verify_response_only_outputs',
            actor=actor, details=details,
        ))
        return path

    def prepare_revision_drafts(self, project_root: str | Path, *, actor: str) -> Any:
        root, states = self._require(project_root, 'prepare_revision_drafts')
        result = prepare_revision_drafts(root)
        states.record_event(
            event_type='REVISION_DRAFTS_PREPARED', action='prepare_revision_drafts',
            actor=actor, details={'draft_count': result.draft_count,
                                  'blocked_action_count': result.blocked_action_count},
        )
        return result

    def import_revision_drafts(
        self, project_root: str | Path, draft_file: str | Path, *, actor: str,
    ) -> Any:
        root, states = self._require(project_root, 'import_revision_drafts')
        result = import_completed_revision_drafts(root, draft_file)
        state = states.transition(
            ProjectState.TEXT_APPROVAL, action='import_revision_drafts', actor=actor,
            details={'draft_count': result.draft_count},
        )
        self._sync(state)
        return result

    def import_text_decisions(
        self, project_root: str | Path, decisions_file: str | Path, *, actor: str,
    ) -> Any:
        root, states = self._require(project_root, 'import_text_decisions')
        result = import_completed_text_decisions(root, decisions_file)
        invalidate_comment_approval(root)
        payload = read_json(result.revision_drafts_path)
        drafts = [RevisionDraft.model_validate(item['draft']) for item in payload['drafts']]
        states.record_event(
            event_type='TEXT_DECISIONS_RECORDED', action='import_text_decisions',
            actor=actor, details={'decision_count': result.decision_count},
        )
        return result

    def record_text_decision(
        self, project_root: str | Path, *, draft_id: str,
        decision: RevisionTextDecision | str, decision_maker: str,
        actor: str, author_modified_text: str | None = None,
        author_note: str | None = None, evidence_request: str | None = None,
        rewrite_instruction: str | None = None,
    ) -> ProjectStateRecord:
        root, states = self._require(project_root, 'import_text_decisions')
        path = root / 'working' / 'revision_drafts.json'
        payload = read_json(path)
        drafts = [
            RevisionDraft.model_validate(item['draft'])
            for item in payload.get('drafts', [])
        ]
        target = next((item for item in drafts if item.draft_id == draft_id), None)
        if target is None:
            raise ValueError(f'unknown draft ID: {draft_id}')
        selected = RevisionTextDecision(decision)
        approved_text = None
        if selected is RevisionTextDecision.APPROVE_TEXT:
            approved_text = target.proposed_text
        elif selected is RevisionTextDecision.APPROVE_TEXT_WITH_MODIFICATION:
            approved_text = author_modified_text
        record = RevisionTextDecisionRecord(
            draft_id=draft_id, decision=selected,
            decision_maker=decision_maker,
            decision_timestamp=datetime.now(UTC),
            approved_text=approved_text,
            author_modified_text=author_modified_text,
            author_note=author_note,
            evidence_request=evidence_request,
            rewrite_instruction=rewrite_instruction,
        )
        updated = record_revision_text_decision(payload, record)
        write_json(path, updated)
        invalidate_comment_approval(root)
        audit_path = root / 'audit' / 'revision_text_decisions.json'
        audit = read_json(audit_path) if audit_path.is_file() else {
            'schema_version': 1, 'decisions': [],
            'approval_inferred': False,
        }
        audit['decisions'].append(record.model_dump(mode='json'))
        write_json(audit_path, audit)
        comments, actions, _, _ = load_project_revision_sources(root)
        current_drafts = [
            RevisionDraft.model_validate(item['draft'])
            for item in updated['drafts']
        ]
        update_revision_execution_workbook(
            root / 'outputs' / 'Revision_Master.xlsx',
            comments, actions, current_drafts, [],
            output_version=None, document_verification_status='NOT_RUN',
        )
        states.record_event(
            event_type='TEXT_DECISION_RECORDED', action='record_text_decision',
            actor=actor, details={
                'draft_id': draft_id, 'decision': selected.value,
                'decision_maker': decision_maker,
            },
        )
        return states.load()

    def prepare_comment_approval(
        self, project_root: str | Path, *, actor: str,
    ) -> Path:
        root, states = self._require(project_root, 'prepare_comment_approval')
        payload = read_json(root / 'working' / 'revision_drafts.json')
        drafts = [
            RevisionDraft.model_validate(item['draft'])
            for item in payload.get('drafts', [])
        ]
        if not drafts or any(item.author_decision is None for item in drafts):
            raise ValueError(
                'every revision draft requires an explicit text decision first'
            )
        path = prepare_comment_approval(root)
        states.record_event(
            event_type='COMMENT_APPROVAL_PREPARED',
            action='prepare_comment_approval', actor=actor,
            details={'comment_count': len(read_json(path).get('records', []))},
        )
        return path

    def record_comment_approval(
        self, project_root: str | Path, *, comment_id: str,
        proposed_response: str, decision: CommentApprovalDecision | str,
        decision_maker: str, actor: str,
        approved_draft_ids: list[str] | None = None,
        author_modified_response: str | None = None,
        author_note: str | None = None,
        evidence_request: str | None = None,
        rewrite_instruction: str | None = None,
        expected_review_hash: str | None = None,
    ) -> ProjectStateRecord:
        root, states = self._require(project_root, 'record_comment_approval')
        approval_payload, bundle = record_comment_approval_decision(
            root, comment_id=comment_id,
            proposed_response=proposed_response, decision=decision,
            decision_maker=decision_maker,
            approved_draft_ids=approved_draft_ids,
            author_modified_response=author_modified_response,
            author_note=author_note, evidence_request=evidence_request,
            rewrite_instruction=rewrite_instruction,
            expected_review_hash=expected_review_hash,
        )
        comments = [
            ReviewerComment.model_validate(item)
            for item in read_json(root / 'working' / 'reviewer_comments.json')
        ]
        update_comment_approval_workbook(
            root / 'outputs' / 'Revision_Master.xlsx',
            approval_payload,
            comments,
        )
        states.record_event(
            event_type='COMMENT_APPROVAL_RECORDED',
            action='record_comment_approval', actor=actor,
            details={
                'comment_id': comment_id,
                'decision': CommentApprovalDecision(decision).value,
                'decision_maker': decision_maker,
                'approved_draft_count': len(approved_draft_ids or []),
            },
        )
        if bundle is None:
            return states.load()
        draft_payload = read_json(root / 'working' / 'revision_drafts.json')
        drafts = [
            RevisionDraft.model_validate(item['draft'])
            for item in draft_payload.get('drafts', [])
        ]
        eligible = eligible_draft_ids(bundle, drafts)
        if not eligible:
            (root / 'working' / APPROVAL_PACKET).unlink(missing_ok=True)
            (root / 'audit' / 'comment_approval_completion.json').unlink(
                missing_ok=True
            )
            raise ValueError(
                'comment review is complete but no exact draft was approved by every '
                'linked comment; revise the decisions before manuscript application'
            )
        return self._sync(states.transition(
            ProjectState.REVISION_APPLICATION,
            action='complete_comment_approval', actor=actor,
            details={
                'approved_comment_count': len(bundle.approved_comment_ids),
                'eligible_draft_count': len(eligible),
            },
        ))

    def apply_revisions(self, project_root: str | Path, *, actor: str) -> Any:
        root, states = self._require(project_root, 'apply_revisions')
        manifest = load_project_manifest(root / 'config' / 'project_manifest.yaml')
        if not manifest.input_files.manuscript:
            raise ValueError('project manifest has no manuscript file')
        source = root / 'input' / manifest.input_files.manuscript
        result = apply_approved_revisions(root, source)
        verify_revision_outputs(root, source)
        self._sync(states.transition(
            ProjectState.SCIENTIFIC_QA, action='apply_and_verify_revisions',
            actor=actor, details={'applied_change_count': result.applied_change_count,
                                  'output_version': result.output_version},
        ))
        return result

    def run_scientific_qa(self, project_root: str | Path, *, actor: str) -> Any:
        root, states = self._require(project_root, 'run_scientific_qa')
        response_only = has_response_only_plan(root)
        if response_only:
            verify_response_only_outputs(root)
        manifest = load_project_manifest(root / 'config' / 'project_manifest.yaml')
        resource = files('scholarly_revision').joinpath('scientific_qa_config.yaml')
        with as_file(resource) as config_path:
            result = run_scientific_qa_workflow(
                project_root=root,
                highlighted_manuscript=root / 'outputs' / 'Revised_Manuscript_Highlighted.docx',
                clean_manuscript=root / 'outputs' / 'Revised_Manuscript_Clean.docx',
                results_registry=(root / 'input' / manifest.input_files.result_registry)
                if manifest.input_files.result_registry else None,
                reference_registry=(root / 'input' / manifest.input_files.reference_registry)
                if manifest.input_files.reference_registry else None,
                config_path=config_path,
            )
        if response_only:
            verify_response_only_outputs(root)
        if result.report.blocker_count:
            state = states.block(
                [f'{result.report.blocker_count} unresolved scientific QA blocker(s)'],
                action='run_scientific_qa', actor=actor,
                details={'blocker_count': result.report.blocker_count},
            )
        else:
            state = states.transition(
                ProjectState.RESPONSE_PREPARATION, action='run_scientific_qa',
                actor=actor, details={'issue_count': result.report.total_issues},
            )
        self._sync(state)
        return result

    def import_qa_decisions(
        self, project_root: str | Path, decision_file: str | Path, *, actor: str,
    ) -> Any:
        root, states = self._require(project_root, 'import_qa_decisions')
        report = apply_qa_decisions(root, decision_file)
        verified = verify_qa_resolutions(root)
        states.record_event(
            event_type='QA_DECISIONS_RECORDED', action='import_qa_decisions', actor=actor,
            details={'blocker_count': report.blocker_count,
                     'readiness': verified['final_release_readiness']},
        )
        if states.load().state is ProjectState.BLOCKED and not report.blocker_count:
            self._sync(states.transition(
                ProjectState.SCIENTIFIC_QA, action='resume_after_qa_resolution', actor=actor,
            ))
        if states.load().state is ProjectState.SCIENTIFIC_QA and not report.blocker_count:
            self._sync(states.transition(
                ProjectState.RESPONSE_PREPARATION, action='complete_scientific_qa', actor=actor,
            ))
        return report

    def prepare_response(self, project_root: str | Path, *, actor: str) -> Path:
        root, states = self._require(project_root, 'prepare_response')
        path = prepare_response_drafts(root)
        states.record_event(
            event_type='RESPONSE_DRAFT_PREPARED', action='prepare_response', actor=actor,
        )
        return path

    def generate_response(
        self, project_root: str | Path, response_draft: str | Path, *, actor: str,
    ) -> Any:
        root, states = self._require(project_root, 'generate_response')
        result = generate_response_letter(root, response_draft)
        states.record_event(
            event_type='RESPONSE_LETTER_GENERATED', action='generate_response', actor=actor,
            details={'entry_count': len(result.package.entries)},
        )
        return result

    def verify_response(self, project_root: str | Path, *, actor: str) -> Any:
        root, states = self._require(project_root, 'verify_response')
        result = verify_response_letter(root, root / 'outputs' / 'Response_to_Reviewers.docx')
        if result.passed:
            self._sync(states.transition(
                ProjectState.VISUAL_QA, action='verify_response', actor=actor,
                details={'verified_count': result.verified_count},
            ))
        else:
            states.record_event(
                event_type='RESPONSE_VERIFICATION_FAILED', action='verify_response', actor=actor,
                details={'blocked_count': result.blocked_count},
            )
        return result

    def prepare_visual_qa(self, project_root: str | Path, *, actor: str) -> Path:
        root, states = self._require(project_root, 'prepare_visual_qa')
        path = prepare_manual_visual_qa_template(root)
        states.record_event(
            event_type='VISUAL_QA_TEMPLATE_PREPARED', action='prepare_visual_qa', actor=actor,
        )
        return path

    def _reopen_visual_review_snapshot(self, root: Path) -> tuple[bytes, tuple[str, ...]] | None:
        final = root / 'audit' / 'final_release_approval.json'
        packages = root / 'Submission_Package'
        if final.exists() or final.is_symlink() or packages.is_symlink():
            return None
        try:
            if packages.exists() and (not packages.is_dir() or any(packages.iterdir())):
                return None
            states = ProjectStateService(root)
            state = states.load()
            entry = self.registry.get(state.project_id)
            if (state.state is not ProjectState.READY_FOR_RELEASE or entry.archived
                    or Path(entry.project_root) != root or entry.state is not state.state):
                return None
            timeline = states.timeline()
            if (len(timeline) != state.sequence + 1 or timeline[-1].to_state is not state.state
                    or any(event.sequence != i or event.project_id != state.project_id
                           or event.event_type == 'FINAL_APPROVAL_RECORDED'
                           or event.to_state is ProjectState.RELEASED
                           for i, event in enumerate(timeline))):
                return None
            return stale_approved_visual_review(root)
        except (OSError, ValueError, KeyError):
            return None

    def reopen_visual_qa(self, project_root: str | Path, *, actor: str) -> ProjectStateRecord:
        """Return to unsigned inspection without granting or replacing approval."""
        root, states = self._require(project_root, 'reopen_visual_qa')
        actor = actor.strip()
        if not actor:
            raise ValueError('reopening visual QA requires a named audit actor')
        snapshot = self._reopen_visual_review_snapshot(root)
        if snapshot is None:
            raise ValueError('reopening requires an exact stale visual review and no prior final release')
        receipt, changed = snapshot
        digest = preserve_visual_review_receipt(root, receipt)
        if self._reopen_visual_review_snapshot(root) != snapshot:
            raise ValueError('visual review changed during reopen; inspect the current project again')
        return self._sync(states.transition(
            ProjectState.VISUAL_QA, action='reopen_visual_qa', actor=actor,
            details={'previous_visual_review_sha256': digest, 'changed_artifact_count': len(changed)},
        ))

    def record_visual_qa(
        self, project_root: str | Path, decisions: str | Path | dict[str, Any],
        *, actor: str,
    ) -> Any:
        root, states = self._require(project_root, 'record_visual_qa')
        actor = actor.strip()
        if not actor:
            raise ValueError('visual QA requires a named actor for the project audit')
        if states.load().state is ProjectState.BLOCKED:
            self._sync(states.transition(
                ProjectState.VISUAL_QA,
                action='resume_visual_qa', actor=actor,
            ))
        record = import_manual_visual_qa_decisions(root, decisions)
        states.record_event(
            event_type='VISUAL_QA_DECISIONS_RECORDED', action='record_visual_qa', actor=actor,
            details={'artifact_count': len(record.decisions),
                     'all_approved': record.all_approved},
        )
        result = run_final_consistency_check(root)
        release = read_json(root / 'audit' / 'final_release_report.json')
        failed = [
            item['category'] for item in release.get('checklist', {}).get('checks', [])
            if item.get('required') and not item.get('passed')
            and item.get('category') != 'final human release approval recorded'
        ]
        if record.all_approved and not failed:
            self._sync(states.transition(
                ProjectState.READY_FOR_RELEASE, action='complete_visual_qa', actor=actor,
                details={'pre_release_check_count': len(
                    release.get('checklist', {}).get('checks', [])
                )},
            ))
        elif failed:
            self._sync(states.block(
                failed, action='evaluate_release_readiness', actor=actor,
                details={'failed_check_count': len(failed)},
            ))
        return result

    def _finish_local_release(
        self, states: ProjectStateService, package: ReleasePackageResult,
        *, actor: str, decision_maker: str, approval_timestamp: str,
    ) -> ReleasePackageResult:
        release_name = package.manifest.release_name
        details = {
            'decision_maker': decision_maker,
            'release_name': release_name,
            'artifact_count': len(package.manifest.artifacts),
            'approval_timestamp': approval_timestamp,
        }
        if not any(
            event.event_type == 'FINAL_APPROVAL_RECORDED'
            and event.actor == actor and event.details == details
            for event in states.timeline()
        ):
            states.record_event(
                event_type='FINAL_APPROVAL_RECORDED', action='final_release',
                actor=actor, details=details,
            )
        self._sync(states.transition(
            ProjectState.RELEASED, action='build_release_package', actor=actor,
            details={'release_name': release_name},
        ))
        return package

    def _recover_published_release(
        self, root: Path, package_path: Path, *, actor: str,
        decision_maker: str, confirmation: str,
    ) -> tuple[ReleasePackageResult, str]:
        approval, approved = current_final_release_approval(root)
        if not approved or any((
            approval.get('release_name') != package_path.name,
            approval.get('actor') != actor,
            approval.get('decision_maker') != decision_maker,
            approval.get('confirmation') != confirmation,
        )):
            raise ValueError('existing release cannot be recovered from the exact saved approval')
        files = read_verified_release_files(package_path)
        report = FinalReleaseReport.model_validate_json(files['Final_Release_Report.json'])
        manifest_path = package_path / 'Release_Manifest.json'
        manifest = ReleaseManifest.model_validate_json(files[manifest_path.name])
        package_hashes = {
            Path(item.source_path).name: item.sha256
            for item in manifest.artifacts if item.role != 'final_release_report'
        }
        if (
            not report.release_permitted
            or not report.final_author_approved
            or report.final_approval_by != decision_maker
            or report.final_approval_at != datetime.fromisoformat(approval['decision_timestamp'])
            or report.approved_artifact_sha256 != approval['artifact_sha256']
            or package_hashes != approval['artifact_sha256']
            or report.readiness != manifest.readiness
            or files['Final_Release_Report.json'] != (
                root / 'audit' / 'final_release_report.json'
            ).read_bytes()
        ):
            raise ValueError('existing release files do not match the exact saved approval and audit')
        return (
            ReleasePackageResult(package_path, manifest_path, manifest),
            approval['decision_timestamp'],
        )

    def final_release(
        self, project_root: str | Path, *, release_name: str,
        decision_maker: str, confirmation: str, actor: str,
    ) -> Any:
        root, states = self._services(project_root)
        state = states.load()
        recovering_status = self._release_status_needs_recovery(root)
        if state.state is not ProjectState.READY_FOR_RELEASE and not recovering_status:
            self._require(project_root, 'final_release')  # preserves the ordinary state gate
        actor = actor.strip()
        decision_maker = decision_maker.strip()
        if not actor or not decision_maker or len(decision_maker) > 500:
            raise ValueError('final release requires a named actor and final approver')
        state = states.load()
        expected = f'RELEASE {state.project_id}'
        if confirmation != expected:
            raise ValueError(f'final release requires exact confirmation: {expected}')
        ReleaseManifest.valid_release_name(release_name)
        release_directory = root / 'Submission_Package'
        if release_directory.is_symlink():
            raise ValueError('release directory must not be a symbolic link')
        package_path = release_directory / release_name
        if package_path.exists() or package_path.is_symlink():
            package, timestamp = self._recover_published_release(
                root, package_path, actor=actor, decision_maker=decision_maker,
                confirmation=expected,
            )
            if recovering_status:
                self._sync(states.recover_release_transition(
                    actor=actor,
                    approval_details={
                        'decision_maker': decision_maker, 'release_name': release_name,
                        'artifact_count': len(package.manifest.artifacts),
                        'approval_timestamp': timestamp,
                    },
                ))
                return package
            return self._finish_local_release(
                states, package, actor=actor, decision_maker=decision_maker,
                approval_timestamp=timestamp,
            )
        if recovering_status:
            raise ValueError('status recovery requires the original published release package')
        approval_path = root / 'audit' / 'final_release_approval.json'
        if approval_path.is_file():
            previous = read_json(approval_path)
            prior_name = previous.get('release_name') if isinstance(previous, dict) else None
            if isinstance(prior_name, str) and prior_name != release_name:
                ReleaseManifest.valid_release_name(prior_name)
                prior_path = release_directory / prior_name
                if prior_path.exists() or prior_path.is_symlink():
                    raise ValueError('a prior published release is pending recovery; retry its exact version')
        artifacts = {}
        for name in (
            'Response_to_Reviewers.docx', 'Revised_Manuscript_Highlighted.docx',
            'Revised_Manuscript_Clean.docx', 'Revision_Master.xlsx',
            'Scientific_QA_Report.xlsx',
        ):
            path = root / 'outputs' / name
            if not path.is_file():
                raise FileNotFoundError(f'required release artifact is missing: {name}')
            artifacts[name] = sha256_file(path)
        visual = evaluate_manual_visual_qa(root)
        if not visual.passed:
            raise ValueError(f'final release requires current visual QA: {visual.reason}')
        approval = {
            'schema_version': 1, 'approved': True, 'decision': 'APPROVE',
            'decision_maker': decision_maker,
            'decision_timestamp': datetime.now(UTC).isoformat(),
            'artifact_sha256': artifacts,
            'confirmation': expected,
            'release_name': release_name,
            'actor': actor,
        }
        run_final_consistency_check(root, final_approval=approval, require_permitted=True)
        report = read_json(root / 'audit' / 'final_release_report.json')
        if not report.get('release_permitted'):
            raise ValueError('final release gate refused the current artifacts')
        # A refused preflight cannot issue or replace an explicit approval.
        write_json(approval_path, approval)
        package = build_submission_package(root, release_name)
        return self._finish_local_release(
            states, package, actor=actor, decision_maker=decision_maker,
            approval_timestamp=approval['decision_timestamp'],
        )


    def dashboard(self, project_root: str | Path) -> dict[str, Any]:
        root, states = self._services(project_root)
        state = states.load()
        comments_raw = read_json(root / 'working' / 'reviewer_comments.json')
        comments = [ReviewerComment.model_validate(item) for item in comments_raw]
        source_counts = Counter(
            f'Reviewer {item.reviewer_number}' if item.reviewer_number else item.reviewer_source.value
            for item in comments
        )
        plan_path = root / 'working' / 'revision_plan.json'
        plan = read_json(plan_path) if plan_path.is_file() else {'actions': []}
        actions = [RevisionAction.model_validate(item) for item in plan.get('actions', [])]
        draft_path = root / 'working' / 'revision_drafts.json'
        drafts_payload = read_json(draft_path) if draft_path.is_file() else {'drafts': []}
        drafts = [RevisionDraft.model_validate(item['draft']) for item in drafts_payload.get('drafts', [])]
        qa_path = root / 'audit' / 'scientific_qa_report.json'
        qa = read_json(qa_path) if qa_path.is_file() else {}
        response_path = root / 'working' / 'response_package.json'
        response = read_json(response_path) if response_path.is_file() else {}
        response_entries = [
            item for section in response.get('sections', [])
            for item in section.get('entries', [])
        ]
        comment_approval_path = root / 'working' / APPROVAL_WORKING
        comment_approval = (
            read_json(comment_approval_path)
            if comment_approval_path.is_file() else {'records': []}
        )
        comment_approval_records = comment_approval.get('records', [])
        release_path = root / 'audit' / 'final_release_report.json'
        release = read_json(release_path) if release_path.is_file() else {}
        return {
            'project_status': state.state.value,
            'total_comments': len(comments),
            'comments_by_reviewer': dict(sorted(source_counts.items())),
            'manual_review_count': sum(item.manual_review_required for item in comments),
            'revision_actions': len(actions),
            'approved_actions': sum(item.approval_state.value == 'APPROVED' for item in actions),
            'draft_texts_awaiting_approval': sum(
                item.approval_state.value == 'PENDING' for item in drafts
            ),
            'comment_packages_completed': sum(
                bool(item.get('decision')) for item in comment_approval_records
            ),
            'comment_packages_total': len(comment_approval_records),
            'qa_blockers': int(qa.get('blocker_count', 0)),
            'verified_responses': sum(
                item.get('response_status') == 'VERIFIED' for item in response_entries
            ),
            'release_readiness': release.get('readiness', 'NOT_EVALUATED'),
            'next_recommended_action': state.next_required_action,
            'blockers': state.blockers,
        }

    def file_inventory(self, project_root: str | Path) -> list[dict[str, Any]]:
        root = Path(project_root).expanduser().resolve()
        rows: list[dict[str, Any]] = []
        for folder in ('input', 'outputs'):
            for path in sorted((root / folder).rglob('*')):
                if path.is_file():
                    rows.append({
                        'role': folder,
                        'file_name': path.relative_to(root / folder).as_posix(),
                        'size_bytes': path.stat().st_size,
                        'sha256': sha256_file(path),
                    })
        versions = root / 'audit' / 'document_version_manifest.json'
        version_map = {}
        if versions.is_file():
            version_payload = read_json(versions)
            for item in version_payload.get('versions', []):
                version_map[item.get('file_name')] = item.get('version')
            latest = version_payload.get('latest_output_version')
            version_map['Revised_Manuscript_Highlighted.docx'] = latest
            version_map['Revised_Manuscript_Clean.docx'] = latest
        for row in rows:
            row['version'] = version_map.get(Path(row['file_name']).name)
        return rows

    def audit_timeline(self, project_root: str | Path) -> list[dict[str, Any]]:
        return [
            item.model_dump(mode='json')
            for item in ProjectStateService(project_root).timeline()
        ]

    def project_checklist(self, project_root: str | Path) -> dict[str, Any]:
        return RealProjectChecklistService(project_root).evaluate()
