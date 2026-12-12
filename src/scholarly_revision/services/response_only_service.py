
"""Prepare an explicit, unsigned response-only review for an approved no-edit plan."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from scholarly_revision.models.enums import ApprovalState, ChangeType, CoverageStatus, EvidenceStatus, RevisionStatus
from scholarly_revision.models.gap_analysis import GapAnalysisAssessment
from scholarly_revision.models.reviewer import ReviewerComment, RevisionAction
from scholarly_revision.services.approval_service import approval_gate_status
from scholarly_revision.services.config_loader import load_project_manifest
from scholarly_revision.services.gap_analysis_service import write_json
from scholarly_revision.tools.manuscript_structure_reader import read_manuscript_structure

REVIEW_FILE = 'response_only_review.json'
RESPONSES_FILE = 'response_only_exact_responses.json'
RESPONSES_RECEIPT = 'response_only_response_approval.json'
_PLAN_RECEIPT = 'audit/response_only_plan_approval.json'
_PLAN = 'working/revision_plan.json'


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _contained_bytes(root: Path, name: str) -> bytes:
    rel = Path(name)
    if rel.is_absolute() or '..' in rel.parts:
        raise ValueError('response-only input path must be relative and contained')
    path = root / rel
    if any(parent.is_symlink() for parent in (path, *path.parents) if parent != root and parent.is_relative_to(root)):
        raise ValueError('response-only input must not traverse a symbolic link')
    if not path.is_file():
        raise ValueError(f'required response-only input is absent: {rel.name}')
    return path.read_bytes()


def has_response_only_plan(root: Path) -> bool:
    path = root / _PLAN
    receipt = root / _PLAN_RECEIPT
    if receipt.exists() or receipt.is_symlink():
        return True
    if not path.exists():
        return False
    actions = json.loads(_contained_bytes(root, _PLAN)).get('actions', [])
    return any(isinstance(x, dict) and x.get('change_type') == ChangeType.RESPONSE_ONLY.value for x in actions)


def build_response_only_review(root: Path, *, candidate_plan: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate the real, current W05 prerequisites; preparation never grants W06 approval."""
    files = {}
    def get(name: str) -> Any:
        data = _contained_bytes(root, name)
        files[name] = _sha(data)
        return json.loads(data)

    plan = get(_PLAN) if candidate_plan is None else candidate_plan
    if candidate_plan is not None:
        files[_PLAN] = _sha(_json_bytes(candidate_plan))
    if not isinstance(plan.get('actions'), list) or not plan['actions']:
        raise ValueError('response-only review requires an explicit plan')
    actions = [RevisionAction.model_validate(item) for item in plan['actions']]
    if any(a.change_type is not ChangeType.RESPONSE_ONLY for a in actions):
        raise ValueError('response-only review does not accept mutation or mixed plans')
    if plan.get('approval_gate_status') != 'APPROVED' or approval_gate_status(actions).value != 'APPROVED':
        raise ValueError('response-only review requires a complete approved plan')
    if plan.get('manuscript_modified') is not False:
        raise ValueError('response-only plan must declare no manuscript modification')
    for action in actions:
        if (action.approval_state is not ApprovalState.APPROVED
                or action.approval_decision != 'APPROVE'
                or action.decision_timestamp is None or action.decision_timestamp.utcoffset() is None
                or not (action.decision_maker or '').strip()
                or not (action.author_note or '').strip()
                or not action.rationale.strip()
                or action.status is not RevisionStatus.PLANNED
                or action.target_object or action.old_text_summary or action.proposed_text
                or action.modified_action_text or action.applied_location
                or action.evidence_ids or action.evidence_requirements
                or action.reference_requirements or action.experiment_requirements
                or action.statistical_requirements or action.unresolved_questions or action.evidence_request
                or len(action.comment_ids) != 1):
            raise ValueError(f'response-only action {action.action_id} has an unresolved or unchecked prerequisite')

    comment_list = [ReviewerComment.model_validate(v) for v in get('working/reviewer_comments.json')]
    comments = {c.comment_id: c for c in comment_list}
    assigned = {a.comment_ids[0]: a for a in actions}
    if (not comments or len(comments) != len(comment_list) or len(assigned) != len(actions)
            or set(comments) != set(assigned)
            or len({a.action_id for a in actions}) != len(actions)):
        raise ValueError('response-only plan must cover every exact comment once')
    if any(c.manual_review_required or c.shared_with for c in comment_list):
        raise ValueError('response-only review does not cover manual or shared requests')

    imported = get('working/gap_analysis_imported.json')
    if imported.get('import_metadata', {}).get('source_sha256') != plan.get('source_gap_analysis_hash'):
        raise ValueError('response-only plan and imported analysis fingerprints differ')
    assessment_list = [GapAnalysisAssessment.model_validate(item) for item in imported['assessments']]
    assessments = {a.comment_id: a for a in assessment_list}
    if (len(assessments) != len(assessment_list) or set(assessments) != set(comments)
            or any(a.original_comment != comments[k].original_comment for k, a in assessments.items())):
        raise ValueError('response-only assessment differs from the exact comment inventory')

    gap_input = get('working/gap_analysis_input.json')
    existing = get('working/manuscript_structure.json')
    elements = {i['element_id']: i for i in existing['elements']}
    if len(elements) != len(existing['elements']):
        raise ValueError('response-only manuscript structure has duplicate identifiers')
    manifest_role = 'config/project_manifest.yaml'
    manifest_digest = _sha(_contained_bytes(root, manifest_role))
    manifest = load_project_manifest(root / manifest_role)
    if _sha(_contained_bytes(root, manifest_role)) != manifest_digest:
        raise ValueError('response-only manifest changed during review preparation')
    files[manifest_role] = manifest_digest
    original = manifest.input_files.manuscript
    if not original or Path(original).name != original or '/' in original or '\\' in original:
        raise ValueError('response-only manuscript must be a named canonical input')
    original_role = 'input/' + original
    original_sha = _sha(_contained_bytes(root, original_role))
    if gap_input.get('manuscript_source', {}).get('sha256') != original_sha:
        raise ValueError('response-only original differs from the reviewed manuscript')
    files[original_role] = original_sha
    actual_elements = json.loads(json.dumps(read_manuscript_structure(root / original_role).to_dict()['elements']))
    if actual_elements != existing['elements'] or _sha(_contained_bytes(root, original_role)) != original_sha:
        raise ValueError('response-only source extraction differs from the current original')
    for assessment in assessments.values():
        action = assigned[assessment.comment_id]
        if (assessment.coverage_status is not CoverageStatus.FULLY_ADDRESSED
                or assessment.verification_status is not EvidenceStatus.VERIFIED
                or assessment.manual_review_required is not False
                or assessment.author_decision_required is not True
                or assessment.shared_with_comments or assessment.missing_elements or assessment.required_actions
                or assessment.required_experiments or assessment.required_references or assessment.required_statistics
                or assessment.experiment_completion_claimed or not assessment.manuscript_evidence
                or len(assessment.action_proposals) != 1
                or assessment.action_proposals[0].change_type is not ChangeType.RESPONSE_ONLY
                or assessment.action_proposals[0].target_section != action.target_section):
            raise ValueError(f'response-only request {assessment.comment_id} still requires review or work')
        for evidence in assessment.manuscript_evidence:
            if (evidence.status is not EvidenceStatus.VERIFIED or not evidence.location_verified
                    or not evidence.element_ids
                    or any(k not in elements or elements[k].get('uncertain') for k in evidence.element_ids)):
                raise ValueError(f'response-only request {assessment.comment_id} lacks checked original evidence')

    return {
        'schema_version': 1, 'mode': 'RESPONSE_ONLY', 'status': 'AWAITING_EXACT_RESPONSE_APPROVAL',
        'source_document_sha256': original_sha, 'input_sha256': files, 'approved_response_count': 0,
        'records': [
            {'comment_id': k, 'exact_comment': comments[k].original_comment,
             'exact_comment_sha256': _sha(comments[k].original_comment.encode()),
             'response_only_plan_action': assigned[k].model_dump(mode='json'),
             'evidence': [e.model_dump(mode='json') for e in assessments[k].manuscript_evidence],
             'researcher_approval': None, 'exact_response': None}
            for k in sorted(comments)
        ],
    }


