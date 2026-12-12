"""Explicit, project-local research memory. Notes are not scientific evidence."""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterator


MEMORY_KINDS = ('GENERAL_NOTE', 'PREFERENCE', 'METHOD_NOTE', 'WORKFLOW_LESSON', 'TERMINOLOGY')
DATABASE_NAME = 'research_memory.sqlite3'
MEMORY_CONTEXT_KEY = 'ejris_project_memory'
MAX_CONTEXT_NOTES = 3
MAX_CONTEXT_CHARACTERS = 12000


class MemoryConflict(ValueError):
    """The selected record was edited or deleted since it was reviewed."""


def _text(value: str, label: str, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or '\x00' in value:
        raise ValueError(f'{label} must contain 1–{maximum} characters and no NUL')
    return value.strip()


def _fields(kind: str, title: str, body: str, actor: str) -> tuple[str, str, str, str]:
    if kind not in MEMORY_KINDS:
        raise ValueError('unsupported research memory kind')
    return kind, _text(title, 'title', 200), _text(body, 'note', 20000), _text(actor, 'decision maker', 200)


def _identity(memory_id: str, version: int) -> None:
    if (not isinstance(memory_id, str) or len(memory_id) != 36
            or not memory_id.startswith('MEM-')
            or any(ch not in '0123456789abcdef' for ch in memory_id[4:])):
        raise ValueError('invalid memory identity')
    if type(version) is not int or version < 1:
        raise ValueError('invalid memory revision')


class ProjectMemoryStore:
    """No provider access, cross-project retrieval, or automatic ingestion."""

    def __init__(self, project_root: str | Path):
        candidate = Path(project_root).expanduser()
        if candidate.is_symlink():
            raise ValueError('memory project root must not be a symbolic link')
        self.root = candidate.resolve()
        repository = Path(__file__).resolve().parents[3]
        if self.root.is_relative_to(repository):
            raise ValueError('memory must be outside the source repository')
        self.directory = self.root / 'working'
        self.path = self.directory / DATABASE_NAME
        self._check_path()

    def _check_path(self) -> None:
        if self.directory.is_symlink() or not self.directory.is_dir():
            raise ValueError('memory requires an existing project working directory')
        for path in (self.path, *(self.directory / (DATABASE_NAME + suffix)
                                  for suffix in ('-journal', '-wal', '-shm'))):
            if (path.is_symlink() or not path.resolve().is_relative_to(self.root)
                    or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1))):
                raise ValueError('memory database or sidecar is not a private regular file')

    @contextmanager
    def _connect(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        self._check_path()
        if write and not self.path.exists():
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(fd)
        self._check_path()
        mode = 'rw' if write else 'ro'
        with closing(sqlite3.connect(self.path.as_uri() + '?mode=' + mode, uri=True, timeout=5)) as connection:
            connection.row_factory = sqlite3.Row
            with connection:
                if write:
                    connection.execute('PRAGMA secure_delete = ON')
                    connection.execute('''CREATE TABLE IF NOT EXISTS memory (
                        memory_id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL,
                        body TEXT NOT NULL, created_by TEXT NOT NULL, updated_by TEXT NOT NULL,
                        created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                        version INTEGER NOT NULL CHECK(version >= 1)
                    )''')
                yield connection

    def records(self, *, query: str = '', kind: str | None = None) -> list[dict]:
        self._check_path()
        if kind is not None and kind not in MEMORY_KINDS:
            raise ValueError('unsupported research memory kind')
        if not self.path.exists():
            return []
        with self._connect() as connection:
            rows = [dict(row) for row in connection.execute(
                'SELECT * FROM memory ORDER BY updated_at DESC, memory_id')]
        term = query.strip().casefold()
        return [row for row in rows if (kind is None or row['kind'] == kind)
                and (not term or term in ' '.join((row['memory_id'], row['title'], row['body'])).casefold())]

    def selected_records(self, revisions: dict[str, int]) -> list[dict]:
        """Resolve only explicitly requested revisions in one read snapshot."""
        if not isinstance(revisions, dict) or len(revisions) > MAX_CONTEXT_NOTES:
            raise ValueError('select at most three project memory revisions')
        for identity, version in revisions.items():
            _identity(identity, version)
        if not revisions:
            return []
        self._check_path()
        if not self.path.exists():
            raise MemoryConflict('selected project memory no longer exists')
        placeholders = ','.join('?' for _ in revisions)
        try:
            with self._connect() as connection:
                rows = [dict(row) for row in connection.execute(
                    'SELECT memory_id, version, kind, title, body FROM memory '
                    + f'WHERE memory_id IN ({placeholders}) ORDER BY memory_id',
                    tuple(sorted(revisions)))]
        except sqlite3.Error as exc:
            raise ValueError('selected project memory is unreadable') from exc
        if {row['memory_id']: row['version'] for row in rows} != revisions:
            raise MemoryConflict('selected project memory changed or is missing; select current revisions')
        if sum(len(row['title']) + len(row['body']) for row in rows) > MAX_CONTEXT_CHARACTERS:
            raise ValueError('selected project memory exceeds the 12000-character limit')
        return rows

    def create(self, *, kind: str, title: str, body: str, actor: str) -> str:
        kind, title, body, actor = _fields(kind, title, body, actor)
        identity = 'MEM-' + uuid.uuid4().hex
        now = datetime.now(UTC).isoformat()
        with self._connect(write=True) as connection:
            connection.execute('INSERT INTO memory VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                               (identity, kind, title, body, actor, actor, now, now, 1))
        return identity

    def update(self, memory_id: str, *, expected_version: int, kind: str,
               title: str, body: str, actor: str) -> None:
        _identity(memory_id, expected_version)
        kind, title, body, actor = _fields(kind, title, body, actor)
        if not self.path.exists():
            raise MemoryConflict('memory record no longer exists')
        with self._connect(write=True) as connection:
            cursor = connection.execute(
                'UPDATE memory SET kind=?, title=?, body=?, updated_by=?, updated_at=?, version=version+1 '
                'WHERE memory_id=? AND version=?',
                (kind, title, body, actor, datetime.now(UTC).isoformat(), memory_id, expected_version))
            if cursor.rowcount != 1:
                raise MemoryConflict('memory changed; reload and review the current revision')

    def delete(self, memory_id: str, *, expected_version: int, actor: str) -> None:
        _identity(memory_id, expected_version)
        _text(actor, 'decision maker', 200)
        if not self.path.exists():
            raise MemoryConflict('memory record no longer exists')
        with self._connect(write=True) as connection:
            cursor = connection.execute('DELETE FROM memory WHERE memory_id=? AND version=?',
                                        (memory_id, expected_version))
            if cursor.rowcount != 1:
                raise MemoryConflict('memory changed; reload and review the current revision')

    def export_json(self) -> bytes:
        return (json.dumps({'schema_version': 1, 'scope': 'PROJECT', 'scientific_evidence': False,
                            'records': self.records()}, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
