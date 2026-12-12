
"""Local immutable W07 publication for an explicitly approved, unchanged manuscript."""

from __future__ import annotations

import csv
import json
from datetime import UTC, datetime
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any

from docx import Document

from scholarly_revision.models.project_state import ProjectAuditEvent, ProjectState, ProjectStateRecord
from scholarly_revision.models.revision_draft import DocumentVersionRecord
from scholarly_revision.services.change_log_service import CHANGE_LOG_FIELDS
from scholarly_revision.services.response_only_service import (
    RESPONSES_FILE, RESPONSES_RECEIPT, _contained_bytes, _current_unsigned_review, _json_bytes,
    _publish, _response_records, _sha,
)

INTENT_FILE = 'audit/response_only_application_intent.json'
VERIFICATION_FILE = 'audit/response_only_output_verification.json'
APPROVAL_EVENT = 'RESPONSE_ONLY_EXACT_RESPONSES_APPROVED'
DRAFT_ONLY_FILES = ('working/revision_drafts.json', 'working/comment_approval_packet.json')
_SOURCE_COPY = 'outputs/versions/manuscript_v001_source.docx'
_HIGHLIGHTED_VERSION = 'outputs/versions/manuscript_v002_highlighted.docx'
_CLEAN_VERSION = 'outputs/versions/manuscript_v002_clean.docx'
_HIGHLIGHTED_ALIAS = 'outputs/Revised_Manuscript_Highlighted.docx'
_CLEAN_ALIAS = 'outputs/Revised_Manuscript_Clean.docx'
_MANIFEST = 'audit/document_version_manifest.json'
_CHANGE_LOG = 'audit/change_log.json'
_CHANGE_CSV = 'audit/change_log.csv'


def _exists(root: Path, role: str) -> bool:
    path = root / role
    return path.exists() or path.is_symlink()


def read_current_response_only_approval(root: Path) -> tuple[dict[str, Any], str]:
    """Revalidate the exact named W06 decision, not merely presence of a receipt."""
    snapshot, review_digest = _current_unsigned_review(root)
    raw = _contained_bytes(root, 'audit/' + RESPONSES_RECEIPT)
    receipt = json.loads(raw)
    exact_bytes = _contained_bytes(root, 'working/' + RESPONSES_FILE)
    exact = json.loads(exact_bytes)
    expected_keys = {'schema_version', 'mode', 'actor', 'rationale', 'manuscript_edit_authorized',
                     'source_document_sha256', 'input_sha256', 'review_sha256',
                     'reviewed_responses_sha256', 'records', 'approved_at'}
    if (set(receipt) != expected_keys
            or receipt.get('schema_version') != 1 or receipt.get('mode') != 'RESPONSE_ONLY'
            or not isinstance(receipt.get('actor'), str) or not receipt['actor'].strip()
            or not isinstance(receipt.get('rationale'), str) or not receipt['rationale'].strip()
            or receipt.get('manuscript_edit_authorized') is not False
            or receipt.get('review_sha256') != review_digest
            or receipt.get('reviewed_responses_sha256') != _sha(exact_bytes)
            or receipt.get('source_document_sha256') != snapshot['source_document_sha256']
            or receipt.get('input_sha256') != snapshot['input_sha256']
            or exact.get('mode') != 'RESPONSE_ONLY' or exact.get('schema_version') != 1
            or exact.get('approved') is not False or exact.get('review_sha256') != review_digest):
        raise ValueError('response-only application requires a current exact named response approval')
    try:
        records = exact['records']
        rebuilt = _response_records(snapshot, {item['comment_id']: item['exact_response'] for item in records})
        when = datetime.fromisoformat(receipt['approved_at'])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('response-only approval records or timestamp are invalid') from exc
    if records != rebuilt or receipt.get('records') != rebuilt or when.utcoffset() is None:
        raise ValueError('response-only approval records differ from the authenticated review')
    if any(_exists(root, name) for name in DRAFT_ONLY_FILES):
        raise ValueError('response-only apply refuses a workspace carrying manuscript edit decisions')
    digest = _sha(raw)
    if not response_only_approval_logged(root, digest, receipt['actor']):
        raise ValueError('response-only approval lacks its exact named W06 audit event')
    return receipt, digest


