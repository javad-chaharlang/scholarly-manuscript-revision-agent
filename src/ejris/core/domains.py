"""Versioned, declarative domain guidance; never evidence or executable policy."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ejris.core.skills import Identifier, Version, SkillRegistry


class DomainCheck(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True, strict=True)
    id: Identifier
    guidance: Annotated[str, Field(min_length=1, max_length=800)]

    @field_validator('guidance')
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError('domain guidance must not be blank')
        return value


class DomainPack(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True, strict=True)
    id: Identifier
    version: Version
    core_api: Literal['1']
    skill_id: Identifier
    title: Annotated[str, Field(min_length=1, max_length=160)]
    checks: Annotated[tuple[DomainCheck, ...], Field(min_length=1, max_length=30)]
    scientific_evidence: Literal[False]

    @field_validator('checks')
    @classmethod
    def unique_checks(cls, values: tuple[DomainCheck, ...]) -> tuple[DomainCheck, ...]:
        if len({check.id for check in values}) != len(values):
            raise ValueError('duplicate domain check ID')
        return values


class DomainRegistry:
    def __init__(self, skills: SkillRegistry):
        self._skills = skills
        self._packs: dict[str, DomainPack] = {}

    def register(self, pack: DomainPack) -> DomainPack:
        if not isinstance(pack, DomainPack):
            raise TypeError('validated DomainPack required')
        validated = DomainPack.model_validate_json(pack.model_dump_json())
        self._skills.get(validated.skill_id)
        if validated.id in self._packs:
            raise ValueError('duplicate domain pack ID')
        self._packs[validated.id] = validated
        return validated

    def get(self, pack_id: str, *, skill_id: str) -> DomainPack:
        if pack_id not in self._packs:
            raise ValueError('unregistered domain pack')
        pack = self._packs[pack_id]
        if pack.skill_id != skill_id:
            raise ValueError('domain pack is incompatible with skill')
        return pack

    def packs(self, *, skill_id: str) -> tuple[DomainPack, ...]:
        return tuple(self._packs[key] for key in sorted(self._packs)
                     if self._packs[key].skill_id == skill_id)
