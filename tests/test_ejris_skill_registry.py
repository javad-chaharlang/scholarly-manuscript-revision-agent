from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from ejris.core import CORE_API_VERSION, SkillManifest, SkillRegistry
from scholarly_revision.models.agent_task import AgentTaskType
from scholarly_revision.skill_registration import SKILL_ID, manuscript_skill_registry


def independent_manifest():
    return {
        'id': 'research_checklist', 'version': '1.0.0', 'core_api': CORE_API_VERSION,
        'title': 'Anonymous research checklist', 'entry_workflow': 'checklist',
        'capabilities': ['checklist_review'], 'semantic_tasks': ['CHECKLIST_REVIEW'],
        'permissions': {'workspace_read': True, 'approved_artifact_write': False,
                        'external_network': 'denied'},
        'governance': {'human_approval': 'required', 'evidence_grounding': 'required',
                       'traceability': 'required'},
    }


def validate(raw):
    return SkillManifest.model_validate_json(json.dumps(raw))


def test_builtin_registry_matches_existing_task_types():
    registry = manuscript_skill_registry()
    manifest = registry.get(SKILL_ID)
    assert set(manifest.semantic_tasks) == {kind.value for kind in AgentTaskType}
    assert manifest.permissions.external_network == 'approval_required'
    assert all(registry.require_semantic_task(SKILL_ID, kind.value) == manifest
               for kind in AgentTaskType)


def test_independent_skill_registration_without_core_change():
    registry = manuscript_skill_registry()
    registered = registry.register(validate(independent_manifest()))
    assert registered.id == 'research_checklist'
    assert len(registry.manifests()) == 2
    assert registry.require_semantic_task(registered.id, 'CHECKLIST_REVIEW') == registered
    with pytest.raises(ValueError, match='not declared'):
        registry.require_semantic_task(SKILL_ID, 'CHECKLIST_REVIEW')
    with pytest.raises(KeyError, match='unregistered'):
        registry.get('unknown')
    with pytest.raises(ValueError, match='duplicate skill'):
        registry.register(registered)


@pytest.mark.parametrize('field,value', [
    ('id', '../untrusted'), ('version', 'latest'), ('core_api', '2'),
    ('entry_workflow', 'module:execute'), ('capabilities', ['checklist_review'] * 2),
    ('semantic_tasks', ['CHECKLIST_REVIEW'] * 2),
    ('permissions', {'workspace_read': True, 'approved_artifact_write': True, 'external_network': 'always'}),
    ('governance', {'human_approval': 'optional', 'evidence_grounding': 'required', 'traceability': 'required'}),
    ('executable', 'untrusted_plugin.py'),
])
def test_invalid_or_executable_manifest_refused(field, value):
    raw = independent_manifest()
    raw[field] = value
    with pytest.raises(ValidationError):
        validate(raw)


def test_unvalidated_model_copy_cannot_weaken_core_policy():
    manifest = validate(independent_manifest()).model_copy(update={'core_api': '2'})
    registry = SkillRegistry()
    with pytest.raises(ValueError):
        registry.register(manifest)
    assert registry.manifests() == ()


def test_core_does_not_import_manuscript_or_ui_or_provider():
    root = Path(__file__).resolve().parents[1] / 'src' / 'ejris'
    sources = '\n'.join(path.read_text(encoding='utf-8') for path in root.rglob('*.py'))
    assert 'import scholarly_revision' not in sources
    assert 'from scholarly_revision' not in sources
    assert 'import streamlit' not in sources
    assert 'import openai' not in sources
