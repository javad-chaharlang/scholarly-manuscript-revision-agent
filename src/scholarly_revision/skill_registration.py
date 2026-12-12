"""Explicit composition adapter for the existing manuscript-revision skill."""
from importlib.resources import files

from ejris.core import SkillManifest, SkillRegistry
from scholarly_revision.models.agent_task import AgentTaskType

SKILL_ID = 'manuscript_revision'


def manuscript_skill_registry() -> SkillRegistry:
    registry = SkillRegistry()
    manifest = SkillManifest.model_validate_json(
        files('scholarly_revision').joinpath('skill_manifest.json').read_bytes())
    if manifest.id != SKILL_ID or manifest.entry_workflow != SKILL_ID:
        raise ValueError('unexpected manuscript skill identity')
    supported = {kind.value for kind in AgentTaskType}
    if set(manifest.semantic_tasks) != supported:
        raise ValueError('manuscript skill tasks do not match the existing implementation')
    registry.register(manifest)
    return registry
