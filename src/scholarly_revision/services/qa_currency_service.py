"""Current-project QA source snapshots shared by service and UI gates."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from scholarly_revision.services.config_loader import load_project_manifest
from scholarly_revision.services.project_workspace import sha256_file
from scholarly_revision.services.response_only_application_service import INTENT_FILE, VERIFICATION_FILE, verify_response_only_outputs
from scholarly_revision.services.response_only_service import RESPONSES_RECEIPT, has_response_only_plan


def _safe_path(root: Path, path: Path) -> Path:
    if not path.is_relative_to(root):
        raise ValueError('QA source outside project')
    relative = path.relative_to(root)
    if '..' in relative.parts:
        raise ValueError('QA source outside project')
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('QA source is a symbolic link')
    if not path.resolve().is_relative_to(root):
        raise ValueError('QA source outside project')
    return path


def qa_project_source_hashes(project_root: str | Path) -> dict[str, str]:
    """Fingerprint canonical local inputs, including the presence/absence of optional files."""
    root = Path(project_root).expanduser().resolve()
    paths = {
        'highlighted_manuscript': root / 'outputs' / 'Revised_Manuscript_Highlighted.docx',
        'clean_manuscript': root / 'outputs' / 'Revised_Manuscript_Clean.docx',
        'change_log': root / 'audit' / 'change_log.json',
        'manifest': root / 'config' / 'project_manifest.yaml',
        'evidence_records': root / 'working' / 'evidence_records.json',
    }
    if has_response_only_plan(root):
        verify_response_only_outputs(root)
        paths.update({
            'response_only_w06_approval': root / 'audit' / RESPONSES_RECEIPT,
            'response_only_intent': root / INTENT_FILE,
            'response_only_verification': root / VERIFICATION_FILE,
        })
    manifest = _safe_path(root, paths['manifest'])
    if manifest.is_file():
        inputs = load_project_manifest(manifest).input_files
        for key, name in (('results_registry', inputs.result_registry),
                          ('reference_registry', inputs.reference_registry)):
            if name:
                paths[key] = root / 'input' / name
    return {
        'project/' + key: sha256_file(path) if path.is_file() else 'ABSENT'
        for key, candidate in paths.items() for path in [_safe_path(root, candidate)]
    }


def qa_report_current(project_root: str | Path, report: dict[str, Any]) -> bool:
    """Never authorize a project QA decision from a missing or superseded snapshot."""
    try:
        expected = report.get('source_hashes', {})
        actual = qa_project_source_hashes(project_root)
        if not isinstance(expected, dict) or {key: value for key, value in expected.items()
                if key.startswith('project/')} != actual:
            return False
        for role in ('highlighted_manuscript', 'clean_manuscript',
                     'reference_registry', 'results_registry'):
            key = 'project/' + role
            if key in actual and (actual[key] == 'ABSENT' or expected.get(role) != actual[key]):
                return False
        return True
    except (OSError, ValueError, RuntimeError, TypeError, AttributeError):
        return False
