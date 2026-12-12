"""Reusable, immutable state-graph policy for recoverable research workflows.

This checks structural transitions only. Application services must still verify
scientific evidence, named approvals, artifact hashes and authorization.
No file writes, callbacks, provider execution or domain dependencies occur here.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class WorkflowDefinition:
    workflow_id: str
    states: tuple[str, ...]
    initial_state: str
    terminal_states: frozenset[str]
    blocked_state: str
    transitions: tuple[tuple[str, str], ...]
    blockable_states: frozenset[str]

    def __post_init__(self) -> None:
        if not isinstance(self.states, tuple) or not isinstance(self.transitions, tuple):
            raise TypeError('workflow states and edges must be immutable tuples')
        if not isinstance(self.terminal_states, frozenset) or not isinstance(self.blockable_states, frozenset):
            raise TypeError('terminal and blockable states must be immutable sets')
        if not self.workflow_id.strip() or any(not isinstance(state, str) or not state.strip() for state in self.states):
            raise ValueError('workflow and state identities must not be blank')
        known = set(self.states)
        if len(known) != len(self.states):
            raise ValueError('duplicate workflow state')
        if (self.initial_state not in known or self.blocked_state not in known
                or self.initial_state == self.blocked_state):
            raise ValueError('invalid initial or blocked state')
        if (not self.terminal_states or not self.terminal_states <= known
                or self.blocked_state in self.terminal_states or self.initial_state in self.terminal_states):
            raise ValueError('invalid terminal states')
        if not self.blockable_states <= known - self.terminal_states - {self.blocked_state}:
            raise ValueError('invalid blockable states')
        if any(not isinstance(edge, tuple) or len(edge) != 2 for edge in self.transitions):
            raise ValueError('invalid transition edge')
        if len(set(self.transitions)) != len(self.transitions):
            raise ValueError('duplicate transition edge')
        for source, target in self.transitions:
            if source not in known or target not in known:
                raise ValueError('transition references unknown state')
            if source in self.terminal_states or self.blocked_state in (source, target) or source == target:
                raise ValueError('invalid normal transition')
        reached = {self.initial_state}
        while True:
            expanded = reached | {target for source, target in self.transitions if source in reached}
            if expanded == reached:
                break
            reached = expanded
        if reached != known - {self.blocked_state}:
            raise ValueError('unreachable workflow state')
        # All active states must have a path to a terminal state. Rework cycles
        # are legal, but permanent traps in the declared normal graph are not.
        finishable = set(self.terminal_states)
        while True:
            expanded = finishable | {source for source, target in self.transitions if target in finishable}
            if expanded == finishable:
                break
            finishable = expanded
        if finishable != known - {self.blocked_state}:
            raise ValueError('workflow state has no terminal path')

    def allowed_targets(self, current: str, *, blocked_from: str | None = None) -> tuple[str, ...]:
        """Normal structural targets, or exactly the prior state during recovery."""
        if current not in self.states:
            raise ValueError('unknown workflow state')
        if current == self.blocked_state:
            if blocked_from not in self.blockable_states:
                raise ValueError('invalid blocked recovery state')
            return (blocked_from,)
        if blocked_from is not None:
            raise ValueError('active workflow state cannot carry a recovery state')
        return tuple(target for source, target in self.transitions if source == current)

    def require_transition(self, current: str, target: str, *, blocked_from: str | None = None) -> None:
        if target not in self.allowed_targets(current, blocked_from=blocked_from):
            raise ValueError(f'invalid workflow transition: {current} -> {target}')

    def require_block(self, current: str) -> None:
        if current not in self.blockable_states:
            raise ValueError(f'cannot block workflow in {current}')
