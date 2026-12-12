"""Offline smoke of documented install artifacts; no checkout, AI, or real inputs."""
import argparse
from contextlib import nullcontext
import json
import os
import shutil
from hashlib import sha256
import socket
import subprocess
import sysconfig
import time
import sys
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from docx import Document

import scholarly_revision
from scholarly_revision.models.project_state import ProjectState
from scholarly_revision.services.orchestrator_service import NewProjectRequest, OrchestratorService
from scholarly_revision.services.project_state_service import ProjectStateService


def stop_smoke_studio(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == 'nt':
        # Clean up only the exact tree the smoke opened. Windows terminate()
        # targets the shim alone and can orphan its Streamlit child.
        taskkill = Path(os.environ['SystemRoot']) / 'System32' / 'taskkill.exe'
        result = subprocess.run(
            [str(taskkill), '/PID', str(proc.pid), '/T', '/F'],
            capture_output=True, text=True, timeout=10, check=False,
        )
        if result.returncode != 0 and proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)
            raise AssertionError('Windows smoke process tree could not be stopped')
        proc.wait(timeout=10)
        return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def smoke_studio(workspace: Path, *, browser: bool) -> None:
    command = shutil.which('ejris-studio', path=sysconfig.get_path('scripts'))
    assert command, 'installed ejris-studio console entrypoint is missing'
    with socket.socket() as reserved:
        reserved.bind(('127.0.0.1', 0))
        port = reserved.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    log = workspace.parent / 'studio.log'
    with log.open('w', encoding='utf-8') as output:
        proc = subprocess.Popen([command, '--headless', '--port', str(port)],
                                cwd=workspace.parent, stdout=output,
                                stderr=subprocess.STDOUT)
        try:
            for _ in range(120):
                if proc.poll() is not None:
                    raise AssertionError(log.read_text(encoding='utf-8'))
                try:
                    with urlopen(url + '/_stcore/health', timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.25)
            else:
                raise AssertionError('installed Studio did not start: ' + log.read_text(encoding='utf-8'))
            assert f'Local URL: http://localhost:{port}' in log.read_text(encoding='utf-8')
            if browser:
                smoke_browser(url, workspace, port)
        finally:
            stop_smoke_studio(proc)
        for _ in range(20):
            try:
                with socket.create_connection(('127.0.0.1', port), timeout=0.3):
                    pass
            except OSError:
                break
            time.sleep(0.10)
        else:
            raise AssertionError('installed Studio kept listening after stop')


def smoke_browser(url: str, workspace: Path, port: int) -> None:
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        chromium = pw.chromium.launch(headless=True)
        try:
            page = chromium.new_page()
            # Keep the anonymous rehearsal on loopback only.
            page.route('**/*', lambda route: (
                route.continue_() if route.request.url.startswith(f'http://127.0.0.1:{port}/')
                else route.abort()
            ))
            page.goto(url)
            field = page.get_by_test_id('stSidebar').get_by_role('textbox', name='Workspace root')
            field.fill(str(workspace), timeout=30000)
            field.press('Tab')
            expect(page.get_by_text('Anonymous fixture', exact=True).first).to_be_visible(timeout=30000)
            expect(page.get_by_test_id('stException')).to_have_count(0)
        finally:
            chromium.close()


