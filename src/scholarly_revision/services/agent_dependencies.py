"""Local prerequisite resolution; completion is recorded import, not science certification."""
from __future__ import annotations

import re
from pathlib import Path

from ejris.core import TaskDependencyGraph
from scholarly_revision.models.agent_run import AgentAuthorDecision, AgentRunStatus
from scholarly_revision.models.agent_task import AgentTask, AgentTaskStatus
from scholarly_revision.services.agent_run_registry import AgentRunRegistry


def _safe_file(root: Path, path: Path) -> None:
    if not path.is_relative_to(root) or not path.resolve().is_relative_to(root):
        raise ValueError('prerequisite artifact outside project')
    current = root
    for part in path.relative_to(root).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('prerequisite artifact is a symbolic link')
    if not path.is_file():
        raise ValueError('prerequisite artifact missing')


def dependency_graph(registry: AgentRunRegistry, task: AgentTask) -> tuple[TaskDependencyGraph, dict[str, AgentTask]]:
    """Read only reachable local tasks. Reject foreign identity and unknown nodes."""
    records = {task.task_id: task}
    pending = list(task.prerequisite_task_ids)
    while pending:
        identity = pending.pop()
        if identity in records:
            continue
        if not re.fullmatch(r'TASK-[A-Z0-9-]{8,}', identity):
            raise ValueError('invalid prerequisite task identity')
        _safe_file(registry.root, registry.task_path(identity))
        record = registry.load_task(identity)
        if record.task_id != identity or record.project_id != task.project_id:
            raise ValueError('prerequisite task belongs to another identity or project')
        records[identity] = record
        pending.extend(record.prerequisite_task_ids)
    graph = TaskDependencyGraph(tuple((key, tuple(record.prerequisite_task_ids))
                                      for key, record in sorted(records.items())))
    return graph, records


def prerequisite_runs(registry: AgentRunRegistry, task: AgentTask) -> dict[str, str]:
    if not task.prerequisite_task_ids:
        return {}
    graph, records = dependency_graph(registry, task)
    runs = {}
    for identity in graph.prerequisites(task.task_id):
        record = records[identity]
        if record.status is not AgentTaskStatus.IMPORTED or not record.active_run_id:
            raise ValueError(f'prerequisite not imported: {identity}')
        run_id = record.active_run_id
        if not re.fullmatch(r'RUN-[A-Z0-9-]{8,}', run_id):
            raise ValueError('invalid prerequisite run identity')
        _safe_file(registry.root, registry.run_dir(run_id) / 'run_manifest.json')
        run = registry.load_run(run_id)
        if (run.run_id != run_id or run.task_id != identity or run.project_id != task.project_id
                or run.status is not AgentRunStatus.IMPORTED or run.validation_passed is not True
                or run.author_decision is not AgentAuthorDecision.APPROVE_IMPORT
                or not run.author_decision_by or run.author_decision_at is None):
            raise ValueError(f'prerequisite import is not validated and approved: {identity}')
        runs[identity] = run_id
    return runs


def validate_prerequisite_snapshot(registry: AgentRunRegistry, task: AgentTask,
                                   reviewed_runs: dict[str, str]) -> None:
    if prerequisite_runs(registry, task) != reviewed_runs:
        raise ValueError('prerequisite run identity changed; prepare and approve a new context')