def prepare_response_only_review(root: Path) -> Path:
    payload = build_response_only_review(root)
    pinned = json.loads(_contained_bytes(root, _PLAN_RECEIPT))
    if pinned.get('mode') != 'RESPONSE_ONLY' or pinned.get('review_sha256') != _sha(_json_bytes(payload)):
        raise ValueError('response-only review inputs differ from the approved plan snapshot')
    return _publish(root / 'working' / REVIEW_FILE, _json_bytes(payload))


def _json_bytes(payload: dict[str, Any]) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def pin_response_only_plan(root: Path, *, actor: str) -> None:
    if not actor.strip():
        raise ValueError('response-only plan requires a named researcher')
    snapshot = build_response_only_review(root)
    receipt = {'schema_version': 1, 'mode': 'RESPONSE_ONLY', 'actor': actor,
               'review_sha256': _sha(_json_bytes(snapshot)),
               'input_sha256': snapshot['input_sha256'],
               'exact_response_approval_granted': False}
    _publish(root / _PLAN_RECEIPT, _json_bytes(receipt))


def _publish(dest: Path, data: bytes) -> Path:
    if dest.is_symlink():
        raise ValueError('response-only review cannot target a symbolic link')
    # Same-directory staging and fail-closed publication; do not overwrite a reviewed snapshot.
    if dest.exists():
        if not dest.is_file() or dest.read_bytes() != data:
            raise ValueError('existing response-only review layout or snapshot differs')
        return dest
    staged: Path | None = None
    try:
        with NamedTemporaryFile(dir=dest.parent, prefix='.response-only-', delete=False) as f:
            staged = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.link(staged, dest)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)
    return dest