def smoke_agent(project: Path) -> None:
    from hashlib import sha256
    from unittest.mock import patch

    from ejris.core import MockProvider
    from scholarly_revision.models.agent_run import AgentRunStatus
    from scholarly_revision.models.agent_task import AgentTaskType, TransmissionDecision
    from scholarly_revision.services.agent_task_service import AgentTaskService
    from scholarly_revision.services.agent_worker_service import AgentWorkerService
    from scholarly_revision.tools.prompt_package_builder import PROMPT_VERSION

    package_data = files('scholarly_revision').joinpath('agent_prompts')
    names = {path.name for path in package_data.iterdir() if path.is_file()}
    assert names == {f'{kind.value.lower()}-v{PROMPT_VERSION}.txt' for kind in AgentTaskType}
    service = AgentTaskService(project)
    actor = 'Synthetic Author'

    def queued(purpose, kind=AgentTaskType.GENERAL_RESEARCH_NOTE):
        task = service.create_task(task_type=kind,
                                   purpose=purpose, created_by=actor)
        service.prepare_context(task.task_id)
        service.transmission_decision(
            task.task_id, TransmissionDecision.APPROVE_TRANSMISSION, actor=actor,
        )
        return task, service.queue(task.task_id, actor=actor)

    task, run = queued('Anonymous wheel verification')
    output = {'notes': [{
        'record_id': 'SYN-WHEEL-NOTE', 'related_comment_ids': [],
        'analysis': 'No real evidence was supplied.', 'evidence_ids': [],
        'uncertainties': ['Synthetic test only.'],
    }]}
    provider = MockProvider(json.dumps(output))
    with patch('scholarly_revision.services.agent_worker_service.detect_codex_capabilities',
               side_effect=AssertionError('offline smoke must never discover Codex')):
        assert AgentWorkerService(project, provider=provider).run(task.task_id) == 0
    run_dir = service.registry.run_dir(run.run_id)
    receipt = json.loads((run_dir / 'provider_receipt.json').read_text(encoding='utf-8'))
    assert receipt['synthetic'] is True and receipt['external'] is False
    assert receipt['prompt_sha256'] == sha256((run_dir / 'prompt.txt').read_bytes()).hexdigest()
    saved = service.registry.load_run(run.run_id)
    assert provider.calls == 1 and saved.validation_passed is True
    assert saved.status is AgentRunStatus.AUTHOR_REVIEW and saved.author_decision is None

    invalid_task, invalid_run = queued(
        'Anonymous fail-closed worker verification', AgentTaskType.REFERENCE_NEED_ANALYSIS,
    )
    invalid_dir = service.registry.run_dir(invalid_run.run_id)
    with (invalid_dir / 'prompt.txt').open('a', encoding='utf-8') as stream:
        stream.write('Unapproved synthetic change.')
    # Launch the actual packaged background process with no provider on PATH.
    with patch.dict(os.environ, {'PATH': ''}):
        process_id = AgentWorkerService(project).start_background(invalid_task.task_id)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        saved = service.registry.load_run(invalid_run.run_id)
        if saved.status is AgentRunStatus.FAILED:
            break
        time.sleep(0.10)
    else:
        raise AssertionError(f'packaged worker {process_id} did not fail closed')
    assert saved.failure_code == 'SOURCE_HASH_MISMATCH'
    assert not (invalid_dir / 'provider_receipt.json').exists()


FIXTURE_ACTOR = 'Synthetic CI Fixture Actor (not a human sign-off)'
FIXTURE_RESPONSE = 'The synthetic change clarifies the terminology in the introduction.'


def assert_restricted(action, expected_state: str) -> None:
    try:
        action()
    except ValueError as exc:
        assert expected_state in str(exc), exc
    else:
        raise AssertionError(f'an unapproved action passed at {expected_state}')


