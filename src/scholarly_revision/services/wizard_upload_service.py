'''Serializable, filesystem-backed upload drafts for the New Project wizard.'''

from __future__ import annotations

import json
import os
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any, Mapping, MutableMapping
from uuid import uuid4

from scholarly_revision.ui.state import safe_upload_name


REVIEWER_ROLE = 'reviewer_file'
MANUSCRIPT_ROLE = 'manuscript_file'
REQUIRED_ROLES = (REVIEWER_ROLE, MANUSCRIPT_ROLE)
ROLE_EXTENSIONS = {
    REVIEWER_ROLE: '.docx', MANUSCRIPT_ROLE: '.docx',
    'editor_letter': '.docx', 'result_registry': '.json',
    'reference_registry': '.json', 'response_sample': '.docx',
    'previous_manuscript': '.docx', 'journal_template': '.docx',
}
MAX_UPLOAD_BYTES = 100 * 1024 * 1024
MAX_DOCX_EXPANDED_BYTES = 512 * 1024 * 1024
MAX_DOCX_MEMBERS = 10000
DOCX_MEMBERS = ('[Content_Types].xml', 'word/document.xml')
MANIFEST_NAME = 'wizard_draft.json'
DEFAULT_DRAFT_ROOT_NAME = 'scholarly-revision-wizard'


class WizardUploadError(ValueError):
    '''A user-correctable upload validation failure.'''


@dataclass(frozen=True, slots=True)
class UploadRecord:
    role: str
    original_name: str
    safe_name: str
    extension: str
    mime_type: str
    size_bytes: int
    sha256: str
    temporary_path: str
    valid_docx: bool
    non_empty: bool
    validation_message: str
    uploaded_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> 'UploadRecord':
        return cls(**{name: value[name] for name in cls.__dataclass_fields__})


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def repository_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def default_draft_root() -> Path:
    return (Path(tempfile.gettempdir()) / DEFAULT_DRAFT_ROOT_NAME).resolve()


def _checked_uploads(draft_directory: str | Path) -> Path:
    raw_draft = Path(draft_directory).expanduser()
    draft = raw_draft.resolve()
    if raw_draft.is_symlink():
        raise ValueError('unsafe symbolic link for wizard draft')
    if _is_within(draft, repository_root()):
        raise ValueError('wizard upload storage must be outside the Git repository')
    raw = draft / 'uploads'
    if raw.is_symlink() or raw.resolve().parent != draft:
        raise ValueError('unsafe wizard uploads directory')
    return raw


def _scoped_record_path(record: UploadRecord, draft_directory: str | Path) -> Path:
    uploads = _checked_uploads(draft_directory)
    path = Path(record.temporary_path).expanduser()
    if (path.is_symlink() or path.resolve().parent != uploads
            or path.name != record.safe_name
            or not path.name.startswith(record.role + '-')):
        raise ValueError('saved upload is outside its wizard draft or has an invalid identity')
    return path.resolve()


def create_draft_directory(
    *, draft_root: str | Path | None = None, draft_id: str | None = None,
) -> tuple[str, Path]:
    base = Path(draft_root or default_draft_root()).expanduser().resolve()
    if _is_within(base, repository_root()):
        raise ValueError('wizard upload storage must be outside the Git repository')
    identifier = draft_id or uuid4().hex
    if not identifier or any(character not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_' for character in identifier):
        raise ValueError('wizard draft ID contains unsafe characters')
    raw = base / identifier
    directory = raw.resolve()
    if raw.is_symlink() or directory.parent != base:
        raise ValueError('wizard draft directory escaped its storage root')
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory.mkdir(exist_ok=True, mode=0o700)
    _checked_uploads(directory).mkdir(exist_ok=True, mode=0o700)
    return identifier, directory


def validate_docx_bytes(payload: bytes) -> tuple[bool, str]:
    if not payload:
        raise WizardUploadError('Return to Step 3 and upload a non-empty valid DOCX file.')
    try:
        with zipfile.ZipFile(BytesIO(payload)) as archive:
            members = archive.infolist()
            names = set(archive.namelist())
            if (len(members) > MAX_DOCX_MEMBERS or len(names) != len(members)
                    or sum(member.file_size for member in members) > MAX_DOCX_EXPANDED_BYTES):
                raise WizardUploadError('DOCX archive exceeds safe limits or contains duplicate entries.')
            missing = [name for name in DOCX_MEMBERS if name not in names]
            if missing:
                raise WizardUploadError(
                    'The selected file is not a valid DOCX: required document parts are missing.'
                )
            for name in DOCX_MEMBERS:
                if not archive.read(name):
                    raise WizardUploadError(
                        'The selected file is not a valid DOCX: a required document part is empty.'
                    )
            corrupt = archive.testzip()
            if corrupt is not None:
                raise WizardUploadError('The selected DOCX contains a damaged ZIP entry.')
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError) as exc:
        raise WizardUploadError('The selected file is not a structurally valid DOCX.') from exc
    return True, 'DOCX structure is valid.'


