import json

import pytest
from pydantic import ValidationError

from ejris.core import DomainPack, DomainRegistry, SkillRegistry
from scholarly_revision.domain_registration import manuscript_domain_registry, domain_snapshot
from scholarly_revision.skill_registration import SKILL_ID, manuscript_skill_registry


def test_builtin_domain_registry():
    registry = manuscript_domain_registry()
    assert {pack.id for pack in registry.packs(skill_id=SKILL_ID)} == {
        'general_science', 'ai_machine_learning', 'quantum_computing'}
    pack = registry.get('quantum_computing', skill_id=SKILL_ID)
    assert pack.scientific_evidence is False
    with pytest.raises(ValueError, match='incompatible'):
        registry.get(pack.id, skill_id='other_skill')
    with pytest.raises(ValueError, match='duplicate'):
        registry.register(pack)


@pytest.mark.parametrize('field,value', [
    ('scientific_evidence', True), ('core_api', '2'), ('executable', 'untrusted.py'),
    ('checks', [{'id': 'same', 'guidance': 'First'}, {'id': 'same', 'guidance': 'Second'}]),
])
def test_domain_pack_cannot_be_executable_or_evidence(field, value):
    data = domain_snapshot('general_science')
    data[field] = value
    with pytest.raises(ValidationError):
        DomainPack.model_validate_json(json.dumps(data))


def test_unregistered_skill_cannot_receive_domain_pack():
    pack = DomainPack.model_validate_json(json.dumps(domain_snapshot('general_science')))
    with pytest.raises(KeyError):
        DomainRegistry(SkillRegistry()).register(pack)