def run_fresh_manuscript_gate(project: Path, service: OrchestratorService, source: Path) -> None:
    from scholarly_revision.services.comment_approval_service import review_record_fingerprint
    from scholarly_revision.services.config_loader import load_project_manifest
    from scholarly_revision.services.gap_analysis_service import read_json, write_json
    from scholarly_revision.tools.docx_clean_copy import validate_text_equivalence

    states = ProjectStateService(project)
    if states.load().state is ProjectState.INTAKE_REVIEW:
        service.complete_intake_review(project, actor=FIXTURE_ACTOR)
    assert states.load().state is ProjectState.GAP_ANALYSIS_PENDING
    manifest = load_project_manifest(project / 'config' / 'project_manifest.yaml')
    archived_source = project / 'input' / manifest.input_files.manuscript
    original_hash = sha256(source.read_bytes()).hexdigest()
    assert sha256(archived_source.read_bytes()).hexdigest() == original_hash

    prepared = service.prepare_gap_analysis(project, actor=FIXTURE_ACTOR)
    assert prepared.comment_count == 1
    working = project / 'working'
    template = read_json(working / 'gap_analysis_template.json')
    assessment, = template['assessments']
    comment_id = assessment['comment_id']
    assert 'Please clarify the terminology' in assessment['original_comment']
    structure = read_json(working / 'manuscript_structure.json')
    target, = [element for element in structure['elements']
               if 'We discuss an adaptive method.' in element.get('text', '')]
    assessment.update({
        'coverage_status': 'NOT_ADDRESSED',
        'interpretation': 'Synthetic reviewer asks for a terminology clarification only.',
        'target_sections': ['Introduction'], 'author_decision_required': True,
        'confidence': 0.8, 'manual_review_required': False,
        'action_proposals': [{
            'change_type': 'REWRITE', 'target_section': 'Introduction',
            'target_object': target['element_id'],
            'proposed_revision_summary': 'Explain the terminology without adding claims.',
            'rationale': 'Clarity-only change in a synthetic introduction.',
        }],
    })
    proposed = write_json(working / 'anonymous-proposed-analysis.json', template)
    assert service.import_gap_analysis(project, proposed, actor=FIXTURE_ACTOR).action_count == 1
    action, = read_json(working / 'revision_plan.json')['actions']
    assert states.load().state is ProjectState.PLAN_APPROVAL
    assert not service.available_actions(project)['prepare_revision_drafts']
    assert_restricted(lambda: service.prepare_revision_drafts(project, actor=FIXTURE_ACTOR),
                      'PLAN_APPROVAL')
    service.record_plan_decision(
        project, action_id=action['action_id'], decision='APPROVE',
        decision_maker=FIXTURE_ACTOR, actor=FIXTURE_ACTOR,
        author_note='Simulation only; no scientific or publication approval.',
    )
    assert states.load().state is ProjectState.REVISION_DRAFTING
    service.prepare_revision_drafts(project, actor=FIXTURE_ACTOR)
    draft_payload = read_json(working / 'revision_draft_template.json')
    row, = draft_payload['drafts']
    draft = row['draft']
    new_text = 'Here, adaptive method means a change in procedure. No new results are asserted.'
    draft.update({'proposed_text': new_text, 'draft_status': 'DRAFTED'})
    draft_file = write_json(working / 'anonymous-proposed-drafts.json', draft_payload)
    service.import_revision_drafts(project, draft_file, actor=FIXTURE_ACTOR)
    assert states.load().state is ProjectState.TEXT_APPROVAL
    assert not service.available_actions(project)['apply_revisions']
    service.record_text_decision(
        project, draft_id=draft['draft_id'], decision='APPROVE_TEXT',
        decision_maker=FIXTURE_ACTOR, actor=FIXTURE_ACTOR,
    )
    service.prepare_comment_approval(project, actor=FIXTURE_ACTOR)
    review, = read_json(working / 'comment_approval_working.json')['records']
    assert review['comment_id'] == comment_id
    assert not service.available_actions(project)['apply_revisions']
    assert_restricted(lambda: service.apply_revisions(project, actor=FIXTURE_ACTOR), 'TEXT_APPROVAL')
    service.record_comment_approval(
        project, comment_id=comment_id,
        proposed_response=FIXTURE_RESPONSE,
        decision='APPROVE_PACKAGE', decision_maker=FIXTURE_ACTOR, actor=FIXTURE_ACTOR,
        approved_draft_ids=[draft['draft_id']],
        expected_review_hash=review_record_fingerprint(review),
    )
    assert states.load().state is ProjectState.REVISION_APPLICATION
    assert service.apply_revisions(project, actor=FIXTURE_ACTOR).applied_change_count == 1
    assert states.load().state is ProjectState.SCIENTIFIC_QA
    assert sha256(archived_source.read_bytes()).hexdigest() == original_hash
    marked = project / 'outputs' / 'Revised_Manuscript_Highlighted.docx'
    clean = project / 'outputs' / 'Revised_Manuscript_Clean.docx'
    assert validate_text_equivalence(marked, clean)
    assert new_text in [paragraph.text for paragraph in Document(clean).paragraphs]
    assert not (project / 'audit' / 'final_release_approval.json').exists()