def response_only_approval_logged(root: Path, digest: str, actor: str) -> bool:
    state = ProjectStateRecord.model_validate_json(_contained_bytes(root, 'config/project_state.json'))
    lines = _contained_bytes(root, 'audit/project_timeline.jsonl').splitlines()
    events = [ProjectAuditEvent.model_validate_json(line) for line in lines if line.strip()]
    approvals = [e for e in events if e.event_type == APPROVAL_EVENT]
    return (len(approvals) == 1 and approvals[0].project_id == state.project_id
            and approvals[0].sequence <= state.sequence
            and approvals[0].action == 'approve_response_only_exact_responses'
            and approvals[0].from_state is ProjectState.TEXT_APPROVAL
            and approvals[0].to_state is ProjectState.TEXT_APPROVAL
            and approvals[0].actor == actor
            and approvals[0].details == {'mode': 'RESPONSE_ONLY', 'approval_sha256': digest})


def _transaction_time(root: Path, *, start: bool) -> datetime:
    if _exists(root, INTENT_FILE):
        try:
            when = datetime.fromisoformat(json.loads(_contained_bytes(root, INTENT_FILE))['prepared_at'])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError('response-only intent timestamp is malformed') from exc
        if when.utcoffset() is None:
            raise ValueError('response-only intent timestamp must have a timezone')
        return when
    if start:
        return datetime.now(UTC)
    raise ValueError('response-only application intent is absent')


def _output_payloads(root: Path, approval: dict[str, Any], when: datetime) -> dict[str, bytes]:
    source_roles = [x for x in approval['input_sha256'] if x.startswith('input/')]
    if len(source_roles) != 1:
        raise ValueError('response-only approval must explicitly bind one canonical input')
    original = _contained_bytes(root, source_roles[0])
    digest = _sha(original)
    if digest != approval['source_document_sha256'] or digest != approval['input_sha256'][source_roles[0]]:
        raise ValueError('response-only source changed before application')
    Document(BytesIO(original))
    versions = []
    for name, role, version, parent in (
        (_SOURCE_COPY, 'source', 'v001', None),
        (_HIGHLIGHTED_VERSION, 'highlighted', 'v002', 'v001'),
        (_CLEAN_VERSION, 'clean', 'v002', 'v001'),
    ):
        versions.append(DocumentVersionRecord(
            version=version, role=role, file_name=Path(name).name, source_hash=digest,
            output_hash=digest, parent_version=parent, creation_timestamp=when,
            applied_change_ids=[], verification_result='RESPONSE_ONLY_BYTE_IDENTICAL',
        ).model_dump(mode='json'))
    csv_stream = StringIO(newline='')
    csv.DictWriter(csv_stream, fieldnames=CHANGE_LOG_FIELDS, lineterminator='\n').writeheader()
    return {
        _SOURCE_COPY: original, _HIGHLIGHTED_VERSION: original, _CLEAN_VERSION: original,
        _CHANGE_LOG: _json_bytes({'schema_version': 1, 'confidential_text_included': False,
                                 'mode': 'RESPONSE_ONLY', 'changes': []}),
        _CHANGE_CSV: csv_stream.getvalue().encode(),
        _MANIFEST: _json_bytes({'schema_version': 1, 'versions': versions, 'latest_output_version': 'v002',
                               'mode': 'RESPONSE_ONLY', 'reserved_output_versions': ['v002']}),
        _HIGHLIGHTED_ALIAS: original, _CLEAN_ALIAS: original,
    }


