from pathlib import Path

from docx import Document

from scholarly_revision.models.response_package import ResponsePackage
from scholarly_revision.tools.response_docx_builder import build_response_docx


def test_response_docx_generation_is_editable_and_preserves_comment(tmp_path: Path) -> None:
    payload = {
        'generated_at': '2030-01-01T00:00:00Z',
        'manuscript_title': 'Anonymous', 'manuscript_id': 'SYN',
        'journal': 'Synthetic', 'revision_round': 1,
        'cover_letter': {'body_paragraphs': ['Verified metadata only.']},
        'sections': [{
            'section_id': 'R1', 'title': 'Reviewer 1',
            'reviewer_source': 'REVIEWER', 'reviewer_number': 1,
            'entries': [{
                'response_entry_id': 'RESP-0001', 'reviewer_source': 'REVIEWER',
                'reviewer_number': 1, 'comment_id': 'R1-C01',
                'sequence_number': 1, 'exact_comment': 'Exact synthetic comment.',
                'author_response': 'Direct response.', 'highlight': 'YELLOW',
                'response_status': 'APPROVED', 'location_status': 'NOT_REQUIRED',
                'evidence_status': 'NOT_REQUIRED', 'author_approved': True,
                'resolution': 'NOT_APPLICABLE'
            }]
        }], 'closing_statement': 'Closing.'
    }
    path = build_response_docx(ResponsePackage.model_validate(payload), tmp_path / 'response.docx')
    document = Document(path)
    assert document.paragraphs[0].text == 'Response to the Editor and Reviewers'
    assert sum('Exact synthetic comment.' in cell.text
               for table in document.tables for row in table.rows for cell in row.cells) == 1


def _unsigned_response_fixture() -> ResponsePackage:
    return ResponsePackage.model_validate({
        'generated_at': '2030-01-01T00:00:00Z',
        'manuscript_title': 'Anonymous export fixture', 'manuscript_id': 'SYN-W09',
        'journal': 'Synthetic journal', 'revision_round': 1,
        'cover_letter': {'body_paragraphs': ['Draft only; no approval.']},
        'closing_statement': 'Closing.',
    })


def test_interrupted_docx_write_leaves_no_final_file_and_retry_succeeds(tmp_path, monkeypatch):
    from docx.document import Document as WordDocument
    import pytest

    outgoing = tmp_path / 'Response_to_Reviewers.docx'
    drafted = _unsigned_response_fixture()

    def interrupt(self, target):
        if hasattr(target, 'write'):
            target.write(b'PK\x03\x04partial')
        else:
            Path(target).write_bytes(b'PK\x03\x04partial')
        raise OSError('synthetic interruption during serialization')

    with monkeypatch.context() as fault:
        fault.setattr(WordDocument, 'save', interrupt)
        with pytest.raises(OSError, match='synthetic interruption'):
            build_response_docx(drafted, outgoing)
    assert not outgoing.exists()
    assert list(tmp_path.iterdir()) == []
    assert build_response_docx(drafted, outgoing) == outgoing
    assert Document(outgoing).paragraphs[0].text == 'Response to the Editor and Reviewers'


def test_response_export_does_not_replace_file_created_at_publication(tmp_path, monkeypatch):
    import pytest
    from scholarly_revision.tools import response_docx_builder as builder

    outgoing = tmp_path / 'Response_to_Reviewers.docx'
    real_link = builder.os.link

    def occupied(staged, target):
        assert Document(staged).paragraphs[0].text == 'Response to the Editor and Reviewers'
        target.write_bytes(b'other writer')
        real_link(staged, target)

    monkeypatch.setattr(builder.os, 'link', occupied)
    with pytest.raises(FileExistsError):
        build_response_docx(_unsigned_response_fixture(), outgoing)
    assert outgoing.read_bytes() == b'other writer'
    assert list(tmp_path.iterdir()) == [outgoing]
