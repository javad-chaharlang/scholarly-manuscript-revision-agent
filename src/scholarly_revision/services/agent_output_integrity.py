"""Bind local human output decisions to the validated artifact bytes."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any

from scholarly_revision.domain_registration import validate_domain_snapshot
from scholarly_revision.models.agent_context import AgentContextManifest
from scholarly_revision.services.agent_context_service import validate_memory_context
from scholarly_revision.services.agent_dependencies import validate_prerequisite_snapshot
from scholarly_revision.models.agent_run import AgentAuthorDecision, AgentRun, AgentRunStatus
from scholarly_revision.models.agent_task import AgentTask, AgentTaskStatus, AgentTaskType
from scholarly_revision.services.agent_run_registry import AgentRunRegistry


@dataclass(frozen=True, slots=True)
class ValidatedOutputSnapshot:
    data: dict[str, Any]
    output_sha256: str
    report_sha256: str

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(
            (self.output_sha256 + ':' + self.report_sha256).encode('ascii')
        ).hexdigest()


def _read_bytes(root: Path, path: Path) -> bytes:
    if (not path.is_relative_to(root) or '..' in path.relative_to(root).parts
            or not path.resolve().is_relative_to(root)):
        raise ValueError('agent output artifact outside project')
    current = root
    for part in path.relative_to(root).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('agent output artifact is a symbolic link')
    if not path.is_file():
        raise ValueError('agent output artifact missing')
    return path.read_bytes()


def scoped_artifact_sha256(root: Path, path: Path) -> str:
    return hashlib.sha256(_read_bytes(root, path)).hexdigest()


def _read_object(root: Path, path: Path) -> tuple[dict, str]:
    raw = _read_bytes(root, path)
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError('agent output artifact must be a JSON object')
    return obj, hashlib.sha256(raw).hexdigest()


def validate_current_run_context(registry: AgentRunRegistry, task: AgentTask, run: AgentRun) -> None:
    """Fail closed if approved source context is no longer current."""
    expected = task.context_manifest_sha256
    if not expected or run.context_manifest_sha256 != expected:
        raise ValueError('approved agent context hash changed; prepare a new run')
    context_path = registry.tasks_dir / f'{task.task_id}.context.json'
    queued_path = registry.run_dir(run.run_id) / 'context_manifest.json'
    current_bytes = _read_bytes(registry.root, context_path)
    queued_bytes = _read_bytes(registry.root, queued_path)
    if any(hashlib.sha256(raw).hexdigest() != expected for raw in (current_bytes, queued_bytes)):
        raise ValueError('approved agent context hash changed; prepare a new run')
    context = AgentContextManifest.model_validate_json(queued_bytes)
    if (context.task_id != task.task_id or context.project_id != task.project_id
            or context.context_policy.value != task.context_policy):
        raise ValueError('approved agent context identity or policy changed')
    validate_domain_snapshot(context.transmitted_payload)
    validate_memory_context(registry.root, context.transmitted_payload)
    validate_prerequisite_snapshot(registry, task, context.prerequisite_runs)
    for relative, digest in context.input_file_hashes.items():
        path = Path(relative)
        if (not relative or path.is_absolute() or PureWindowsPath(relative).drive
                or '\\' in relative or '..' in path.parts):
            raise ValueError('invalid agent context source path')
        raw = _read_bytes(registry.root, registry.root / path)
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError('agent context source changed; prepare and approve a new run')


def validated_output_snapshot(registry: AgentRunRegistry, task: AgentTask, run: AgentRun,
                              *, require_approval: bool = False,
                              require_current_context: bool = True,
                              recovering_partial_gap: bool = False) -> ValidatedOutputSnapshot:
    if (task.active_run_id != run.run_id or run.task_id != task.task_id
            or run.project_id != task.project_id or run.validation_passed is not True):
        raise ValueError('agent run identity or validation is inconsistent')
    if not run.validated_output_sha256 or not run.validation_report_sha256:
        raise ValueError('validated output fingerprint missing; repeat validation through a new run')
    directory = registry.run_dir(run.run_id)
    data, output_hash = _read_object(registry.root, directory / 'validated_output.json')
    report, report_hash = _read_object(registry.root, directory / 'validation_report.json')
    if (output_hash != run.validated_output_sha256 or report_hash != run.validation_report_sha256
            or report.get('valid') is not True or report.get('normalized_output') != data):
        raise ValueError('validated output or validation report changed; new review required')
    snapshot = ValidatedOutputSnapshot(data, output_hash, report_hash)
    if recovering_partial_gap and not (
        require_approval and require_current_context
        and task.task_type is AgentTaskType.GAP_ANALYSIS
        and task.status in {AgentTaskStatus.APPROVED, AgentTaskStatus.IMPORTED}
        and run.status is AgentRunStatus.IMPORTED
    ):
        raise PermissionError('partial gap recovery requires exact imported run status')
    if require_approval:
        expected_status = AgentRunStatus.IMPORTED if recovering_partial_gap else AgentRunStatus.APPROVED
        if (run.status is not expected_status
                or run.author_decision is not AgentAuthorDecision.APPROVE_IMPORT
                or not run.author_decision_by or not run.author_decision_at
                or run.approved_output_fingerprint != snapshot.fingerprint):
            raise PermissionError('exact validated output requires explicit APPROVE_IMPORT')
        decision, _ = _read_object(registry.root, directory / 'author_decision.json')
        if (decision.get('decision') != AgentAuthorDecision.APPROVE_IMPORT.value
                or decision.get('decision_maker') != run.author_decision_by
                or decision.get('decision_timestamp') != run.author_decision_at.isoformat()
                or decision.get('approval_inferred') is not False
                or decision.get('output_fingerprint') != snapshot.fingerprint):
            raise PermissionError('agent output decision receipt is inconsistent')
    if require_current_context:
        validate_current_run_context(registry, task, run)
    return snapshot
