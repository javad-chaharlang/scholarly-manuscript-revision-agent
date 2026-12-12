from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scholarly_revision.ui.components import studio


@pytest.fixture
def widgets(monkeypatch):
    fake = SimpleNamespace(session_state={'ui_language': 'en'},
                           download_button=Mock(), warning=Mock())
    monkeypatch.setattr(studio, 'st', fake)
    return fake


def test_disabled_download_never_inspects_or_reads_file(tmp_path, monkeypatch, widgets):
    artifact = tmp_path / 'synthetic.docx'
    artifact.write_bytes(b'Anonymous synthetic artifact')
    with monkeypatch.context() as patch:
        patch.setattr(Path, 'is_file', Mock(side_effect=AssertionError('unexpected stat')))
        patch.setattr(Path, 'read_bytes', Mock(side_effect=AssertionError('unexpected read')))
        studio.download(artifact, 'Download', 'test', disabled=True)
    kwargs = widgets.download_button.call_args.kwargs
    assert kwargs['disabled'] is True
    assert kwargs['data'] == b''
    widgets.warning.assert_not_called()


def test_enabled_download_uses_real_bytes(tmp_path, widgets):
    artifact = tmp_path / 'synthetic.docx'
    artifact.write_bytes(b'Anonymous synthetic artifact')
    studio.download(artifact, 'Download', 'test')
    kwargs = widgets.download_button.call_args.kwargs
    assert kwargs['disabled'] is False
    assert kwargs['data'] == artifact.read_bytes()
    assert kwargs['file_name'] == artifact.name
    widgets.warning.assert_not_called()


def test_missing_download_remains_disabled(tmp_path, widgets):
    studio.download(tmp_path / 'missing.docx', 'Download', 'test')
    kwargs = widgets.download_button.call_args.kwargs
    assert kwargs['disabled'] is True
    assert kwargs['data'] == b''


@pytest.mark.parametrize('locale, message', [
    ('en', 'The artifact could not be read. Refresh the project and try again.'),
    ('fa', 'خواندن فایل ممکن نبود. پروژه را تازه‌سازی کنید و دوباره تلاش کنید.'),
])
def test_unreadable_download_fails_closed(tmp_path, monkeypatch, widgets, locale, message):
    artifact = tmp_path / 'synthetic.docx'
    artifact.write_bytes(b'Anonymous synthetic artifact')
    widgets.session_state['ui_language'] = locale
    with monkeypatch.context() as patch:
        patch.setattr(Path, 'read_bytes', Mock(side_effect=PermissionError('private diagnostic')))
        studio.download(artifact, 'Download', 'test')
    kwargs = widgets.download_button.call_args.kwargs
    assert kwargs['disabled'] is True
    assert kwargs['data'] == b''
    widgets.warning.assert_called_once_with(message)
