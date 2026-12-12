from pathlib import Path

import json
import pytest

from scholarly_revision.services.project_memory_service import ProjectMemoryStore, MemoryConflict
from scholarly_revision.models.project_state import ProjectState
from scholarly_revision.ui.navigation import page_available


def project(tmp_path: Path, name: str) -> Path:
    root = tmp_path / name
    (root / 'working').mkdir(parents=True)
    return root


def add(store, title='Anonymous method', body='Synthetic observation'):
    return store.create(kind='METHOD_NOTE', title=title, body=body, actor='Synthetic Author')


def test_empty_read_does_not_create_database(tmp_path):
    store = ProjectMemoryStore(project(tmp_path, 'one'))
    assert store.records() == []
    assert not store.path.exists()
    assert json.loads(store.export_json())['records'] == []
    assert not store.path.exists()


def test_memory_lifecycle_and_project_isolation(tmp_path):
    first = ProjectMemoryStore(project(tmp_path, 'one'))
    second = ProjectMemoryStore(project(tmp_path, 'two'))
    identity = add(first, body='یادداشت آزمایشی')
    assert first.records(query='آزمایشی')[0]['memory_id'] == identity
    assert first.records(kind='PREFERENCE') == []
    assert second.records() == []
    reopened = ProjectMemoryStore(first.root)
    assert reopened.records()[0]['version'] == 1
    reopened.update(identity, expected_version=1, kind='WORKFLOW_LESSON', title='Anonymous revision',
                    body='Revised synthetic note', actor='Synthetic Author')
    assert first.records()[0]['version'] == 2
    assert json.loads(first.export_json())['scientific_evidence'] is False
    assert json.loads(second.export_json())['records'] == []
    first.delete(identity, expected_version=2, actor='Synthetic Author')
    assert reopened.records() == []


def test_stale_edit_and_delete_refused(tmp_path):
    store = ProjectMemoryStore(project(tmp_path, 'one'))
    identity = add(store)
    store.update(identity, expected_version=1, kind='METHOD_NOTE', title='Changed',
                 body='Synthetic change', actor='Synthetic Author')
    with pytest.raises(MemoryConflict):
        store.update(identity, expected_version=1, kind='METHOD_NOTE', title='Stale',
                     body='Synthetic stale edit', actor='Synthetic Author')
    with pytest.raises(MemoryConflict):
        store.delete(identity, expected_version=1, actor='Synthetic Author')
    assert store.records()[0]['title'] == 'Changed'


@pytest.mark.parametrize('field,value', [('actor', ' '), ('kind', 'EVIDENCE'), ('body', ''), ('title', 'x'*201)])
def test_invalid_memory_is_not_persisted(tmp_path, field, value):
    store = ProjectMemoryStore(project(tmp_path, 'one'))
    fields = dict(kind='METHOD_NOTE', title='Anonymous', body='Synthetic', actor='Synthetic Author')
    fields[field] = value
    with pytest.raises(ValueError):
        store.create(**fields)
    assert not store.path.exists()


def test_symbolic_database_refused(tmp_path):
    store = ProjectMemoryStore(project(tmp_path, 'one'))
    outside = tmp_path / 'outside.sqlite3'
    outside.write_bytes(b'untouched')
    try:
        store.path.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip('symlinks unavailable')
    with pytest.raises(ValueError, match='private regular file'):
        store.records()
    with pytest.raises(ValueError, match='private regular file'):
        add(store)
    assert outside.read_bytes() == b'untouched'


def test_memory_navigation_requires_project():
    assert not page_available('knowledge_memory', None, project_selected=False)
    assert page_available('knowledge_memory', ProjectState.INTAKE_REVIEW, project_selected=True)


@pytest.mark.parametrize('language,title', [('en', 'Knowledge & Memory Center'), ('fa', 'مرکز دانش و حافظه')])
def test_memory_page_renders_without_creating_database(tmp_path, language, title):
    testing = pytest.importorskip('streamlit.testing.v1')
    root = project(tmp_path, 'one')
    def page(raw_root):
        from scholarly_revision.ui.pages.knowledge_memory import render
        render(None, raw_root, 'Synthetic Author')
    app = testing.AppTest.from_function(page, args=(str(root),), default_timeout=30)
    app.session_state['ui_language'] = language
    app.run(timeout=30)
    assert not app.exception
    assert any(title in item.value for item in app.markdown)
    assert not ProjectMemoryStore(root).path.exists()


@pytest.mark.parametrize('language', ['en', 'fa'])
def test_memory_category_formatter_is_serializable(language):
    import pickle
    from functools import partial
    from scholarly_revision.ui.pages.knowledge_memory import _category_label

    labels = {'ALL': 'All categories' if language == 'en' else 'همه دسته‌ها',
              'METHOD_NOTE': 'Method note' if language == 'en' else 'یادداشت روش'}
    formatter = pickle.loads(pickle.dumps(partial(_category_label, labels=labels)))
    assert formatter('ALL') == labels['ALL']
    assert formatter('METHOD_NOTE') == labels['METHOD_NOTE']
