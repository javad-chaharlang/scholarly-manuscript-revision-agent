from hashlib import sha256
from pathlib import Path

import pytest

from phase7_helpers import make_ready_phase7_project
from scholarly_revision.tools.release_package_builder import (
    build_release_package, read_verified_release_files,
)


def test_release_package_hashes_allowlist_and_overwrite_refusal(tmp_path: Path) -> None:
    root = make_ready_phase7_project(tmp_path)
    (root / 'outputs' / 'confidential-notes.txt').write_text('excluded', encoding='utf-8')
    (root / 'input' / 'original-reviewer-file.docx').write_bytes(b'excluded')
    result = build_release_package(root, 'release_v001')
    names = {item.release_path for item in result.manifest.artifacts}
    assert names == {
        'Revised_Manuscript_Highlighted.docx',
        'Revised_Manuscript_Clean.docx',
        'Response_to_Reviewers.docx',
        'Revision_Master.xlsx',
        'Final_QA_Report.xlsx',
        'Final_Release_Report.json',
    }
    assert 'confidential-notes.txt' not in names
    assert 'original-reviewer-file.docx' not in names
    for artifact in result.manifest.artifacts:
        released = result.package_path / artifact.release_path
        assert sha256(released.read_bytes()).hexdigest() == artifact.sha256
    assert result.manifest_path.is_file()
    with pytest.raises(FileExistsError):
        build_release_package(root, 'release_v001')


def test_release_package_versions_are_immutable_siblings(tmp_path: Path) -> None:
    root = make_ready_phase7_project(tmp_path)
    first = build_release_package(root, 'release_v001')
    second = build_release_package(root, 'release_v002')
    assert first.package_path != second.package_path
    assert first.package_path.is_dir() and second.package_path.is_dir()


def test_stale_ready_report_cannot_package_changed_workbook(tmp_path):
    root = make_ready_phase7_project(tmp_path)
    workbook = root / 'outputs' / 'Revision_Master.xlsx'
    workbook.write_bytes(workbook.read_bytes() + b'synthetic changed bytes')
    with pytest.raises(ValueError, match='fresh artifact-bound author approval'):
        build_release_package(root, 'release_v001')
    assert not (root / 'Submission_Package' / 'release_v001').exists()


def test_unreviewed_qa_alternates_are_excluded(tmp_path):
    root = make_ready_phase7_project(tmp_path)
    (root / 'outputs' / 'Final_QA_Report.docx').write_bytes(b'unreviewed synthetic file')
    (root / 'outputs' / 'Final_QA_Report.xlsx').write_bytes(b'unreviewed synthetic file')
    result = build_release_package(root, 'release_v001')
    assert not (result.package_path / 'Final_QA_Report.docx').exists()
    assert (result.package_path / 'Final_QA_Report.xlsx').read_bytes() == (
        root / 'outputs' / 'Scientific_QA_Report.xlsx'
    ).read_bytes()


def test_copy_time_change_does_not_leave_partial_release(tmp_path, monkeypatch):
    import shutil
    root = make_ready_phase7_project(tmp_path)
    original = shutil.copy2

    def copy_changed(source, target):
        if source.name == 'Revision_Master.xlsx':
            source.write_bytes(source.read_bytes() + b'synthetic copy-time change')
        return original(source, target)

    monkeypatch.setattr(shutil, 'copy2', copy_changed)
    with pytest.raises(ValueError, match='changed during copy'):
        build_release_package(root, 'release_v001')
    assert not (root / 'Submission_Package' / 'release_v001').exists()


def test_refreshed_approval_is_not_a_substitute_for_fresh_consistency_report(tmp_path):
    from scholarly_revision.services.final_release_service import final_release_artifact_hashes
    from scholarly_revision.services.gap_analysis_service import read_json, write_json
    root = make_ready_phase7_project(tmp_path)
    workbook = root / 'outputs' / 'Revision_Master.xlsx'
    workbook.write_bytes(workbook.read_bytes() + b'synthetic changed bytes')
    approval_path = root / 'audit' / 'final_release_approval.json'
    approval = read_json(approval_path)
    approval['artifact_sha256'] = final_release_artifact_hashes(root)
    write_json(approval_path, approval)
    with pytest.raises(ValueError, match='report is stale'):
        build_release_package(root, 'release_v001')
    assert not (root / 'Submission_Package' / 'release_v001').exists()


