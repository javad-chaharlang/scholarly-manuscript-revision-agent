'''Regression checks for single-artifact local JSON publication.'''
import json

import pytest

from scholarly_revision.services import gap_analysis_service as artifacts


def test_serialization_failure_preserves_the_previous_decision(tmp_path):
    path = tmp_path / 'decision.json'
    path.write_bytes(b'{"approval": "original"}\n')
    original = path.read_bytes()
    with pytest.raises(TypeError):
        artifacts.write_json(path, {'a_partial': 'must not be written', 'z_invalid': object()})
    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize('method', ['fsync', 'replace'])
@pytest.mark.parametrize('previous', [False, True])
def test_staging_or_publication_failure_preserves_current_visibility(
    tmp_path, monkeypatch, method, previous,
):
    path = tmp_path / 'decision.json'
    original = b'{"approval": "original"}\n'
    if previous:
        path.write_bytes(original)

    def fail(*args):
        raise OSError('injected synthetic write failure')

    monkeypatch.setattr(artifacts.os, method, fail)
    with pytest.raises(OSError, match='injected synthetic'):
        artifacts.write_json(path, {'approval': 'replacement'})
    if previous:
        assert path.read_bytes() == original
    else:
        assert not path.exists()
    assert not list(tmp_path.glob('.json-write-*'))


def test_success_keeps_existing_json_format_and_decision_scope(tmp_path):
    path = tmp_path / 'private' / 'decision.json'
    data = {'z_status': 'معتبر', 'approval': 'specific'}
    assert artifacts.write_json(path, data) == path
    expected = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + '\n'
    assert path.read_bytes() == expected.encode('utf-8')
    assert artifacts.read_json(path) == data


def test_json_writer_refuses_existing_link_without_touching_target(tmp_path):
    private = tmp_path / 'prior.json'
    private.write_text('prior', encoding='utf-8')
    linked = tmp_path / 'decision.json'
    try:
        linked.symlink_to(private)
    except (OSError, NotImplementedError):
        pytest.skip('symbolic links unavailable')
    with pytest.raises(ValueError, match='symbolic link'):
        artifacts.write_json(linked, {'approval': False})
    assert linked.is_symlink()
    assert private.read_text(encoding='utf-8') == 'prior'