def run_fresh_response_gate(project: Path, service: OrchestratorService) -> None:
    from openpyxl import load_workbook
    from scholarly_revision.models.release import MANUAL_VISUAL_QA_ARTIFACTS
    from scholarly_revision.services.gap_analysis_service import read_json, write_json

    path = service.prepare_response(project, actor=FIXTURE_ACTOR)
    payload = read_json(path)
    entry, = payload['entries']
    assert entry['comment_id'] == 'R1-C01'
    assert entry['exact_comment'] == '1. Please clarify the terminology in the anonymous fixture.'
    assert entry['author_response'] == FIXTURE_RESPONSE
    action, = entry['approved_actions']
    change, = entry['applied_changes']
    assert entry['related_action_ids'] == [action['action_id']]
    assert entry['related_change_ids'] == [change['change_id']]
    assert entry['verified_locations']
    entry.update(changes_made=FIXTURE_RESPONSE, resolution='FULLY_ADDRESSED')
    completed = path.with_name('anonymous-completed-response.json')
    entry['author_response'] = 'Unapproved replacement must not survive.'
    write_json(completed, payload)
    assert_restricted(
        lambda: service.generate_response(project, completed, actor=FIXTURE_ACTOR),
        'response changed after researcher approval',
    )
    assert not (project / 'outputs' / 'Response_to_Reviewers.docx').exists()
    entry['author_response'] = FIXTURE_RESPONSE
    generated = service.generate_response(
        project, write_json(completed, payload), actor=FIXTURE_ACTOR
    )
    assert generated.response_letter_path.is_file()
    verified = service.verify_response(project, actor=FIXTURE_ACTOR)
    assert verified.passed and verified.verified_count == 1
    record, = verified.package.entries
    assert record.author_response == FIXTURE_RESPONSE and record.author_approved
    assert record.related_action_ids == [action['action_id']]
    assert record.related_change_ids == [change['change_id']]
    assert record.verified_locations == entry['verified_locations']

    workbook = load_workbook(project / 'outputs' / 'Revision_Master.xlsx', read_only=True)
    try:
        header, *rows = workbook['Response_Map'].values
        mapped, = [dict(zip(header, row)) for row in rows if row[header.index('Comment ID')]]
        assert mapped['Comment ID'] == record.comment_id
        assert mapped['Response Entry ID'] == record.response_entry_id
        assert mapped['Response Draft'] == FIXTURE_RESPONSE
        assert mapped['Change IDs'] == change['change_id']
        assert mapped['Verification Status'] == 'VERIFIED'
        assert mapped['Exact Comment Verified'] is True
        assert mapped['Author Approval'] is True
        approval, = read_json(project / 'working' / 'comment_approval_packet.json')['records']
        assert approval['decision_maker'] == FIXTURE_ACTOR
        assert approval['decision_timestamp']
        draft_id, = approval['approved_draft_ids']
        assert mapped['Preapplication Decision'] == approval['decision']
        assert mapped['Approved Draft IDs'] == draft_id
        assert mapped['Decision Maker'] is None
        assert mapped['Decision At'] is None
    finally:
        workbook.close()

    states = ProjectStateService(project)
    state = states.load()
    assert state.state is ProjectState.VISUAL_QA
    unsigned = read_json(service.prepare_visual_qa(project, actor=FIXTURE_ACTOR))
    artifacts = unsigned['decisions']
    assert tuple(item['artifact_name'] for item in artifacts) == MANUAL_VISUAL_QA_ARTIFACTS
    for item in artifacts:
        assert not item['decision'] and not item['decision_maker']
        assert item['opened_successfully'] is None
        assert item['artifact_sha256'] == sha256(
            (project / 'outputs' / item['artifact_name']).read_bytes()
        ).hexdigest()
    assert not service.available_actions(project)['final_release']
    assert_restricted(lambda: service.final_release(
        project, release_name='synthetic-forbidden', actor=FIXTURE_ACTOR,
        decision_maker=FIXTURE_ACTOR, confirmation=f'RELEASE {state.project_id}',
    ), 'VISUAL_QA')
    assert not (project / 'audit' / 'final_release_approval.json').exists()
    assert not (project / 'audit' / 'manual_visual_qa_decisions.json').exists()
    assert not (project / 'Submission_Package' / 'synthetic-forbidden').exists()


