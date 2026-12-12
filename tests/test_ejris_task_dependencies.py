import pytest
from ejris.core import TaskDependencyGraph


def test_transitive_dependencies_deterministic_and_unresolved():
    graph = TaskDependencyGraph((('response', ('review', 'plan')), ('review', ('plan',)),
                                 ('plan', ()), ('unrelated', ())))
    assert graph.prerequisites('response') == ('plan', 'review')
    assert graph.unresolved('response', frozenset({'plan'})) == ('review',)
    assert graph.unresolved('response', frozenset({'plan', 'review'})) == ()
    assert graph.prerequisites('unrelated') == ()


@pytest.mark.parametrize('entries', [
    (('a', ('a',)),),
    (('a', ('b',)), ('b', ('a',))),
    (('a', ('missing',)),),
    (('a', ()), ('a', ())),
    (('a', ('b', 'b')), ('b', ())),
])
def test_bad_dependency_graph_is_rejected(entries):
    with pytest.raises(ValueError):
        TaskDependencyGraph(entries)
