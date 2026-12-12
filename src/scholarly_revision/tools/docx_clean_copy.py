'''Create clean copies with package-level preservation of unrelated DOCX parts.'''

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from lxml import etree

from scholarly_revision.tools.docx_highlight_manager import remove_revision_highlights
from scholarly_revision.tools.docx_reader import read_docx


def document_text_signature(path: str | Path) -> tuple[str, ...]:
    return tuple(record.text for record in read_docx(path))


def validate_text_equivalence(first: str | Path, second: str | Path) -> bool:
    return document_text_signature(first) == document_text_signature(second)


def _expected_clean_document(path: Path) -> tuple[str, bytes, int]:
    document = Document(path)
    removed = remove_revision_highlights(document)
    return str(document.part.partname).lstrip('/'), document.part.blob, removed


def _unique_members(archive: ZipFile) -> set[str]:
    names = archive.namelist()
    if len(names) != len(set(names)):
        raise ValueError('duplicate DOCX package members')
    return set(names)


def _canonical_xml(payload: bytes) -> bytes:
    parser = etree.XMLParser(resolve_entities=False, no_network=True,
                             load_dtd=False, remove_blank_text=False)
    root = etree.fromstring(payload, parser=parser)
    if root.getroottree().docinfo.doctype:
        raise ValueError('unexpected DTD in DOCX document part')
    return etree.tostring(root, method='c14n', with_comments=True)


def validate_package_equivalence(highlighted: str | Path, clean: str | Path) -> bool:
    """Compare every package member against the exact permitted clean transform.

    Outside the main document part, content bytes must remain identical.
    Within the main part, the only permitted XML changes are removal of system
    markings and restoration of their recorded original run style/highlight.
    This conservative check intentionally rejects independent reserialization of
    unrelated parts; it does not substitute for visual QA.
    """
    part, expected, _ = _expected_clean_document(Path(highlighted))
    with ZipFile(highlighted) as source, ZipFile(clean) as candidate:
        names = _unique_members(source)
        if names != _unique_members(candidate) or part not in names:
            return False
        for name in names:
            if name == part:
                if _canonical_xml(expected) != _canonical_xml(candidate.read(name)):
                    return False
            elif source.read(name) != candidate.read(name):
                return False
    return True


def create_clean_copy(
    highlighted_path: str | Path,
    clean_path: str | Path,
) -> tuple[Path, int]:
    source = Path(highlighted_path).expanduser().resolve()
    raw_destination = Path(clean_path).expanduser()
    destination = raw_destination.resolve()
    if source == destination:
        raise ValueError('clean copy destination must differ from highlighted source')
    if raw_destination.is_symlink() or destination.exists():
        raise FileExistsError('clean copy destination already exists or is a symbolic link')
    part, expected, removed = _expected_clean_document(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, filename = tempfile.mkstemp(suffix='.docx', dir=destination.parent)
    os.close(fd)
    temporary = Path(filename)
    try:
        # Keep every original OPC member, relationship, image and embedded object.
        with ZipFile(source) as original, ZipFile(temporary, 'w') as staged:
            if part not in _unique_members(original):
                raise ValueError('main document part missing from DOCX package')
            staged.comment = original.comment
            for member in original.infolist():
                staged.writestr(member, expected if member.filename == part else original.read(member.filename))
        if not validate_text_equivalence(source, temporary):
            raise ValueError('highlighted and clean manuscript text is not equivalent')
        if not validate_package_equivalence(source, temporary):
            raise ValueError('highlighted and clean DOCX packages differ beyond permitted markings')
        # Publish only the validated complete file; never overwrite a prior version.
        os.link(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination, removed
