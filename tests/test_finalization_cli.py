import subprocess
import sys
from pathlib import Path

from phase7_helpers import (
    approved_manual_visual_qa_payload, make_ready_phase7_project,
)
from scholarly_revision.services.final_release_service import final_release_artifact_hashes
from scholarly_revision.services.gap_analysis_service import read_json, write_json

ROOT = Path(__file__).resolve().parents[1]


def run(*arguments: str):
    return subprocess.run(
        [sys.executable, *arguments], cwd=ROOT,
        capture_output=True, text=True, check=False,
    )


def test_finalization_cli_success_and_failure_cases(tmp_path: Path) -> None:
    root = make_ready_phase7_project(tmp_path)
    response = root / 'outputs' / 'Response_to_Reviewers.docx'
    # Bind the prior approval to intentionally different synthetic bytes;
    # DOCX ZIP timestamp granularity must not determine this regression.
    approval_path = root / 'audit' / 'final_release_approval.json'
    prior_approval = read_json(approval_path)
    response.write_bytes(response.read_bytes() + b'preceding synthetic revision')
    prior_approval['artifact_sha256'] = final_release_artifact_hashes(root)
    write_json(approval_path, prior_approval)
    response.unlink()
    generated = run(
        'scripts/generate_response_letter.py', '--project-root', str(root),
        '--response-draft', str(root / 'working' / 'completed_response.json'),
    )
    assert generated.returncode == 0, generated.stderr
    verified = run(
        'scripts/verify_response_letter.py', '--project-root', str(root),
        '--response-letter', str(response),
    )
    assert verified.returncode == 0, verified.stderr
    decisions = root / 'working' / 'cli_visual_decisions.json'
    write_json(decisions, approved_manual_visual_qa_payload(root))
    inspected = run(
        'scripts/manual_visual_qa.py', '--project-root', str(root),
        '--decisions', str(decisions),
    )
    assert inspected.returncode == 0, inspected.stderr
    checked = run(
        'scripts/run_final_consistency_check.py', '--project-root', str(root)
    )
    assert checked.returncode == 0, checked.stderr
    stale_release = run(
        'scripts/build_release_package.py', '--project-root', str(root),
        '--release-name', 'release_v001',
    )
    assert stale_release.returncode == 1
    assert not (root / 'Submission_Package' / 'release_v001').exists()
    # Represent a fresh, explicit synthetic author decision after re-inspection.
    approval = read_json(approval_path)
    approval['decision_timestamp'] = '2030-01-02T00:00:00Z'
    approval['artifact_sha256'] = final_release_artifact_hashes(root)
    write_json(approval_path, approval)
    checked = run('scripts/run_final_consistency_check.py', '--project-root', str(root))
    assert checked.returncode == 0, checked.stderr
    released = run(
        'scripts/build_release_package.py', '--project-root', str(root),
        '--release-name', 'release_v001',
    )
    assert released.returncode == 0, released.stderr
    duplicate = run(
        'scripts/build_release_package.py', '--project-root', str(root),
        '--release-name', 'release_v001',
    )
    assert duplicate.returncode == 1
    missing = run(
        'scripts/generate_response_letter.py', '--project-root', str(root / 'missing'),
        '--response-draft', str(root / 'missing.json'),
    )
    assert missing.returncode == 1