def add_bilingual_fixture(doc) -> None:
    """Add deliberate structural and directionality probes, not scientific claims."""
    from io import BytesIO

    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.shared import Inches, Pt
    from PIL import Image, ImageDraw

    normal = doc.styles['Normal']
    normal.font.name = 'Arial'
    normal.font.size = Pt(11)
    mixed = doc.add_paragraph()
    mixed.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    mixed._p.get_or_add_pPr().append(OxmlElement('w:bidi'))
    mixed.add_run('این بند نمونه برای آزمون چینش است؛ مقدار ').font.rtl = True
    mixed.add_run('Q = 2.5').font.rtl = False
    mixed.add_run(' و ارجاع ').font.rtl = True
    mixed.add_run('[1]').font.rtl = False
    mixed.add_run(' بدون ادعای پژوهشی آمده است.').font.rtl = True

    image = Image.new('RGB', (480, 128), '#ffffff')
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((24, 28, 180, 96), radius=12, fill='#dceef4', outline='#175267', width=3)
    draw.rounded_rectangle((300, 28, 456, 96), radius=12, fill='#dceef4', outline='#175267', width=3)
    draw.line((195, 62, 285, 62), fill='#175267', width=4)
    draw.polygon(((285, 62), (273, 54), (273, 70)), fill='#175267')
    draw.text((94, 55), 'A', fill='#173e4a')
    draw.text((370, 55), 'B', fill='#173e4a')
    stream = BytesIO()
    image.save(stream, format='PNG')
    stream.seek(0)
    doc.add_picture(stream, width=Inches(3.2))
    caption = doc.add_paragraph('Figure 1. Anonymous layout probe', style='Caption')
    caption.add_run(' (شکل نمونه)').font.rtl = True

    doc.add_paragraph('Table 1. Anonymous values', style='Caption')
    table = doc.add_table(rows=2, cols=2)
    table.style = 'Table Grid'
    table.cell(0, 0).text = 'Item / مورد'
    table.cell(0, 1).text = 'Value'
    table.cell(1, 0).text = 'A'
    table.cell(1, 1).text = '2.5'

    equation = OxmlElement('m:oMath')
    run = OxmlElement('m:r')
    text = OxmlElement('m:t')
    text.text = 'x + 1 = 2'
    run.append(text)
    equation.append(run)
    doc.add_paragraph('Equation 1. ')._p.append(equation)

    doc.add_page_break()
    doc.add_heading('References', level=1)
    doc.add_paragraph('[1] Anonymous layout reference for the fixture only.')


def verify_bilingual_fixture(source: Path, project: Path) -> None:
    """Compare every untouched OOXML block plus exact embedded figure bytes."""
    from zipfile import ZipFile

    from docx.oxml.ns import qn
    from lxml import etree

    def snapshot(path):
        with ZipFile(path) as archive:
            body = etree.fromstring(archive.read('word/document.xml')).find(qn('w:body'))
            figures = {name: sha256(archive.read(name)).hexdigest()
                       for name in archive.namelist() if name.startswith('word/media/')}
            relationships = archive.read('word/_rels/document.xml.rels')
        return body, figures, relationships

    def block(node):
        return (node.tag, tuple(sorted(node.attrib.items())), node.text,
                tuple(block(child) for child in node))

    before, figures, relationships = snapshot(source)
    assert len(figures) == 1
    assert [element.tag for element in before] == [
        qn(f'w:{name}') for name in ('p', 'p', 'p', 'p', 'p', 'p', 'tbl', 'p', 'p', 'p', 'p', 'sectPr')
    ]
    assert [node.text for node in before[2].iter(qn('w:t'))] == [
        'این بند نمونه برای آزمون چینش است؛ مقدار ', 'Q = 2.5', ' و ارجاع ', '[1]',
        ' بدون ادعای پژوهشی آمده است.',
    ]
    assert next(before[2].iter(qn('w:bidi')), None) is not None
    assert next(before[3].iter(qn('w:drawing')), None) is not None
    assert next(before[7].iter(qn('m:t'))).text == 'x + 1 = 2'
    assert next(before[8].iter(qn('w:br'))).get(qn('w:type')) == 'page'
    for name in ('Revised_Manuscript_Clean.docx', 'Revised_Manuscript_Highlighted.docx'):
        after, revised_figures, revised_relationships = snapshot(project / 'outputs' / name)
        assert revised_figures == figures
        assert revised_relationships == relationships
        assert len(after) == len(before)
        assert block(after[1]) != block(before[1])  # only approved prose block
        assert [block(item) for n, item in enumerate(after) if n != 1] == [
            block(item) for n, item in enumerate(before) if n != 1
        ]