def _current_unsigned_review(root: Path) -> tuple[dict[str, Any], str]:
    snapshot = build_response_only_review(root)
    digest = _sha(_json_bytes(snapshot))
    pinned = json.loads(_contained_bytes(root, _PLAN_RECEIPT))
    if pinned.get('mode') != 'RESPONSE_ONLY' or pinned.get('review_sha256') != digest:
        raise ValueError('response-only review inputs differ from the approved plan snapshot')
    if _sha(_contained_bytes(root, 'working/' + REVIEW_FILE)) != digest:
        raise ValueError('response-only unsigned review differs from the approved plan snapshot')
    return snapshot, digest


def _response_records(snapshot: dict[str, Any], responses: dict[str, str]) -> list[dict[str, str]]:
    expected = [r['comment_id'] for r in snapshot['records']]
    if (not isinstance(responses, dict) or set(responses) != set(expected)
            or any(not isinstance(v, str) or not v.strip() for v in responses.values())):
        raise ValueError('response-only candidate must include one exact nonblank response per comment')
    return [
        {'comment_id': k, 'exact_response': responses[k],
         'exact_response_sha256': _sha(responses[k].encode('utf-8'))}
        for k in expected
    ]


def prepare_response_only_exact_responses(
    root: Path, *, responses: dict[str, str], actor: str, replace_reviewed_sha256: str | None = None,
) -> Path:
    if not actor.strip():
        raise ValueError('response-only draft responses require a named researcher')
    snapshot, review_digest = _current_unsigned_review(root)
    records = _response_records(snapshot, responses)
    payload = {'schema_version': 1, 'mode': 'RESPONSE_ONLY', 'review_sha256': review_digest,
               'prepared_by': actor, 'approved': False, 'records': records}
    receipt = root / 'audit' / RESPONSES_RECEIPT
    if receipt.exists() or receipt.is_symlink():
        raise ValueError('response-only exact draft is locked by its approval receipt')
    dest = root / 'working' / RESPONSES_FILE
    if replace_reviewed_sha256 is not None:
        prior = _contained_bytes(root, 'working/' + RESPONSES_FILE)
        if _sha(prior) != replace_reviewed_sha256:
            raise ValueError('response-only exact draft changed; review its new fingerprint')
        if receipt.exists() or receipt.is_symlink():
            raise ValueError('response-only exact draft is locked by its approval receipt')
        # Local single-writer Studio: only the unsigned prior candidate may be replaced.
        return write_json(dest, payload)
    return _publish(dest, _json_bytes(payload))