def _validate_payload(payload: bytes, extension: str) -> tuple[bool, str]:
    if not payload:
        raise WizardUploadError('The selected file is empty. Select a non-empty file.')
    if len(payload) > MAX_UPLOAD_BYTES:
        raise WizardUploadError('The selected file exceeds the upload size limit.')
    if extension == '.docx':
        return validate_docx_bytes(payload)
    if extension == '.json':
        try:
            value = json.loads(payload.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise WizardUploadError('The selected file is not readable JSON.') from exc
        if not isinstance(value, (dict, list)):
            raise WizardUploadError('The selected JSON must contain an object or list.')
        return False, 'JSON structure is valid.'
    raise WizardUploadError(f'Unsupported upload type: {extension or "unknown"}.')


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f'.{path.name}.', suffix='.tmp', dir=path.parent,
    )
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, path)
    except Exception:
        try:
            Path(temporary_name).unlink(missing_ok=True)
        finally:
            raise

def _sha256_path(path: Path) -> str:
    digest = sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def persist_upload(
    *, payload: bytes, original_name: str, mime_type: str | None, role: str,
    draft_directory: str | Path, existing_record: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    '''Validate and atomically save one upload, preserving a valid predecessor on failure.'''

    safe_original = safe_upload_name(original_name)
    extension = Path(safe_original).suffix.lower()
    if ROLE_EXTENSIONS.get(role) != extension:
        raise WizardUploadError('Unsupported file type or upload role.')
    valid_docx, message = _validate_payload(payload, extension)
    digest = sha256(payload).hexdigest()
    uploads = _checked_uploads(draft_directory)
    if existing_record is not None:
        existing = UploadRecord.from_dict(existing_record)
        if existing.role != role:
            raise WizardUploadError('Saved upload role does not match the requested role.')
        existing_path = _scoped_record_path(existing, draft_directory)
        if (existing.sha256 == digest and existing_path.is_file()
                and _sha256_path(existing_path) == digest):
            return existing.to_dict()

    uploads.mkdir(parents=True, exist_ok=True, mode=0o700)
    stem = Path(safe_original).stem[:80].strip(' ._-') or 'upload'
    immutable_name = f'{role}-{stem}-{digest[:12]}{extension}'
    raw_target = uploads / immutable_name
    target = raw_target.resolve()
    if raw_target.is_symlink() or target.parent != uploads:
        raise ValueError('uploaded filename escaped the wizard directory')
    if not target.exists() or _sha256_path(target) != digest:
        _atomic_write(target, payload)

    record = UploadRecord(
        role=role,
        original_name=original_name,
        safe_name=immutable_name,
        extension=extension,
        mime_type=mime_type or 'application/octet-stream',
        size_bytes=len(payload),
        sha256=digest,
        temporary_path=str(target),
        valid_docx=valid_docx,
        non_empty=True,
        validation_message=message,
        uploaded_at=utc_now(),
    )
    return record.to_dict()


def validate_record(
    record_value: Mapping[str, Any] | None, *, expected_role: str,
    draft_directory: str | Path | None = None,
) -> dict[str, Any]:
    result = {
        'role': expected_role,
        'record_present': False,
        'file_name': '',
        'size_bytes': 0,
        'non_empty': False,
        'valid_docx': False,
        'sha256': '',
        'temporary_file_exists': False,
        'hash_matches': False,
        'readable': False,
        'ready': False,
        'message': '',
    }
    if not record_value:
        result['message'] = (
            'Reviewer comments DOCX has not been saved.'
            if expected_role == REVIEWER_ROLE
            else 'Manuscript DOCX has not been saved.'
        )
        return result
    try:
        record = UploadRecord.from_dict(record_value)
    except (KeyError, TypeError, ValueError):
        result['message'] = 'The saved upload record is invalid; please select the file again.'
        return result
    result.update({
        'record_present': True,
        'file_name': record.original_name,
        'size_bytes': record.size_bytes,
        'non_empty': record.non_empty and record.size_bytes > 0,
        'valid_docx': record.valid_docx,
        'sha256': record.sha256,
    })
    if record.role != expected_role:
        result['message'] = f'The saved upload has the wrong role ({record.role}).'
        return result
    try:
        path = (Path(record.temporary_path) if draft_directory is None
                else _scoped_record_path(record, draft_directory))
        if (record.extension != ROLE_EXTENSIONS.get(expected_role)
                or path.suffix.lower() != record.extension or path.is_symlink()):
            raise ValueError('invalid saved upload type')
    except (ValueError, OSError, TypeError):
        result['message'] = 'The saved upload is outside its draft or has an invalid type.'
        return result
    if not path.is_file():
        result['message'] = 'The temporary upload is missing; please select the file again.'
        return result
    result['temporary_file_exists'] = True
    try:
        if path.stat().st_size > MAX_UPLOAD_BYTES:
            result['message'] = 'The saved upload exceeds the size limit.'
            return result
        payload = path.read_bytes()
        result['readable'] = True
    except OSError:
        result['message'] = 'The temporary upload is unreadable; please select the file again.'
        return result
    current_hash = sha256(payload).hexdigest()
    if current_hash != record.sha256:
        result['message'] = 'The uploaded file changed after validation and must be revalidated.'
        return result
    result['hash_matches'] = True
    try:
        valid_docx, _ = _validate_payload(payload, record.extension)
    except WizardUploadError as exc:
        result['message'] = str(exc)
        return result
    result['valid_docx'] = valid_docx
    result['non_empty'] = bool(payload)
    result['ready'] = all((
        result['non_empty'], (result['valid_docx'] or record.extension == '.json'),
        result['temporary_file_exists'],
        result['hash_matches'], result['readable'],
    ))
    result['message'] = 'Ready.' if result['ready'] else 'Return to Step 3 and upload a non-empty valid DOCX file.'
    return result


def remove_upload(
    record_value: Mapping[str, Any] | None, *, draft_directory: str | Path,
) -> None:
    if not record_value:
        return
    record = UploadRecord.from_dict(record_value)
    path = _scoped_record_path(record, draft_directory)
    path.unlink(missing_ok=True)


FORM_METADATA_KEYS = (
    'wiz_project_name', 'wiz_manuscript_id', 'wiz_title', 'wiz_journal',
    'wiz_round', 'wiz_reviewer_count', 'wiz_manuscript_language',
    'wiz_response_language', 'wiz_citation_style', 'wiz_result_status',
    'wiz_workspace', 'workspace_root',
)


def write_manifest(
    *, draft_id: str, draft_directory: str | Path,
    form_metadata: Mapping[str, Any], uploads: Mapping[str, Mapping[str, Any]],
    current_step: int, created_at: str | None = None,
    events: list[dict[str, Any]] | None = None,
) -> Path:
    directory = Path(draft_directory).expanduser().resolve()
    _checked_uploads(directory)
    if directory.name != draft_id:
        raise ValueError('wizard draft manifest location is invalid')
    manifest_path = directory / MANIFEST_NAME
    if manifest_path.is_symlink():
        raise ValueError('unsafe wizard draft manifest')
    prior_created = created_at
    if manifest_path.is_file() and prior_created is None:
        try:
            prior_created = json.loads(manifest_path.read_text(encoding='utf-8')).get('created_at')
        except (OSError, json.JSONDecodeError, AttributeError):
            prior_created = None
    payload = {
        'draft_id': draft_id,
        'draft_directory': str(directory),
        'form_metadata': {key: form_metadata[key] for key in FORM_METADATA_KEYS if key in form_metadata},
        'uploads': {role: dict(record) for role, record in uploads.items()},
        'current_step': max(1, min(5, int(current_step))),
        'created_at': prior_created or utc_now(),
        'modified_at': utc_now(),
        'events': list(events or []),
    }
    _atomic_write(
        manifest_path,
        (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + '\n').encode('utf-8'),
    )
    return manifest_path


def load_manifest(path: str | Path) -> dict[str, Any]:
    raw_path = Path(path).expanduser()
    if raw_path.is_symlink() or raw_path.parent.is_symlink():
        raise ValueError('unsafe wizard draft manifest')
    manifest_path = raw_path.resolve()
    _checked_uploads(manifest_path.parent)
    payload = json.loads(manifest_path.read_text(encoding='utf-8'))
    if not isinstance(payload, dict) or not payload.get('draft_id'):
        raise ValueError('wizard draft manifest is invalid')
    if (not isinstance(payload.get('form_metadata'), dict)
            or not isinstance(payload.get('uploads'), dict)
            or not isinstance(payload.get('events', []), list)
            or type(payload.get('current_step')) is not int
            or not 1 <= payload['current_step'] <= 5):
        raise ValueError('wizard draft manifest has invalid metadata or step')
    declared = Path(str(payload.get('draft_directory', ''))).expanduser().resolve()
    if declared != manifest_path.parent or str(payload['draft_id']) != declared.name:
        raise ValueError('wizard draft manifest location is invalid')
    return payload


def find_recoverable_drafts(
    draft_root: str | Path | None = None,
) -> list[dict[str, Any]]:
    root = Path(draft_root or default_draft_root()).expanduser().resolve()
    if not root.is_dir():
        return []
    candidates: list[dict[str, Any]] = []
    for manifest_path in root.glob(f'*/{MANIFEST_NAME}'):
        try:
            manifest = load_manifest(manifest_path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        uploads = manifest.get('uploads', {})
        if not isinstance(uploads, dict):
            continue
        metadata = manifest.get('form_metadata', {})
        if not uploads and not any(
            value for key, value in dict(metadata).items()
            if key not in {'workspace_root', 'wiz_workspace'}
        ):
            continue
        ready_uploads = {}
        for role, record in uploads.items():
            if role not in ROLE_EXTENSIONS or not isinstance(record, dict):
                continue
            try:
                if validate_record(record, expected_role=role,
                                   draft_directory=manifest_path.parent)['ready']:
                    ready_uploads[role] = record
            except (TypeError, ValueError, OSError):
                continue
        manifest['uploads'] = ready_uploads
        candidates.append(manifest)
    candidates.sort(key=lambda item: str(item.get('modified_at', '')), reverse=True)
    return candidates


def restore_manifest(
    manifest: Mapping[str, Any], state: MutableMapping[str, Any],
    *, role_record_keys: Mapping[str, str],
) -> None:
    directory = Path(str(manifest['draft_directory'])).expanduser()
    # Reopen the authoritative manifest; a recovery list may be stale.
    current = load_manifest(directory / MANIFEST_NAME)
    if current['draft_id'] != manifest['draft_id']:
        raise ValueError('wizard draft identity changed; select it again')
    ready = {}
    for role, record in current['uploads'].items():
        if role in ROLE_EXTENSIONS and role in role_record_keys and isinstance(record, dict):
            try:
                if validate_record(record, expected_role=role, draft_directory=directory)['ready']:
                    ready[role] = record
            except (TypeError, ValueError, OSError):
                continue
    # Replace the entire draft state, never merge it with an unrelated project.
    for key in FORM_METADATA_KEYS:
        if key != 'workspace_root':
            state.pop(key, None)
    for record_key in role_record_keys.values():
        for key in (record_key, f'{record_key}_error', f'{record_key}_replace_mode'):
            state.pop(key, None)
    state['new_project_draft_id'] = str(current['draft_id'])
    state['new_project_draft_directory'] = str(directory.resolve())
    step = current['current_step']
    state['wizard_step'] = min(step, 3) if not set(REQUIRED_ROLES) <= ready.keys() else step
    for key, value in current['form_metadata'].items():
        if key in FORM_METADATA_KEYS and key != 'workspace_root':
            state[key] = value
    for role, record in ready.items():
        state[role_record_keys[role]] = record
    state['new_project_wizard_events'] = list(current.get('events', []))


def clear_draft(*, draft_id: str, draft_directory: str | Path) -> None:
    raw = Path(draft_directory).expanduser()
    if raw.is_symlink():
        raise ValueError('refusing to clear a symbolic link')
    directory = raw.resolve()
    base = directory.parent
    if directory.name != draft_id or base == directory or not _is_within(directory, base):
        raise ValueError('refusing to clear an unverified wizard draft directory')
    if _is_within(directory, repository_root()):
        raise ValueError('refusing to clear a wizard draft inside the repository')
    if directory.is_dir():
        _checked_uploads(directory)
        manifest_path = directory / MANIFEST_NAME
        if not manifest_path.is_file():
            raise ValueError('refusing to clear a directory without a wizard manifest')
        # Never recursively delete an arbitrary directory based on a caller-supplied ID.
        # Remove only recorded, scoped files, then empty known draft directories.
        manifest = load_manifest(manifest_path)
        uploads = _checked_uploads(directory)
        # Validate all identities before deleting the first file.
        paths = [_scoped_record_path(UploadRecord.from_dict(record), directory)
                 for record in manifest.get('uploads', {}).values()]
        for path in paths:
            path.unlink(missing_ok=True)
        if uploads.is_dir() and not any(uploads.iterdir()):
            uploads.rmdir()
        if set(directory.iterdir()) == {manifest_path}:
            manifest_path.unlink()
            directory.rmdir()
