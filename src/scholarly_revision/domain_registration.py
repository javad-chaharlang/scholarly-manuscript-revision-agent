"""Built-in domain guidance composition, with exact reviewed snapshots."""
from importlib.resources import files
import json

from ejris.core.domains import DomainPack, DomainRegistry
from scholarly_revision.skill_registration import SKILL_ID, manuscript_skill_registry

DOMAIN_KEY = 'ejris_domain_guidance'


def manuscript_domain_registry() -> DomainRegistry:
    registry = DomainRegistry(manuscript_skill_registry())
    data = json.loads(files('scholarly_revision').joinpath('domain_packs.json').read_bytes())
    for item in data:
        registry.register(DomainPack.model_validate_json(json.dumps(item)))
    return registry


def domain_snapshot(pack_id: str) -> dict:
    return manuscript_domain_registry().get(pack_id, skill_id=SKILL_ID).model_dump(mode='json')


def validate_domain_snapshot(payload: dict) -> None:
    if DOMAIN_KEY not in payload:
        return
    snapshot = payload[DOMAIN_KEY]
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get('id'), str):
        raise ValueError('invalid domain guidance snapshot')
    if snapshot != domain_snapshot(snapshot['id']):
        raise ValueError('domain guidance changed; prepare and approve a new context')
