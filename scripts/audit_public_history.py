"""Offline public-history hygiene check. Never print matched secret content."""
from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import PurePosixPath

# Exact reviewed-inventory fixture identities. Changes require deliberate review.
SYNTHETIC_FIXTURES = {
    'tests/fixtures/synthetic_manuscript.docx': '099129e40c311449d8896db673968d6657fcfe3f',
    'tests/fixtures/synthetic_reviewer_comments.docx': 'a66863a631c13d5754c2a51bca09eadb3b1e81b4',
    'tests/fixtures/synthetic_scientific_audit_manuscript.docx': 'a8ec0508085d75aa1c504347dfe0e32ef12e584f',
}
# Explicitly approved illustrative UI concept; exact uploaded bytes only.
PUBLIC_DESIGN_ASSETS = {
    'docs/assets/ejris-studio-preview.webp': '11800ec5fed1044d6d6c69b5e541f6bc79751620',
}
PRIVATE_DIRS = {
    'workspace', 'workspaces', 'projects', 'private_data', 'manuscripts',
    'reviewer_files', 'experimental_results', 'author_information',
    'agent_runs', 'research_data', 'reviewer_comments', 'embeddings',
    'vector_db', 'secrets', 'credentials', 'outputs', 'artifacts',
    '.scholarly_revision', '.scholarly-revision-wizard', 'ui-screenshots',
}
PRIVATE_EXTENSIONS = {'.docx', '.xlsx', '.pdf', '.tex', '.pem', '.key',
                      '.db', '.sqlite', '.sqlite3', '.enl', '.enlx', '.ris', '.token'}
SIGNATURES = (
    re.compile(rb'gh[pousr]_[A-Za-z0-9]{30,}'),
    re.compile(rb'github_pat_[A-Za-z0-9_]{40,}'),
    re.compile(rb'sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{32,}'),
    re.compile(rb'AKIA[A-Z0-9]{16}'),
    re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----'),
)


def path_issue(path: str, oid: str) -> str | None:
    if path in PUBLIC_DESIGN_ASSETS:
        return None if PUBLIC_DESIGN_ASSETS[path] == oid else 'changed public design asset'
    if path in SYNTHETIC_FIXTURES:
        return None if SYNTHETIC_FIXTURES[path] == oid else 'changed synthetic fixture'
    parts = PurePosixPath(path).parts
    name = parts[-1].lower()
    if any(part.lower() in PRIVATE_DIRS for part in parts[:-1]):
        return 'private directory'
    if (PurePosixPath(name).suffix in PRIVATE_EXTENSIONS
            or name == '.env' or (name.startswith('.env.') and name != '.env.example')
            or name == 'openai_api_key.txt'):
        return 'restricted artifact'
    return None


def content_issue(data: bytes) -> str | None:
    # Windows-generated dependency lists may be UTF-16 with a BOM. Decode
    # strictly, then scan normalized text as well as the raw bytes.
    if any(pattern.search(data) for pattern in SIGNATURES):
        return 'credential-like signature'
    try:
        if data.startswith((b'\xff\xfe', b'\xfe\xff')):
            decoded = data.decode('utf-16')
        else:
            if b'\x00' in data:
                return 'unreviewed binary'
            decoded = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return 'unreviewed or invalid text encoding'
    if any(ord(ch) < 32 and ch not in '\t\r\n\f' for ch in decoded):
        return 'unreviewed binary or control characters'
    if any(pattern.search(decoded.encode('utf-8')) for pattern in SIGNATURES):
        return 'credential-like signature'
    return None


def git(*args: str) -> bytes:
    return subprocess.check_output(['git', *args])


def scan() -> tuple[int, int, list[str]]:
    commits = git('rev-list', '--all', 'HEAD').decode().splitlines()
    seen_paths: set[tuple[str, str]] = set()
    seen_blobs: set[str] = set()
    findings: list[str] = []
    for commit in commits:
        for record in git('ls-tree', '-r', '-z', commit).split(b'\x00'):
            if not record:
                continue
            meta, raw_path = record.split(b'\t', 1)
            mode, kind, oid = meta.decode().split()
            path = raw_path.decode('utf-8', errors='surrogateescape')
            identity = (path, oid)
            if identity in seen_paths:
                continue
            seen_paths.add(identity)
            # Do not expose a potentially sensitive path or matched text.
            path_hash = hashlib.sha256(raw_path).hexdigest()[:12]
            issue = path_issue(path, oid)
            if mode not in {'100644', '100755'} or kind != 'blob':
                issue = 'unexpected link or object'
            if issue:
                findings.append(f'{issue}: commit={commit[:12]} object={oid} path_hash={path_hash}')
                continue
            if path in SYNTHETIC_FIXTURES or path in PUBLIC_DESIGN_ASSETS or oid in seen_blobs:
                continue
            seen_blobs.add(oid)
            issue = content_issue(git('cat-file', 'blob', oid))
            if issue:
                findings.append(f'{issue}: commit={commit[:12]} object={oid} path_hash={path_hash}')
    return len(commits), len(seen_paths), findings


if __name__ == '__main__':
    commits, paths, findings = scan()
    print(f'Public history hygiene: {commits} commits; {paths} unique path/object pairs; {len(findings)} findings.')
    for finding in findings:
        print(finding)
    raise SystemExit(bool(findings))