def smoke_response_only_handoff(root: Path) -> None:
    """Exercise installed response-only outputs and an abrupt, native process restart."""
    from scholarly_revision.services.gap_analysis_service import read_json, write_json
    from scholarly_revision.services.response_only_application_service import INTENT_FILE, VERIFICATION_FILE

    manuscript = root / 'anonymous response source.docx'
    reviewer = root / 'anonymous reviewer.docx'
    quote = 'The tabulated scale uses arbitrary units.'
    question = 'Can you state the existing scale units in your response?'
    exact_response = 'Methods already states that the scale uses arbitrary units.\nواحدها قراردادی هستند.'
    doc = Document()
    doc.add_heading('Anonymous Response-Only Fixture', 0)
    doc.add_heading('Methods', 1)
    doc.add_paragraph(quote)
    doc.save(manuscript)
    original = manuscript.read_bytes()
    doc = Document()
    doc.add_heading('Reviewer 1', 1)
    doc.add_paragraph(f'Comment 1: {question}')
    doc.save(reviewer)
    workspace = root / 'workspace with spaces'
    service = OrchestratorService(workspace)
    state = service.create_project(NewProjectRequest(
        workspace_root=workspace, project_name='Anonymous Response Only Wheel',
        manuscript_id='SYN-WHEEL-RESPONSE-ONLY', manuscript_title='Anonymous fixture',
        journal='Synthetic Journal', revision_round=1, reviewer_count=1,
        manuscript_language='English', response_language='English', citation_style='numeric',
        result_status='NOT_APPLICABLE', reviewer_file=reviewer, manuscript_file=manuscript,
    ), actor=FIXTURE_ACTOR)
    project = Path(service.registry.get(state.project_id).project_root)
    template = read_json(service.prepare_gap_analysis(project, actor=FIXTURE_ACTOR).gap_analysis_template_path)
    assessment, = template['assessments']
    assert assessment['comment_id'] == 'R1-C01' and assessment['original_comment'] == question
    element = next(item for item in template['manuscript_structural_elements'] if item['text'] == quote)
    assessment.update(
        coverage_status='FULLY_ADDRESSED',
        interpretation='An exact reply can cite the original Methods paragraph without editing it.',
        manuscript_evidence=[{
            'evidence_id': 'ANONYMOUS-SMOKE-1', 'element_ids': [element['element_id']],
            'description': quote, 'status': 'VERIFIED', 'location': 'Methods', 'location_verified': True,
        }],
        author_decision_required=True, manual_review_required=False,
        verification_status='VERIFIED', target_sections=['Methods'],
        target_objects=[element['element_id']],
        action_proposals=[{
            'change_type': 'RESPONSE_ONLY', 'target_section': 'Methods',
            'proposed_revision_summary': 'Explain the existing units in the response.',
            'rationale': 'Methods already defines the units.',
        }],
    )
    analysis = write_json(project / 'working' / 'completed_anonymous_analysis.json', template)
    result = service.import_gap_analysis(project, analysis, actor=FIXTURE_ACTOR)
    action, = read_json(result.revision_plan_path)['actions']
    service.record_plan_decision(project, action_id=action['action_id'], decision='APPROVE',
                                 decision_maker=FIXTURE_ACTOR, actor=FIXTURE_ACTOR,
                                 author_note='Synthetic: existing Methods resolves the question.')
    service.prepare_response_only_review(project, actor=FIXTURE_ACTOR)
    candidate = service.prepare_response_only_exact_responses(
        project, responses={'R1-C01': exact_response}, actor=FIXTURE_ACTOR,
    )
    service.approve_response_only_exact_responses(
        project, reviewed_sha256=sha256(candidate.read_bytes()).hexdigest(), actor=FIXTURE_ACTOR,
        decision_maker=FIXTURE_ACTOR, rationale='Synthetic: exact supported reply reviewed.',
    )
    crash_code = """
import os, sys
from pathlib import Path
from scholarly_revision.services import response_only_application_service as application
from scholarly_revision.services.orchestrator_service import OrchestratorService
root, workspace, actor = sys.argv[1:]
publish = application._publish
def publish_then_exit(path, data):
    published = publish(path, data)
    if path.name == 'Revised_Manuscript_Highlighted.docx':
        os._exit(73)
    return published
application._publish = publish_then_exit
OrchestratorService(Path(workspace)).apply_response_only_outputs(Path(root), actor=actor)
"""
    crashed = subprocess.run([sys.executable, '-c', crash_code, str(project), str(workspace), FIXTURE_ACTOR],
                             capture_output=True, check=False, timeout=60)
    assert crashed.returncode == 73, crashed.stderr.decode(errors='replace')
    assert (project / INTENT_FILE).is_file()
    assert not (project / VERIFICATION_FILE).exists()
    assert (project / 'outputs' / 'Revised_Manuscript_Highlighted.docx').read_bytes() == original
    assert not (project / 'outputs' / 'Revised_Manuscript_Clean.docx').exists()
    service = OrchestratorService(workspace)
    assert service.resume(state.project_id).state is ProjectState.TEXT_APPROVAL
    output = read_json(service.apply_response_only_outputs(project, actor=FIXTURE_ACTOR))
    assert output['verified'] and output['applied_change_count'] == 0 and not output['final_release_approved']
    paths = output['artifact_sha256']
    docx_paths = [path for path in paths if path.endswith('.docx')]
    assert len(docx_paths) == 5
    assert all((project / path).read_bytes() == original for path in docx_paths)
    assert all(sha256((project / path).read_bytes()).hexdigest() == digest for path, digest in paths.items())
    assert (project / 'input' / manuscript.name).read_bytes() == manuscript.read_bytes() == original
    assert read_json(project / 'audit' / 'change_log.json')['changes'] == []

    qa = service.run_scientific_qa(project, actor=FIXTURE_ACTOR)
    assert qa.report.blocker_count == 0
    template_path = service.prepare_response(project, actor=FIXTURE_ACTOR)
    response = service.generate_response(project, template_path, actor=FIXTURE_ACTOR)
    entry, = response.package.entries
    assert entry.author_response == exact_response and entry.location_status.value == 'NOT_REQUIRED'
    assert not entry.related_change_ids and entry.changes_made == ''
    verified = service.verify_response(project, actor=FIXTURE_ACTOR)
    assert verified.passed and verified.verified_count == 1
    visual = read_json(service.prepare_visual_qa(project, actor=FIXTURE_ACTOR))
    assert len(visual['decisions']) == 5
    assert all(not d['decision'] and not d['decision_maker'] and d['opened_successfully'] is None
               and d['artifact_sha256'] == sha256(
                   (project / 'outputs' / d['artifact_name']).read_bytes()
               ).hexdigest() for d in visual['decisions'])
    assert service.resume(state.project_id).state is ProjectState.VISUAL_QA
    assert not service.available_actions(project)['final_release']
    assert not (project / 'audit' / 'manual_visual_qa_decisions.json').exists()
    assert not (project / 'audit' / 'final_release_approval.json').exists()
    assert not (project / 'Submission_Package').exists()

    def project_file_hashes() -> dict[Path, str]:
        return {path.relative_to(project): sha256(path.read_bytes()).hexdigest()
                for path in project.rglob('*') if path.is_file()}

    before = project_file_hashes()
    assert_restricted(lambda: service.final_release(
        project, release_name='synthetic-response-only-forbidden', actor=FIXTURE_ACTOR,
        decision_maker=FIXTURE_ACTOR, confirmation=f'RELEASE {state.project_id}',
    ), 'VISUAL_QA')
    assert project_file_hashes() == before
    assert not (project / 'Submission_Package').exists()
    assert service.resume(state.project_id).state is ProjectState.VISUAL_QA
    print('Installed response-only smoke: independent process exit and retry, five byte-identical DOCX copies, '
          'zero edits, exact bilingual response verified, five unsigned visual artifacts; '
          'W12 rejected while unsigned and project files unchanged; no release.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--browser', action='store_true', help='Also inspect the installed dashboard with Chromium.')
    modes.add_argument(
        '--visual-handoff', metavar='NEW_DIRECTORY', type=Path,
        help='Keep an anonymous unsigned Visual QA workspace; do not start Studio or any agent.',
    )
    modes.add_argument(
        '--response-only-handoff', metavar='NEW_DIRECTORY', type=Path,
        help='Test the installed response-only workflow and retain only an anonymous unsigned workspace.',
    )
    parser.add_argument('--bilingual', action='store_true',
                        help='Use the sibling English/Persian layout fixture with --visual-handoff.')
    args = parser.parse_args()
    if args.bilingual and args.visual_handoff is None:
        parser.error('--bilingual requires --visual-handoff')
    packaged = Path(scholarly_revision.__file__).resolve()
    assert packaged.is_relative_to(Path(sys.prefix).resolve()), packaged
    for name in ('skill_manifest.json', 'domain_packs.json'):
        assert files('scholarly_revision').joinpath(name).is_file(), name
    if args.response_only_handoff is not None:
        handoff = args.response_only_handoff.expanduser().absolute()
        try:
            handoff.mkdir(mode=0o700, exist_ok=False)
        except OSError as exc:
            parser.error(f'cannot create a new response-only handoff directory: {exc}')
        smoke_response_only_handoff(handoff)
        return
    if args.visual_handoff is None:
        directory = TemporaryDirectory(prefix='ejris-wheel-smoke-')
    else:
        handoff = args.visual_handoff.expanduser().absolute()
        try:
            handoff.mkdir(mode=0o700, exist_ok=False)
        except OSError as exc:
            parser.error(f'cannot create a new visual handoff directory: {exc}')
        directory = nullcontext(handoff)
    with directory as temporary:
        root = Path(temporary)
        manuscript = root / 'anonymous.docx'
        doc = Document()
        doc.add_heading('Introduction', level=1)
        doc.add_paragraph('We discuss an adaptive method. No new results are asserted.')
        if args.bilingual:
            add_bilingual_fixture(doc)
        doc.save(manuscript)
        review = root / 'review.docx'
        doc = Document()
        doc.add_heading('Reviewer 1', level=1)
        doc.add_paragraph('1. Please clarify the terminology in the anonymous fixture.')
        doc.save(review)
        workspace = root / 'workspace'
        service = OrchestratorService(workspace)
        created = service.create_project(
            NewProjectRequest(
                workspace_root=workspace,
                project_name='Wheel Smoke Bilingual' if args.bilingual else 'Wheel Smoke',
                manuscript_id='SYN-WHEEL-FA-EN' if args.bilingual else 'SYN-WHEEL',
                manuscript_title='Anonymous fixture', journal='Synthetic Journal',
                revision_round=1, reviewer_count=1, manuscript_language='English',
                response_language='English', citation_style='numeric',
                result_status='NOT_APPLICABLE', reviewer_file=review, manuscript_file=manuscript,
            ),
            actor=FIXTURE_ACTOR,
        )
        project = Path(service.registry.get(created.project_id).project_root)
        run_fresh_manuscript_gate(project, service, manuscript)
        result = service.run_scientific_qa(project, actor=FIXTURE_ACTOR)
        assert ProjectStateService(project).load().state is ProjectState.RESPONSE_PREPARATION
        assert not service.available_actions(project)['final_release']
        assert (project / 'audit' / 'scientific_qa_report.json').is_file()
        assert (project / 'outputs' / 'Scientific_QA_Report.xlsx').is_file()
        assert any(
            issue.category == 'TERMINOLOGY' and any('adaptive method' in evidence for evidence in issue.evidence)
            for issue in result.report.issues
        )
        run_fresh_response_gate(project, service)
        if args.bilingual:
            verify_bilingual_fixture(manuscript, project)
            print('Bilingual OOXML check: only approved prose changed; all other blocks and figure bytes match.')
        if args.visual_handoff is not None:
            print(f'Anonymous workspace for local Visual QA: {workspace}')
            print(f'Five unsigned review artifacts: {project / "outputs"}')
            print('Synthetic rehearsal only. No visual or release approval was recorded.')
            return
        smoke_agent(project)
        smoke_studio(workspace, browser=args.browser)
    print('Installed EJRIS wheel: local synthetic intake, fresh synthetic plan/text/package decisions, verified revision, configured QA, verified response and blocked release, governed offline agent checks, and Studio launch/stop passed.')


if __name__ == '__main__':
    main()
