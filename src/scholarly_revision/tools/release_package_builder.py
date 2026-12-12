'''Build immutable allowlisted local submission packages with SHA-256 hashes.'''

from __future__ import annotations

import shutil
from hashlib import sha256
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from io import BytesIO
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from scholarly_revision.models.release import (
    FinalReleaseReport, ReleaseArtifact, ReleaseManifest,
)
from scholarly_revision.models.scientific_audit import FinalReleaseReadiness
from scholarly_revision.services.final_release_service import current_final_release_approval
from scholarly_revision.services.gap_analysis_service import write_json
from scholarly_revision.services.project_workspace import sha256_file


@dataclass(frozen=True, slots=True)
class ReleasePackageResult:
    package_path: Path
    manifest_path: Path
    manifest: ReleaseManifest


_BASE_ARTIFACTS = (
    ('highlighted_manuscript', 'Revised_Manuscript_Highlighted.docx', 'Revised_Manuscript_Highlighted.docx'),
    ('clean_manuscript', 'Revised_Manuscript_Clean.docx', 'Revised_Manuscript_Clean.docx'),
    ('response_letter', 'Response_to_Reviewers.docx', 'Response_to_Reviewers.docx'),
    ('revision_workbook', 'Revision_Master.xlsx', 'Revision_Master.xlsx'),
    ('final_release_report', 'Final_Release_Report.json', 'Final_Release_Report.json'),
)


_QA_ARTIFACT = ('final_qa_report', 'Scientific_QA_Report.xlsx', 'Final_QA_Report.xlsx')
_RELEASE_ARTIFACTS = (*_BASE_ARTIFACTS, _QA_ARTIFACT)
_RELEASE_MANIFEST = 'Release_Manifest.json'


def _read_release_file(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'release file is missing or not a regular file: {path.name}')
    return path.read_bytes()


def read_verified_release_files(package: Path) -> dict[str, bytes]:
    '''Read only canonical, manifest-listed files, and use the verified byte snapshots.'''
    package = Path(package)
    if package.is_symlink() or package.parent.is_symlink() or not package.is_dir():
        raise ValueError('release package is not a regular local directory')
    manifest_bytes = _read_release_file(package / _RELEASE_MANIFEST)
    manifest = ReleaseManifest.model_validate_json(manifest_bytes)
    required = {role: (f'outputs/{source}', target)
                for role, source, target in _RELEASE_ARTIFACTS}
    listed = {item.role: (item.source_path, item.release_path) for item in manifest.artifacts}
    if (
        manifest.schema_version != 1
        or manifest.release_name != package.name
        or not manifest.immutable
        or not manifest.final_author_approved
        or manifest.readiness not in {FinalReleaseReadiness.READY,
                                      FinalReleaseReadiness.READY_WITH_WARNINGS}
        or len(manifest.artifacts) != len(required)
        or listed != required
        or not all(item.approved for item in manifest.artifacts)
    ):
        raise ValueError('release manifest does not describe the canonical approved package')
    files = {}
    for artifact in manifest.artifacts:
        payload = _read_release_file(package / artifact.release_path)
        if len(payload) != artifact.size_bytes or sha256(payload).hexdigest() != artifact.sha256:
            raise ValueError(f'release file does not match its manifest: {artifact.release_path}')
        files[artifact.release_path] = payload
    files[_RELEASE_MANIFEST] = manifest_bytes
    return files


def zip_verified_release_files(files: dict[str, bytes]) -> bytes:
    stream = BytesIO()
    with ZipFile(stream, 'w', compression=ZIP_DEFLATED) as archive:
        for name, payload in sorted(files.items()):
            archive.writestr(name, payload)
    return stream.getvalue()


def build_release_package(
    project_root: str | Path,
    release_name: str,
) -> ReleasePackageResult:
    root = Path(project_root).expanduser().resolve()
    report_path = root / 'outputs' / 'Final_Release_Report.json'
    report_bytes = report_path.read_bytes()
    report = FinalReleaseReport.model_validate_json(report_bytes)
    allowed = report.readiness is FinalReleaseReadiness.READY or (
        report.readiness is FinalReleaseReadiness.READY_WITH_WARNINGS
        and report.final_author_approved
    )
    if not allowed or not report.release_permitted:
        raise ValueError(
            'release package requires READY or explicitly author-approved READY_WITH_WARNINGS'
        )
    approval, approved = current_final_release_approval(root)
    if not approved:
        raise ValueError('release package requires fresh artifact-bound author approval')
    approved_hashes = approval['artifact_sha256']
    if approved_hashes != report.approved_artifact_sha256:
        raise ValueError('release report is stale; rerun final consistency checks')
    report_hash = sha256(report_bytes).hexdigest()
    ReleaseManifest(
        release_name=release_name, created_at=datetime.now(UTC),
        readiness=report.readiness,
        final_author_approved=report.final_author_approved,
    )
    release_directory = root / 'Submission_Package'
    if release_directory.is_symlink():
        raise ValueError('release directory must not be a symbolic link')
    destination = release_directory / release_name
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f'release package already exists: {destination}')
    outputs = root / 'outputs'
    candidates = [
        (role, outputs / source_name, release_file)
        for role, source_name, release_file in _RELEASE_ARTIFACTS
    ]
    missing = [path.name for _, path, _ in candidates if not path.is_file()]
    if missing:
        raise FileNotFoundError('release artifacts are missing: ' + ', '.join(missing))

    release_directory.mkdir(mode=0o700, exist_ok=True)
    artifacts = []
    # Keep an interrupted run outside the published name. Staging lives on
    # the same filesystem so the final rename publishes the whole directory.
    with TemporaryDirectory(prefix='.pending-release-', dir=release_directory,
                            ignore_cleanup_errors=True) as staging_root:
        staged = Path(staging_root) / release_name
        staged.mkdir(mode=0o700)
        for role, source, release_file in candidates:
            target = staged / release_file
            shutil.copy2(source, target)
            digest = sha256_file(target)
            expected = report_hash if role == 'final_release_report' else approved_hashes[source.name]
            if digest != expected:
                raise ValueError(f'release artifact changed during copy: {source.name}')
            artifacts.append(ReleaseArtifact(
                role=role,
                source_path=source.relative_to(root).as_posix(),
                release_path=target.relative_to(staged).as_posix(),
                sha256=digest,
                size_bytes=target.stat().st_size,
            ))
        manifest = ReleaseManifest(
            release_name=release_name,
            created_at=datetime.now(UTC),
            readiness=report.readiness,
            final_author_approved=report.final_author_approved,
            artifacts=artifacts,
            excluded_categories=[
                'original reviewer files', 'original manuscript',
                'confidential experimental files', 'API keys', 'local databases',
                'internal prompts', 'temporary files', 'synthetic fixtures',
            ],
        )
        write_json(staged / _RELEASE_MANIFEST, manifest.model_dump(mode='json'))
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(f'release package already exists: {destination}')
        staged.rename(destination)
    return ReleasePackageResult(
        package_path=destination,
        manifest_path=destination / _RELEASE_MANIFEST,
        manifest=manifest,
    )
