from pathlib import Path

from docx import Document
from docx.enum.text import WD_COLOR_INDEX

from scholarly_revision.tools.docx_clean_copy import (
    create_clean_copy,
    validate_text_equivalence,
    validate_package_equivalence,
)
from scholarly_revision.tools.docx_highlight_manager import apply_revision_highlight


def test_removes_only_system_highlights_and_preserves_author_highlight(tmp_path: Path) -> None:
    highlighted = tmp_path / 'highlighted.docx'
    clean = tmp_path / 'clean.docx'
    document = Document()
    paragraph = document.add_paragraph()
    author = paragraph.add_run('Author highlight. ')
    author.font.highlight_color = WD_COLOR_INDEX.YELLOW
    system = paragraph.add_run('System highlight.')
    apply_revision_highlight(system, 'VIOLET', change_id='CHG-0001')
    document.save(highlighted)
    _, removed = create_clean_copy(highlighted, clean)
    assert removed == 1
    assert validate_text_equivalence(highlighted, clean)
    runs = Document(clean).paragraphs[0].runs
    assert runs[0].font.highlight_color == WD_COLOR_INDEX.YELLOW
    assert runs[1].font.highlight_color is None


def test_clean_restores_direct_author_highlight_on_marked_run(tmp_path: Path) -> None:
    document = Document()
    run = document.add_paragraph().add_run('Synthetic author text')
    run.bold = True
    run.font.highlight_color = WD_COLOR_INDEX.PINK
    apply_revision_highlight(run, 'YELLOW', change_id='CHG-0001')
    marked, clean = tmp_path / 'marked.docx', tmp_path / 'clean.docx'
    document.save(marked)
    create_clean_copy(marked, clean)
    restored = Document(clean).paragraphs[0].runs[0]
    assert restored.bold is True
    assert restored.font.highlight_color == WD_COLOR_INDEX.PINK
    assert validate_package_equivalence(marked, clean)


def test_clean_preserves_equations_headers_and_all_package_parts(tmp_path: Path) -> None:
    from docx.oxml import OxmlElement
    from zipfile import ZipFile
    document = Document()
    p = document.add_paragraph()
    apply_revision_highlight(p.add_run('Synthetic text'), 'YELLOW', change_id='CHG-0001')
    math = OxmlElement('m:oMath')
    run = OxmlElement('m:r')
    equation_text = OxmlElement('m:t')
    equation_text.text = 'x+y'
    run.append(equation_text)
    math.append(run)
    document.add_paragraph()._p.append(math)
    document.sections[0].header.paragraphs[0].text = 'Synthetic header'
    marked, clean = tmp_path / 'marked.docx', tmp_path / 'clean.docx'
    document.save(marked)
    create_clean_copy(marked, clean)
    assert validate_package_equivalence(marked, clean)
    with ZipFile(marked) as a, ZipFile(clean) as b:
        assert set(a.namelist()) == set(b.namelist())
        assert all(a.read(name) == b.read(name) for name in a.namelist() if name != 'word/document.xml')
        assert b'x+y' in b.read('word/document.xml')
    changed = Document(clean)
    changed.sections[0].header.paragraphs[0].text = 'Changed synthetic header'
    changed.save(clean)
    assert validate_text_equivalence(marked, clean)
    assert not validate_package_equivalence(marked, clean)


def test_clean_refuses_overwrite(tmp_path: Path) -> None:
    import pytest
    marked, clean = tmp_path / 'marked.docx', tmp_path / 'clean.docx'
    Document().save(marked)
    clean.write_bytes(b'preserve existing file')
    with pytest.raises(FileExistsError):
        create_clean_copy(marked, clean)
    assert clean.read_bytes() == b'preserve existing file'
