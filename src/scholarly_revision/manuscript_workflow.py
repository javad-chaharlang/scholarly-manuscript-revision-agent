"""Manuscript workflow composition; science and approval gates stay in services."""
from ejris.core.workflows import WorkflowDefinition
from scholarly_revision.models.project_state import ProjectState as S

STATE_ORDER = (
    S.NEW, S.INTAKE_PENDING, S.INTAKE_REVIEW, S.GAP_ANALYSIS_PENDING,
    S.PLAN_APPROVAL, S.REVISION_DRAFTING, S.TEXT_APPROVAL, S.REVISION_APPLICATION,
    S.SCIENTIFIC_QA, S.RESPONSE_PREPARATION, S.VISUAL_QA, S.READY_FOR_RELEASE,
    S.RELEASED,
)

# Normal forward transitions plus the existing intentional intake bypass and
# rework edges. Blocking and exact resume are handled by the core separately.
MANUSCRIPT_WORKFLOW = WorkflowDefinition(
    workflow_id='manuscript_revision',
    states=tuple(state.value for state in (*STATE_ORDER, S.BLOCKED)),
    initial_state=S.NEW.value,
    terminal_states=frozenset({S.RELEASED.value}),
    blocked_state=S.BLOCKED.value,
    transitions=tuple((source.value, target.value) for source, target in (
        *zip(STATE_ORDER, STATE_ORDER[1:]),
        (S.INTAKE_PENDING, S.GAP_ANALYSIS_PENDING),
        (S.TEXT_APPROVAL, S.REVISION_DRAFTING),
        (S.READY_FOR_RELEASE, S.VISUAL_QA),
        (S.READY_FOR_RELEASE, S.SCIENTIFIC_QA),
    )),
    blockable_states=frozenset(state.value for state in STATE_ORDER if state is not S.RELEASED),
)
