"""Immutable dependency graph, independent of domain, storage and provider."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TaskDependencyGraph:
    """Edges point from a task to its prerequisites; cycles are never executable."""

    entries: tuple[tuple[str, tuple[str, ...]], ...]

    def __post_init__(self) -> None:
        if not isinstance(self.entries, tuple):
            raise TypeError('dependency entries must be immutable')
        graph = {}
        for entry in self.entries:
            if not isinstance(entry, tuple) or len(entry) != 2:
                raise ValueError('invalid dependency entry')
            key, dependencies = entry
            if (not isinstance(key, str) or not key.strip() or key in graph
                    or not isinstance(dependencies, tuple)
                    or any(not isinstance(item, str) or not item.strip() for item in dependencies)
                    or len(set(dependencies)) != len(dependencies)):
                raise ValueError('invalid or duplicate task dependency')
            graph[key] = dependencies
        if any(dependency not in graph for values in graph.values() for dependency in values):
            raise ValueError('unknown prerequisite task')
        self.topological_order()

    def topological_order(self) -> tuple[str, ...]:
        remaining = {key: set(values) for key, values in self.entries}
        ordered = []
        while remaining:
            ready = sorted(key for key, values in remaining.items() if not values)
            if not ready:
                raise ValueError('task dependency cycle')
            ordered.extend(ready)
            for key in ready:
                del remaining[key]
            for values in remaining.values():
                values.difference_update(ready)
        return tuple(ordered)

    def prerequisites(self, task_id: str) -> tuple[str, ...]:
        graph = dict(self.entries)
        if task_id not in graph:
            raise ValueError('unknown dependency task')
        pending = list(graph[task_id])
        visited = set()
        while pending:
            key = pending.pop()
            if key not in visited:
                visited.add(key)
                pending.extend(graph[key])
        return tuple(key for key in self.topological_order() if key in visited)

    def unresolved(self, task_id: str, completed: frozenset[str]) -> tuple[str, ...]:
        return tuple(key for key in self.prerequisites(task_id) if key not in completed)