def _intent(approval: dict[str, Any], approval_hash: str, actor: str,
            payloads: dict[str, bytes], when: datetime) -> dict[str, Any]:
    if not actor.strip() or actor != approval['actor']:
        raise ValueError('response-only application requires the named response approver')
    return {
        'schema_version': 1, 'mode': 'RESPONSE_ONLY', 'actor': actor,
        'w06_receipt_sha256': approval_hash, 'prepared_at': when.isoformat(),
        'source_document_sha256': approval['source_document_sha256'],
        'applied_change_count': 0, 'artifact_sha256': {k: _sha(v) for k, v in payloads.items()},
    }


def _destination(root: Path, role: str) -> Path:
    p = root / role
    if any(x.is_symlink() for x in (p, *p.parents) if x != root and x.is_relative_to(root)):
        raise ValueError(f'response-only destination is a symbolic link: {p.name}')
    return p


def _ensure_present_artifacts_match(root: Path, payloads: dict[str, bytes], *, allow_missing: bool) -> None:
    for role, expected in payloads.items():
        dest = _destination(root, role)
        if not dest.exists() and allow_missing:
            continue
        if not dest.is_file() or _contained_bytes(root, role) != expected:
            raise ValueError(f'response-only artifact is absent or differs from transaction: {dest.name}')


def _verification(intent: dict[str, Any]) -> dict[str, Any]:
    return {**intent, 'verified': True, 'final_release_approved': False,
            'intent_sha256': _sha(_json_bytes(intent)),
            'input_unchanged': True, 'all_manuscript_copies_byte_identical': True}


def apply_response_only_outputs(root: Path, *, actor: str) -> Path:
    """Publish exact copies under a resume-only intent; never overwrite existing bytes."""
    approval, approval_hash = read_current_response_only_approval(root)
    when = _transaction_time(root, start=True)
    payloads = _output_payloads(root, approval, when)
    intent = _intent(approval, approval_hash, actor, payloads, when)
    intent_path = _destination(root, INTENT_FILE)
    done_path = _destination(root, VERIFICATION_FILE)
    if intent_path.exists():
        if _contained_bytes(root, INTENT_FILE) != _json_bytes(intent):
            raise ValueError('response-only transaction intent differs from current approvals or original')
        _ensure_present_artifacts_match(root, payloads, allow_missing=not done_path.exists())
    else:
        if done_path.exists() or any(_destination(root, k).exists() for k in payloads):
            raise ValueError('response-only application refuses pre-existing, unowned output artifacts')
        _publish(intent_path, _json_bytes(intent))
    if done_path.exists():
        verify_response_only_outputs(root)
        return done_path
    for role, data in payloads.items():
        dest = _destination(root, role)
        # The immutable intent was persisted before creating output directories or files.
        dest.parent.mkdir(parents=True, exist_ok=True)
        _publish(_destination(root, role), data)
    _ensure_present_artifacts_match(root, payloads, allow_missing=False)
    current, current_hash = read_current_response_only_approval(root)
    if current_hash != approval_hash or current != approval:
        raise ValueError('response-only approval changed during output publication')
    return _publish(done_path, _json_bytes(_verification(intent)))


def verify_response_only_outputs(root: Path) -> dict[str, Any]:
    """Independently verify the current original, approval, inventory and full output bytes."""
    approval, approval_hash = read_current_response_only_approval(root)
    when = _transaction_time(root, start=False)
    payloads = _output_payloads(root, approval, when)
    expected_intent = _intent(approval, approval_hash, approval['actor'], payloads, when)
    if _contained_bytes(root, INTENT_FILE) != _json_bytes(expected_intent):
        raise ValueError('response-only transaction intent is stale')
    _ensure_present_artifacts_match(root, payloads, allow_missing=False)
    expected = _verification(expected_intent)
    if _contained_bytes(root, VERIFICATION_FILE) != _json_bytes(expected):
        raise ValueError('response-only independent output verification receipt is stale')
    return expected