def approve_response_only_exact_responses(
    root: Path, *, reviewed_sha256: str, actor: str, decision_maker: str, rationale: str,
) -> Path:
    if not actor.strip() or actor != decision_maker or not rationale.strip():
        raise ValueError('response-only response approval requires named researcher and rationale')
    snapshot, review_digest = _current_unsigned_review(root)
    data = _contained_bytes(root, 'working/' + RESPONSES_FILE)
    if _sha(data) != reviewed_sha256:
        raise ValueError('exact response-only draft differs from the displayed fingerprint')
    candidate = json.loads(data)
    if (candidate.get('schema_version') != 1 or candidate.get('mode') != 'RESPONSE_ONLY'
            or candidate.get('review_sha256') != review_digest or candidate.get('approved') is not False):
        raise ValueError('exact response-only draft is not current')
    records = candidate['records']
    if records != _response_records(snapshot, {r['comment_id']: r['exact_response'] for r in records}):
        raise ValueError('exact response-only records or canonical hashes changed')
    from datetime import UTC, datetime
    receipt = {
        'schema_version': 1, 'mode': 'RESPONSE_ONLY', 'actor': actor,
        'rationale': rationale, 'manuscript_edit_authorized': False,
        'source_document_sha256': snapshot['source_document_sha256'], 'input_sha256': snapshot['input_sha256'],
        'review_sha256': review_digest, 'reviewed_responses_sha256': reviewed_sha256,
        'records': records,
    }
    # Repeat from a previously completed receipt only for the exact same decision.
    dest = root / 'audit' / RESPONSES_RECEIPT
    if dest.exists() or dest.is_symlink():
        current = json.loads(_contained_bytes(root, 'audit/' + RESPONSES_RECEIPT))
        prior_time = current.pop('approved_at', None)
        if current != receipt or not prior_time:
            raise ValueError('exact response-only approval already records a different decision')
        return dest
    receipt['approved_at'] = datetime.now(UTC).isoformat()
    return _publish(dest, _json_bytes(receipt))


@dataclass(frozen=True)
class ResponseOnlyPreview:
    review_sha256: str
    source_sha256: str
    comments: list[dict[str, Any]]
    responses: dict[str, str]
    candidate_sha256: str | None = None
    approved: bool = False
    approved_by: str | None = None


def response_only_preview(root: Path) -> ResponseOnlyPreview:
    """Show deliberate locally persisted words and hashes without conferring approval."""
    snapshot, review_digest = _current_unsigned_review(root)
    basic = dict(review_sha256=review_digest, source_sha256=snapshot['source_document_sha256'],
                 comments=snapshot['records'])
    candidate_path = root / 'working' / RESPONSES_FILE
    if not candidate_path.exists() and not candidate_path.is_symlink():
        return ResponseOnlyPreview(**basic, responses={})
    data = _contained_bytes(root, 'working/' + RESPONSES_FILE)
    candidate = json.loads(data)
    if (candidate.get('mode') != 'RESPONSE_ONLY' or candidate.get('schema_version') != 1
            or candidate.get('review_sha256') != review_digest or candidate.get('approved') is not False):
        raise ValueError('staged exact response does not belong to this review')
    records = candidate['records']
    responses = {r['comment_id']: r['exact_response'] for r in records}
    if records != _response_records(snapshot, responses):
        raise ValueError('staged exact response records or hashes have changed')
    basic.update(responses=responses, candidate_sha256=_sha(data))
    receipt = root / 'audit' / RESPONSES_RECEIPT
    if receipt.exists() or receipt.is_symlink():
        from scholarly_revision.services.response_only_application_service import (
            read_current_response_only_approval, response_only_approval_logged,
        )
        raw = _contained_bytes(root, 'audit/' + RESPONSES_RECEIPT)
        actor = json.loads(raw).get('actor')
        if isinstance(actor, str) and response_only_approval_logged(root, _sha(raw), actor):
            checked, _ = read_current_response_only_approval(root)
            return ResponseOnlyPreview(**basic, approved=True, approved_by=checked['actor'])
    return ResponseOnlyPreview(**basic)
