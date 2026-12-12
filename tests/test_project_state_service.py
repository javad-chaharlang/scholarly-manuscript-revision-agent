from pathlib import Path

import pytest

from scholarly_revision.models.project_state import ProjectState
from scholarly_revision.services.project_state_service import ProjectStateService


def test_state_transitions_block_resume_and_timeline(tmp_path: Path) -> None:
    root = tmp_path / 'project'
    (root / 'config').mkdir(parents=True)
    (root / 'audit').mkdir()
    service = ProjectStateService(root)
    record = service.initialize('synthetic-project', actor='tester')
    assert record.state is ProjectState.NEW
    record = service.transition(
        ProjectState.INTAKE_PENDING, action='begin', actor='tester',
    )
    assert record.state is ProjectState.INTAKE_PENDING
    with pytest.raises(ValueError, match='invalid project transition'):
        service.transition(ProjectState.RELEASED, action='skip', actor='tester')
    blocked = service.block(
        ['Synthetic missing input'], action='check', actor='tester',
    )
    assert blocked.blocked_from is ProjectState.INTAKE_PENDING
    resumed = service.transition(
        ProjectState.INTAKE_PENDING, action='resume', actor='tester',
    )
    assert resumed.state is ProjectState.INTAKE_PENDING
    timeline = service.timeline()
    assert [item.sequence for item in timeline] == list(range(len(timeline)))
    assert timeline[-1].to_state is ProjectState.INTAKE_PENDING


def test_audit_details_reject_confidential_content_keys(tmp_path: Path) -> None:
    root = tmp_path / 'project'
    (root / 'config').mkdir(parents=True)
    (root / 'audit').mkdir()
    service = ProjectStateService(root)
    service.initialize('synthetic-project')
    with pytest.raises(ValueError, match='confidentiality-safe'):
        service.record_event(
            event_type='BAD', action='bad', actor='tester',
            details={'manuscript_text': 'not written'},
        )


@pytest.mark.parametrize('operation', ['transition', 'block', 'record_event', 'empty_blockers'])
def test_invalid_operation_preserves_state_and_timeline(tmp_path: Path, operation: str) -> None:
    service = ProjectStateService(tmp_path)
    service.initialize('synthetic-project')
    before = service.state_path.read_bytes(), service.timeline_path.read_bytes()
    kwargs = dict(action='test', actor='tester', details={'manuscript_text': 'synthetic'})
    with pytest.raises(ValueError):
        if operation == 'transition':
            service.transition(ProjectState.INTAKE_PENDING, **kwargs)
        elif operation == 'block':
            service.block(['Synthetic blocker'], **kwargs)
        elif operation == 'empty_blockers':
            service.block([], action='test', actor='tester')
        else:
            service.record_event(event_type='TEST', **kwargs)
    assert (service.state_path.read_bytes(), service.timeline_path.read_bytes()) == before
    service.transition(ProjectState.INTAKE_PENDING, action='retry', actor='tester')
    assert service.load().sequence == 1
    assert [event.sequence for event in service.timeline()] == [0, 1]


def test_invalid_initialization_can_be_retried(tmp_path: Path) -> None:
    service = ProjectStateService(tmp_path)
    with pytest.raises(ValueError):
        service.initialize('synthetic-project', actor='')
    assert not service.state_path.exists()
    assert not service.timeline_path.exists()
    assert service.initialize('synthetic-project').sequence == 0
    assert len(service.timeline()) == 1


def test_blocked_new_project_can_resume_only_new(tmp_path):
    service = ProjectStateService(tmp_path)
    service.initialize('synthetic-project')
    service.block(['Synthetic intake obstacle'], action='check', actor='tester')
    before = service.state_path.read_bytes(), service.timeline_path.read_bytes()
    with pytest.raises(ValueError, match='recorded prior state'):
        service.transition(ProjectState.INTAKE_PENDING, action='skip', actor='tester')
    assert (service.state_path.read_bytes(), service.timeline_path.read_bytes()) == before
    assert service.transition(ProjectState.NEW, action='resume', actor='tester').state is ProjectState.NEW
    assert service.transition(ProjectState.INTAKE_PENDING, action='begin', actor='tester').sequence == 3


def test_direct_block_transition_does_not_bypass_required_blocker(tmp_path):
    service = ProjectStateService(tmp_path)
    service.initialize('synthetic-project')
    service.transition(ProjectState.INTAKE_PENDING, action='begin', actor='tester')
    before = service.state_path.read_bytes(), service.timeline_path.read_bytes()
    with pytest.raises(ValueError, match='invalid project transition'):
        service.transition(ProjectState.BLOCKED, action='skip blocker', actor='tester')
    assert (service.state_path.read_bytes(), service.timeline_path.read_bytes()) == before
