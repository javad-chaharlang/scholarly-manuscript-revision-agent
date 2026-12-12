from pathlib import Path

import pytest
from docx import Document
from openpyxl.workbook.workbook import Workbook

from phase7_helpers import make_ready_phase7_project
from scholarly_revision.models.project_state import ProjectState
from scholarly_revision.services.orchestrator_service import OrchestratorService
from scholarly_revision.services.project_state_service import ProjectStateService
from scholarly_revision.services.project_workspace import sha256_file
from scholarly_revision.services.gap_analysis_service import read_json
from scholarly_revision.services.response_verification_service import response_report_current


def test_post_docx_generation_workbook_interruption(tmp_path, monkeypatch):
    root = make_ready_phase7_project(tmp_path, stop_before_response_export=True)
    state = ProjectStateService(root)
    state.initialize(root.name, actor='Synthetic fixture')
    for target in (
        ProjectState.INTAKE_PENDING, ProjectState.GAP_ANALYSIS_PENDING,
        ProjectState.PLAN_APPROVAL, ProjectState.REVISION_DRAFTING,
        ProjectState.TEXT_APPROVAL, ProjectState.REVISION_APPLICATION,
        ProjectState.SCIENTIFIC_QA, ProjectState.RESPONSE_PREPARATION,
    ):
        state.transition(target, action='synthetic-state-setup', actor='Synthetic fixture')
    service = OrchestratorService(tmp_path)
    service.registry.register(root, ProjectState.RESPONSE_PREPARATION, project_id=root.name)
    workbook = root / 'outputs' / 'Revision_Master.xlsx'
    before = sha256_file(workbook)
    draft = root / 'working' / 'completed_response.json'
    letter = root / 'outputs' / 'Response_to_Reviewers.docx'
    def interrupt(self, target):
        Path(target).write_bytes(b'PK\x03\x04partial workbook')
        raise OSError('synthetic interruption during generation workbook update')
    with monkeypatch.context() as fault:
        fault.setattr(Workbook, 'save', interrupt)
        with pytest.raises(OSError, match='synthetic interruption'):
            service.generate_response(root, draft, actor='Synthetic fixture')
    assert Document(letter).paragraphs
    letter_before = sha256_file(letter)
    assert sha256_file(workbook) == before
    assert (root / 'audit' / 'response_generation_report.json').is_file()
    assert state.load().state is ProjectState.RESPONSE_PREPARATION
    assert not service.available_actions(root)['generate_response']
    assert service.available_actions(root)['verify_response']
    assert service.verify_response(root, actor='Synthetic fixture').passed
    assert sha256_file(letter) == letter_before
    assert state.load().state is ProjectState.VISUAL_QA
    assert 'RESPONSE_LETTER_GENERATED' not in state.timeline_path.read_text()
    assert response_report_current(root, read_json(root / 'audit' / 'response_verification_report.json'))
    assert not (root / 'audit' / 'manual_visual_qa_decisions.json').exists()
    assert not (root / 'audit' / 'final_release_approval.json').exists()
