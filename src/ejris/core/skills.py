"""Validated skill declarations and an explicit, in-process registry.

A declaration does not execute code, grant file access, or authorize a provider.
The core has no dependency on manuscript workflows or user interfaces.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CORE_API_VERSION = '1'
Identifier = Annotated[str, Field(pattern=r'^[a-z][a-z0-9_]{0,63}$')]
TaskIdentifier = Annotated[str, Field(pattern=r'^[A-Z][A-Z0-9_]{0,79}$')]
Version = Annotated[str, Field(pattern=r'^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$')]


class SkillPermissions(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True, strict=True)
    workspace_read: bool
    approved_artifact_write: bool
    external_network: Literal['denied', 'approval_required']


class SkillGovernance(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True, strict=True)
    human_approval: Literal['required']
    evidence_grounding: Literal['required']
    traceability: Literal['required']


class SkillManifest(BaseModel):
    """Declarative identity and capability inventory, never executable configuration."""

    model_config = ConfigDict(extra='forbid', frozen=True, strict=True)
    id: Identifier
    version: Version
    core_api: Literal['1']
    title: Annotated[str, Field(min_length=1, max_length=160)]
    entry_workflow: Identifier
    capabilities: Annotated[tuple[Identifier, ...], Field(min_length=1, max_length=100)]
    semantic_tasks: Annotated[tuple[TaskIdentifier, ...], Field(max_length=100)] = ()
    permissions: SkillPermissions
    governance: SkillGovernance

    @field_validator('capabilities', 'semantic_tasks')
    @classmethod
    def unique_ids(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(values)) != len(values):
            raise ValueError('duplicate skill capability or semantic task')
        return values

    @field_validator('title')
    @classmethod
    def nonblank_title(cls, value: str) -> str:
        if not value.strip():
            raise ValueError('skill title must not be blank')
        return value


class SkillRegistry:
    """Explicit local registration; no scanning, importing, or executing plugins."""

    def __init__(self) -> None:
        self._skills: dict[str, SkillManifest] = {}

    def register(self, manifest: SkillManifest) -> SkillManifest:
        if not isinstance(manifest, SkillManifest):
            raise TypeError('validated SkillManifest required')
        # Revalidate even a model created with model_construct/model_copy.
        validated = SkillManifest.model_validate_json(manifest.model_dump_json())
        if validated.core_api != CORE_API_VERSION:
            raise ValueError('unsupported core API')
        if validated.id in self._skills:
            raise ValueError(f'duplicate skill ID: {validated.id}')
        self._skills[validated.id] = validated
        return validated

    def get(self, skill_id: str) -> SkillManifest:
        try:
            return self._skills[skill_id]
        except KeyError:
            raise KeyError(f'unregistered skill: {skill_id}') from None

    def manifests(self) -> tuple[SkillManifest, ...]:
        return tuple(self._skills[key] for key in sorted(self._skills))

    def require_semantic_task(self, skill_id: str, task_type: str) -> SkillManifest:
        manifest = self.get(skill_id)
        if task_type not in manifest.semantic_tasks:
            raise ValueError(f'semantic task not declared by skill: {task_type}')
        return manifest