@pytest.mark.parametrize('damage', ['modified', 'missing', 'manifest', 'linked'])
def test_local_release_download_rejects_unverifiable_package(tmp_path, damage):
    root = make_ready_phase7_project(tmp_path)
    result = build_release_package(root, 'release_v001')
    path = result.package_path / 'Revised_Manuscript_Clean.docx'
    if damage == 'modified':
        path.write_bytes(path.read_bytes()[:-1] + bytes([path.read_bytes()[-1] ^ 1]))
    elif damage == 'missing':
        path.unlink()
    elif damage == 'manifest':
        from scholarly_revision.services.gap_analysis_service import read_json, write_json
        manifest = read_json(result.manifest_path)
        manifest['artifacts'][0]['approved'] = False
        write_json(result.manifest_path, manifest)
    elif damage == 'linked':
        payload = path.read_bytes()
        outside = tmp_path / 'unapproved-local.docx'
        outside.write_bytes(payload)
        path.unlink()
        try:
            path.symlink_to(outside)
        except (OSError, NotImplementedError):
            pytest.skip('symbolic links unavailable')
    with pytest.raises(ValueError, match='release|Release'):
        read_verified_release_files(result.package_path)


def test_local_release_download_ignores_unmanifested_files(tmp_path):
    root = make_ready_phase7_project(tmp_path)
    result = build_release_package(root, 'release_v001')
    (result.package_path / 'private-synthetic-notes.txt').write_text('not approved', encoding='utf-8')
    files = read_verified_release_files(result.package_path)
    assert set(files) == {
        'Release_Manifest.json', *(item.release_path for item in result.manifest.artifacts)
    }



def test_abrupt_exit_while_staging_keeps_release_name_retryable(tmp_path):
    import subprocess
    import sys

    root = make_ready_phase7_project(tmp_path)
    result = subprocess.run(
        [sys.executable, '-c', '''
import os
from pathlib import Path
import shutil
import sys
from scholarly_revision.tools.release_package_builder import build_release_package

original_copy = shutil.copy2
def exit_after_one_copy(source, target):
    original_copy(source, target)
    os._exit(42)

shutil.copy2 = exit_after_one_copy
build_release_package(Path(sys.argv[1]), 'release_v001')
''', str(root)], capture_output=True, check=False,
    )
    assert result.returncode == 42, result.stderr.decode(errors='replace')
    release_directory = root / 'Submission_Package'
    assert not list(release_directory.glob('release_v*'))
    abandoned, = release_directory.glob('.pending-release-*')
    assert list(abandoned.rglob('Revised_Manuscript_Highlighted.docx'))
    assert not list(abandoned.rglob('Release_Manifest.json'))

    published = build_release_package(root, 'release_v001')
    assert published.manifest_path.is_file()
    assert read_verified_release_files(published.package_path)
    assert list(release_directory.glob('release_v*')) == [published.package_path]


def test_conflicting_release_at_publication_keeps_existing_files(tmp_path, monkeypatch):
    from scholarly_revision.tools import release_package_builder as builder

    root = make_ready_phase7_project(tmp_path)
    destination = root / 'Submission_Package' / 'release_v001'
    original_write = builder.write_json

    def create_conflict(path, payload):
        result = original_write(path, payload)
        destination.mkdir()
        (destination / 'existing.txt').write_text('preserve', encoding='utf-8')
        return result

    monkeypatch.setattr(builder, 'write_json', create_conflict)
    with pytest.raises(FileExistsError, match='already exists'):
        build_release_package(root, 'release_v001')
    assert [p.name for p in destination.iterdir()] == ['existing.txt']
    assert not list(destination.parent.glob('.pending-release-*'))
