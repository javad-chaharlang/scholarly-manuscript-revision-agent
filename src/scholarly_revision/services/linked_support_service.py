'''Resolve linked support from existing project-local registries, never from AI output.'''
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from scholarly_revision.models.evidence import EvidenceRecord
from scholarly_revision.models.reference import ReferenceRecord
from scholarly_revision.models.revision_draft import RevisionDraft
from scholarly_revision.services.config_loader import load_project_manifest
from scholarly_revision.services.gap_analysis_service import read_json
from scholarly_revision.services.project_workspace import sha256_file


def _registry(root: Path, path: Path, keys: tuple[str, ...], identity: str) -> dict[str, dict]:
    # Refuse symlink escapes, including a symlinked registry directory.
    if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
        raise ValueError('linked support registry is outside the project or a symbolic link')
    if not path.is_file():
        return {}
    raw = read_json(path)
    if isinstance(raw, dict):
        raw = next((raw[key] for key in keys if key in raw), None)
    if not isinstance(raw, list):
        raise ValueError('linked support registry must contain a list')
    result = {}
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get(identity), str) or not item[identity].strip():
            raise ValueError('linked support registry contains an invalid identity')
        if item[identity] in result:
            raise ValueError('duplicate linked support registry identity: ' + item[identity])
        result[item[identity]] = item
    return result


def _evidence_source(root: Path, record: EvidenceRecord) -> dict[str, Any]:
    """Hash a declared local source only; never resolve remote or outside-project files."""
    if not record.source_path:
        return {'source_status': 'NOT_DECLARED'}
    path = root / record.source_path
    try:
        # Classify a lexical escape before relative_to() can raise ValueError.
        if not path.is_relative_to(root):
            return {'source_status': 'OUTSIDE_PROJECT'}
        relative = path.relative_to(root)
        if '..' in relative.parts:
            return {'source_status': 'OUTSIDE_PROJECT'}
        current = root
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                return {'source_status': 'SYMLINK_REFUSED'}
        if not path.resolve().is_relative_to(root):
            return {'source_status': 'OUTSIDE_PROJECT'}
        if not path.is_file():
            return {'source_status': 'MISSING'}
        return {'source_status': 'PRESENT', 'source_sha256': sha256_file(path)}
    except (OSError, ValueError, RuntimeError):
        return {'source_status': 'UNREADABLE'}


def evidence_records(root: Path) -> dict[str, EvidenceRecord]:
    root = root.resolve()
    return {key: EvidenceRecord.model_validate(item) for key, item in
            _registry(root, root / 'working' / 'evidence_records.json',
                      ('evidence_records', 'evidence', 'records'), 'evidence_id').items()}


def reference_records(root: Path) -> dict[str, ReferenceRecord]:
    root = root.resolve()
    manifest_path = root / 'config' / 'project_manifest.yaml'
    if manifest_path.is_symlink() or not manifest_path.resolve().is_relative_to(root):
        raise ValueError('reference manifest is outside the project or a symbolic link')
    name = load_project_manifest(manifest_path).input_files.reference_registry
    if not name:
        return {}
    return {key: ReferenceRecord.model_validate(item) for key, item in
            _registry(root, root / 'input' / name, ('references', 'records'), 'reference_id').items()}


def support_inventory(root: Path) -> list[dict[str, Any]]:
    """Read-only inventory, intentionally excluding file contents and absolute paths."""
    root = root.resolve()
    rows = []
    for key, record in sorted(evidence_records(root).items()):
        source = _evidence_source(root, record)
        rows.append({'kind': 'Evidence', 'id': key, 'title': record.title,
                     'status': record.status.value, 'comments': record.related_comment_ids,
                     'verified': record.status.value == 'VERIFIED' and source['source_status'] in {'PRESENT', 'NOT_DECLARED'},
                     **source})
    for key, record in sorted(reference_records(root).items()):
        rows.append({'kind': 'Reference', 'id': key, 'title': record.title or '',
                     'status': 'VERIFIED' if record.bibliographic_verified else 'UNVERIFIED',
                     'comments': record.requested_by_comment_ids,
                     'verified': record.bibliographic_verified,
                     'source_status': 'BIBLIOGRAPHIC_RECORD'})
    return rows


def linked_support_snapshot(root: Path, draft: RevisionDraft) -> dict[str, Any]:
    """Record metadata and its fingerprint; verification is recorded, not independently inferred."""
    root = root.resolve()
    rows = []
    if draft.evidence_ids:
        records = evidence_records(root)
        for identity in sorted(draft.evidence_ids):
            if identity not in records:
                raise ValueError(f'{draft.draft_id} references unknown evidence ID: {identity}')
            record = records[identity]
            if record.related_comment_ids and not set(record.related_comment_ids).intersection(draft.comment_ids):
                raise ValueError(f'{draft.draft_id} evidence is linked to a different comment: {identity}')
            source = _evidence_source(root, record)
            # No-source legacy records retain their original metadata-only fingerprint.
            rows.append({'kind': 'Evidence', 'id': identity, 'title': record.title,
                         'status': record.status.value,
                         'verified': record.status.value == 'VERIFIED' and source['source_status'] in {'PRESENT', 'NOT_DECLARED'},
                         'record': record.model_dump(mode='json'),
                         **(source if record.source_path else {})})
    if draft.reference_ids:
        records = reference_records(root)
        for identity in sorted(draft.reference_ids):
            if identity not in records:
                raise ValueError(f'{draft.draft_id} references unknown reference ID: {identity}')
            record = records[identity]
            if record.requested_by_comment_ids and not set(record.requested_by_comment_ids).intersection(draft.comment_ids):
                raise ValueError(f'{draft.draft_id} reference is linked to a different comment: {identity}')
            rows.append({'kind': 'Reference', 'id': identity, 'title': record.title or '',
                         'status': 'VERIFIED' if record.bibliographic_verified else 'UNVERIFIED',
                         'verified': record.bibliographic_verified,
                         'record': record.model_dump(mode='json')})
    digest = (hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False,
                                      separators=(',', ':')).encode('utf-8')).hexdigest()
              if rows else None)
    return {'sha256': digest, 'verified': all(row['verified'] for row in rows),
            'records': [{key: value for key, value in row.items() if key != 'record'} for row in rows]}
