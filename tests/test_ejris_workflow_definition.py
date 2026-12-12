from dataclasses import replace

import pytest

from ejris.core import WorkflowDefinition
from scholarly_revision.manuscript_workflow import MANUSCRIPT_WORKFLOW, STATE_ORDER
from scholarly_revision.models.project_state import ProjectState
from scholarly_revision.services.project_state_service import TRANSITIONS


def independent_workflow():
    return WorkflowDefinition(
        workflow_id='anonymous_checklist',
        states=('COLLECT', 'REVIEW', 'DONE', 'BLOCKED'),
        initial_state='COLLECT',
        terminal_states=frozenset({'DONE'}),
        blocked_state='BLOCKED',
        transitions=(('COLLECT', 'REVIEW'), ('REVIEW', 'DONE'), ('REVIEW', 'COLLECT')),
        blockable_states=frozenset({'COLLECT', 'REVIEW'}),
    )


def test_independent_workflow_structural_policy():
    graph = independent_workflow()
    assert graph.allowed_targets('COLLECT') == ('REVIEW',)
    graph.require_transition('REVIEW', 'COLLECT')
    graph.require_block('COLLECT')
    graph.require_transition('BLOCKED', 'COLLECT', blocked_from='COLLECT')
    assert graph.allowed_targets('DONE') == ()
    with pytest.raises(ValueError, match='invalid workflow transition'):
        graph.require_transition('COLLECT', 'DONE')
    with pytest.raises(ValueError, match='invalid workflow transition'):
        graph.require_transition('BLOCKED', 'DONE', blocked_from='COLLECT')
    with pytest.raises(ValueError, match='cannot block'):
        graph.require_block('DONE')


@pytest.mark.parametrize('updates', [
    {'states': ('COLLECT', 'REVIEW', 'DONE', 'BLOCKED', 'ORPHAN')},
    {'transitions': (('COLLECT', 'REVIEW'), ('REVIEW', 'DONE'), ('DONE', 'COLLECT'))},
    {'transitions': (('COLLECT', 'REVIEW'), ('REVIEW', 'DONE'), ('REVIEW', 'UNKNOWN'))},
    {'transitions': (('COLLECT', 'REVIEW'), ('COLLECT', 'DONE'), ('REVIEW', 'REVIEW'))},
    {'transitions': (('COLLECT', 'REVIEW'), ('REVIEW', 'DONE'), ('REVIEW', 'DONE'))},
    {'blockable_states': frozenset({'DONE'})},
    {'initial_state': 'BLOCKED'},
    {'transitions': (('COLLECT', 'REVIEW'), ('COLLECT', 'DONE'))},
])
def test_malformed_workflow_is_rejected(updates):
    with pytest.raises(ValueError):
        replace(independent_workflow(), **updates)


def test_manuscript_graph_preserves_existing_normal_edges():
    graph = MANUSCRIPT_WORKFLOW
    expected = {(a.value, b.value) for a, b in zip(STATE_ORDER, STATE_ORDER[1:])}
    expected |= {('INTAKE_PENDING', 'GAP_ANALYSIS_PENDING'),
                 ('TEXT_APPROVAL', 'REVISION_DRAFTING'),
                 ('READY_FOR_RELEASE', 'VISUAL_QA'),
                 ('READY_FOR_RELEASE', 'SCIENTIFIC_QA')}
    assert set(graph.transitions) == expected
    assert set(graph.states) == {state.value for state in ProjectState}
    for state in STATE_ORDER:
        assert {target.value for target in TRANSITIONS[state] if target is not ProjectState.BLOCKED} == set(graph.allowed_targets(state.value))
        if state is not ProjectState.RELEASED:
            assert graph.allowed_targets('BLOCKED', blocked_from=state.value) == (state.value,)
    assert graph.allowed_targets('RELEASED') == ()
