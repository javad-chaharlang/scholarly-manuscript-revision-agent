"""Exercise the actual multipage browser rerun, not an AppTest substitute."""
from __future__ import annotations

import re
import json
from contextlib import contextmanager
from hashlib import sha256
from zipfile import ZipFile
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

import pytest
from playwright.sync_api import expect, sync_playwright

from scholarly_revision.services.orchestrator_service import NewProjectRequest, OrchestratorService

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures'


@pytest.fixture
def studio(tmp_path):
    workspace = tmp_path / 'private-workspace'
    OrchestratorService(workspace).create_project(NewProjectRequest(
        workspace_root=workspace, project_name='Synthetic UI', manuscript_id='SYN-UI',
        manuscript_title='Anonymous synthetic manuscript', journal='Synthetic Journal',
        revision_round=1, reviewer_count=2, manuscript_language='English',
        response_language='English', citation_style='numeric', result_status='DRAFT',
        reviewer_file=FIXTURES / 'synthetic_reviewer_comments.docx',
        manuscript_file=FIXTURES / 'synthetic_manuscript.docx'), actor='Synthetic Author')
    with running_studio(tmp_path) as url:
        yield url, workspace


@contextmanager
def running_studio(runtime_path):
    runtime_path.mkdir(exist_ok=True)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    log_path = runtime_path / 'studio.log'
    wizard_temp = runtime_path / 'wizard-temp'
    wizard_temp.mkdir()
    env = {**os.environ, 'TMPDIR': str(wizard_temp), 'TEMP': str(wizard_temp), 'TMP': str(wizard_temp)}
    with log_path.open('w', encoding='utf-8') as log:
        proc = subprocess.Popen(
            [sys.executable, str(ROOT / 'scripts' / 'run_app.py'), '--headless', '--port', str(port)],
            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        started = False
        try:
            for _ in range(120):
                if proc.poll() is not None:
                    pytest.fail(log_path.read_text(encoding='utf-8'))
                try:
                    with urlopen(url + '/_stcore/health', timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.25)
            else:
                pytest.fail('Streamlit startup failed: ' + log_path.read_text(encoding='utf-8'))
            assert f'Local URL: http://localhost:{port}' in log_path.read_text(encoding='utf-8')
            started = True
            yield url
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            if started and os.name == 'posix':
                with pytest.raises(OSError):
                    urlopen(url + '/_stcore/health', timeout=1)


def test_browser_workspace_language_and_restart(studio):
    url, workspace = studio
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            for _ in range(2):
                context = browser.new_context()
                page = context.new_page()
                page.goto(url)
                sidebar = page.get_by_test_id('stSidebar')
                field = sidebar.get_by_role('textbox', name='Workspace root')
                expect(field).to_be_editable(timeout=30000)
                expect(page.locator('.ejris-kpi')).to_have_count(5)
                expect(page.locator('.ejris-stage')).to_have_count(11)
                expect(page.locator('.ejris-kpi-value').first).to_have_text('—')
                if os.environ.get('EJRIS_UI_SCREENSHOTS'):
                    folder = Path(os.environ['EJRIS_UI_SCREENSHOTS'])
                    folder.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(folder / 'dashboard-empty.png'), full_page=True, animations='disabled')
                field.fill(str(workspace))
                field.press('Tab')
                expect(field).to_have_value(str(workspace), timeout=30000)
                expect(sidebar.get_by_role('combobox')).to_be_visible(timeout=30000)
                expect(page.get_by_text('Anonymous synthetic manuscript', exact=True).first).to_be_visible(timeout=30000)
                expect(page.get_by_text('SYN-UI', exact=False).first).to_be_visible()
                expect(page.locator('.ejris-stage[aria-current="step"]')).to_have_count(1)
                expect(page.locator('.ejris-kpi-value').first).not_to_have_text('—')
                expect(page.get_by_role('button', name=re.compile('Resume')).first).to_be_visible()
                expect(sidebar.get_by_text('Project context', exact=False).first).to_be_visible()
                if os.environ.get('EJRIS_UI_SCREENSHOTS'):
                    folder = Path(os.environ['EJRIS_UI_SCREENSHOTS'])
                    folder.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(folder / 'dashboard-en.png'), full_page=True, animations='disabled')
                sidebar.get_by_role('radio', name='فارسی').click()
                expect(page.get_by_text('استودیوی بازنگری علمی', exact=False).first).to_be_visible(timeout=30000)
                expect(page.get_by_text('Anonymous synthetic manuscript', exact=True).first).to_be_visible()
                expect(page.get_by_test_id('stException')).to_have_count(0)
                if os.environ.get('EJRIS_UI_SCREENSHOTS'):
                    page.screenshot(path=str(folder / 'dashboard-fa.png'), full_page=True, animations='disabled')
                sidebar.get_by_role('radio', name='English').click()
                expect(sidebar.get_by_text('Scholarly Revision Studio', exact=False).first).to_be_visible(timeout=30000)
                field.fill('')
                field.press('Tab')
                expect(page.get_by_role('button', name=re.compile('Create New Project')).first).to_be_visible(timeout=30000)
                context.close()
        finally:
            browser.close()


def test_browser_modern_wizard_required_inputs(studio):
    url, _ = studio
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 1000})
            page.goto(url)
            page.get_by_role('button', name='Create New Project', exact=True).click(timeout=30000)
            expect(page.locator('.ejris-wizard-stage')).to_have_count(5)
            expect(page.get_by_role('button', name='Continue', exact=True)).to_be_disabled()
            for label, value in [('Project name', 'Synthetic wizard'),
                                 ('Manuscript ID', 'SYN-WIZ'),
                                 ('Manuscript title', 'Anonymous manuscript'),
                                 ('Journal', 'Synthetic journal')]:
                field = page.get_by_role('textbox', name=label, exact=True)
                field.fill(value)
                field.press('Tab')
            next_button = page.locator('.st-key-wizard_next_1 button:enabled').and_(
                page.get_by_role('button', name='Continue', exact=True))
            expect(next_button).to_have_count(1, timeout=30000)
            if os.environ.get('EJRIS_UI_SCREENSHOTS'):
                folder = Path(os.environ['EJRIS_UI_SCREENSHOTS'])
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(folder / 'wizard-identity.png'), full_page=True)
            next_button.click()
            expect(page.locator('.ejris-wizard-stage[aria-current="step"]')).to_contain_text('Languages and standards')
            next_button = page.locator('.st-key-wizard_next_2 button:enabled').and_(
                page.get_by_role('button', name='Continue', exact=True))
            expect(next_button).to_have_count(1)
            next_button.click()
            expect(page.locator('.ejris-wizard-stage[aria-current="step"]')).to_contain_text('Required inputs')
            next_button = page.locator('.st-key-wizard_next_3 button').and_(
                page.get_by_role('button', name='Continue', exact=True))
            enabled = next_button.and_(page.locator('button:enabled'))
            disabled = next_button.and_(page.locator('button:disabled'))
            expect(disabled).to_have_count(1)
            expect(enabled).to_have_count(0)
            expect(page.locator('input[type=file]')).to_have_count(2)
            page.locator('input[type=file]').nth(0).set_input_files(str(FIXTURES / 'synthetic_reviewer_comments.docx'))
            expect(page.get_by_text('Filename: synthetic_reviewer_comments.docx', exact=True)).to_be_visible(timeout=30000)
            expect(disabled).to_have_count(1)
            expect(enabled).to_have_count(0)
            page.locator('input[type=file]').nth(1).set_input_files(str(FIXTURES / 'synthetic_manuscript.docx'))
            expect(page.get_by_text('Filename: synthetic_manuscript.docx', exact=True)).to_be_visible(timeout=30000)
            # Match the enabled button for this stage, not a transient disabled
            # copy retained during Streamlit's upload rerun.
            expect(enabled).to_have_count(1, timeout=30000)
            expect(disabled).to_have_count(0, timeout=30000)
            if os.environ.get('EJRIS_UI_SCREENSHOTS'):
                page.screenshot(path=str(folder / 'wizard-inputs.png'), full_page=True)
            enabled.click()
            expect(page.locator('.ejris-wizard-stage[aria-current="step"]')).to_contain_text('Optional inputs')
            expect(page.get_by_test_id('stException')).to_have_count(0)
        finally:
            browser.close()


def test_browser_revision_studio_review_snapshot(studio, tmp_path):
    from scholarly_revision.models.project_state import ProjectState
    from scholarly_revision.services.project_state_service import ProjectStateService
    sys.path.insert(0, str(ROOT / 'tests'))
    try:
        from phase5_helpers import make_phase5_project, complete_and_import_drafts, decide_all_drafts
    finally:
        sys.path.pop(0)
    root = make_phase5_project(tmp_path / 'revision-case')
    complete_and_import_drafts(root)
    decide_all_drafts(root)
    states = ProjectStateService(root)
    states.initialize(root.name, actor='anonymous-author')
    for target in (ProjectState.INTAKE_PENDING, ProjectState.GAP_ANALYSIS_PENDING,
                   ProjectState.PLAN_APPROVAL, ProjectState.REVISION_DRAFTING, ProjectState.TEXT_APPROVAL):
        states.transition(target, action='synthetic-setup', actor='anonymous-author')
    service = OrchestratorService(root.parent)
    service.registry.register(root, ProjectState.TEXT_APPROVAL, project_id=root.name)
    service.prepare_comment_approval(root, actor='anonymous-author')
    url, _ = studio
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 1000})
            page.goto(url)
            field = page.get_by_test_id('stSidebar').get_by_role('textbox', name='Workspace root')
            field.fill(str(root.parent), timeout=30000)
            field.press('Tab')
            page.get_by_role('button', name='Resume Current Project', exact=True).click(timeout=30000)
            expect(page.locator('.ejris-review-heading')).to_be_visible(timeout=30000)
            expect(page.get_by_role('button', name='Record atomic comment-package decision')).to_be_visible()
            expect(page.get_by_role('checkbox', name='I reviewed the exact comment, response, and every linked change shown above.')).not_to_be_checked()
            expect(page.get_by_test_id('stException')).to_have_count(0)
            if os.environ.get('EJRIS_UI_SCREENSHOTS'):
                folder = Path(os.environ['EJRIS_UI_SCREENSHOTS'])
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(folder / 'revision-studio.png'), full_page=True, animations='disabled')
        finally:
            browser.close()


def test_browser_memory_selection_requires_reprepare(studio):
    from scholarly_revision.models.agent_task import AgentTaskType
    from scholarly_revision.services.agent_task_service import AgentTaskService
    from scholarly_revision.services.project_memory_service import ProjectMemoryStore

    url, workspace = studio
    project, = [p for p in workspace.iterdir() if (p / 'config' / 'project_manifest.yaml').is_file()]
    memory = ProjectMemoryStore(project)
    note = memory.create(kind='METHOD_NOTE', title='Synthetic workflow note',
                         body='This synthetic note is not evidence.', actor='Synthetic Author')
    service = AgentTaskService(project)
    task = service.create_task(task_type=AgentTaskType.GENERAL_RESEARCH_NOTE,
                               purpose='Synthetic UI approval check', created_by='Synthetic Author')
    service.prepare_context(task.task_id, memory_revisions={note: 1})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={'width': 1280, 'height': 850})
            page.goto(url)
            field = page.get_by_test_id('stSidebar').get_by_role('textbox', name='Workspace root')
            field.fill(str(workspace), timeout=30000)
            field.press('Tab')
            expect(page.get_by_text('Anonymous synthetic manuscript', exact=True).first).to_be_visible(timeout=30000)
            actor = page.get_by_test_id('stSidebar').get_by_role('textbox', name='Decision maker')
            actor.fill('Synthetic Author')
            actor.press('Tab')
            page.get_by_role('button', name='System', exact=True).click(timeout=15000)
            page.get_by_text('Agent Tasks', exact=True).click(timeout=10000)
            page.get_by_role('button', name='Review Context', exact=False).click(timeout=15000)
            page.get_by_text('I reviewed the exact context and approve transmitting it to Codex.', exact=True).click()
            approve = page.get_by_role('button', name='Approve Transmission', exact=False)
            expect(approve).to_be_enabled()
            page.get_by_text('Optional project memory', exact=True).click()
            memory_input = page.get_by_test_id('stMultiSelect').filter(has_text='Select note revisions').get_by_role('combobox')
            memory_input.focus()
            memory_input.press('Backspace')
            expect(page.get_by_text('Memory selection differs from the prepared context.', exact=False)).to_be_visible()
            expect(approve).to_be_disabled()
            expect(page.get_by_test_id('stException')).to_have_count(0)
            assert service.registry.load_task(task.task_id).transmission_decision is None
        finally:
            browser.close()



def test_browser_final_release_requires_acknowledgement_and_recovers_zip_after_restart(tmp_path):
    from scholarly_revision.models.project_state import ProjectState
    from scholarly_revision.services.gap_analysis_service import read_json
    from scholarly_revision.services.project_state_service import ProjectStateService
    from scholarly_revision.workflows.finalization_workflow import run_final_consistency_check

    sys.path.insert(0, str(ROOT / 'tests'))
    try:
        from phase7_helpers import make_ready_phase7_project
    finally:
        sys.path.pop(0)

    root = make_ready_phase7_project(tmp_path / 'release-case')
    approval_path = root / 'audit' / 'final_release_approval.json'
    approval_path.unlink()
    assert run_final_consistency_check(root).readiness == 'NOT_READY'
    states = ProjectStateService(root)
    states.initialize(root.name, actor='anonymous-author')
    for target in (
        ProjectState.INTAKE_PENDING, ProjectState.GAP_ANALYSIS_PENDING,
        ProjectState.PLAN_APPROVAL, ProjectState.REVISION_DRAFTING,
        ProjectState.TEXT_APPROVAL, ProjectState.REVISION_APPLICATION,
        ProjectState.SCIENTIFIC_QA, ProjectState.RESPONSE_PREPARATION,
        ProjectState.VISUAL_QA, ProjectState.READY_FOR_RELEASE,
    ):
        states.transition(target, action='synthetic-stage-setup', actor='anonymous-author')
    service = OrchestratorService(root.parent)
    service.registry.register(root, ProjectState.READY_FOR_RELEASE, project_id=root.name)
    with pytest.raises(ValueError, match='named actor and final approver'):
        service.final_release(
            root, release_name='release_v001', decision_maker='anonymous-author',
            confirmation=f'RELEASE {root.name}', actor=' ',
        )
    assert not approval_path.exists()
    assert not (root / 'Submission_Package' / 'release_v001').exists()

    with running_studio(tmp_path / 'before-restart') as url, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={'width': 1280, 'height': 960})
            page.goto(url)
            sidebar = page.get_by_test_id('stSidebar')
            field = sidebar.get_by_role('textbox', name='Workspace root')
            field.fill(str(root.parent), timeout=30000)
            field.press('Tab')
            page.get_by_role('button', name='Resume Current Project', exact=True).click(
                timeout=30000
            )
            submit = page.get_by_role('button', name='Build immutable release', exact=True)
            acknowledgement = page.get_by_role(
                'checkbox', name='I approve this exact evaluated artifact set for final release.',
            )
            expected = f'RELEASE {root.name}'
            confirmation = page.get_by_role('textbox', name=f'Type exactly: {expected}')
            expect(submit).to_be_enabled(timeout=15000)
            page.get_by_role('textbox', name='Final approver').fill('anonymous-author')
            confirmation.fill(expected)
            submit.click()
            expect(page.get_by_text('Acknowledge the evaluated artifacts before building a release.')).to_be_visible()
            assert not approval_path.exists()

            acknowledgement.press('Space')
            expect(acknowledgement).to_be_checked()
            confirmation.fill('wrong confirmation')
            submit.click()
            expect(page.get_by_text(f'Enter the exact confirmation: {expected}')).to_be_visible()
            assert not approval_path.exists()
            assert not (root / 'Submission_Package' / 'release_v001').exists()

            approver = page.get_by_role('textbox', name='Final approver')
            approver.fill('')
            confirmation.fill(expected)
            submit.click()
            expect(page.get_by_text('Enter the final approver’s name.')).to_be_visible()
            assert not approval_path.exists()

            approver.fill('anonymous-author')
            submit.click()
            expect(page.get_by_text('Enter a decision maker in the sidebar before building a release.')).to_be_visible()
            assert not approval_path.exists()
            assert not (root / 'Submission_Package' / 'release_v001').exists()

            actor = sidebar.get_by_role('textbox', name='Decision maker')
            actor.fill('anonymous-author')
            actor.press('Tab')
            expect(actor).to_have_value('anonymous-author')
            submit.click()
            expect(page.get_by_text('This project has an immutable local release.')).to_be_visible(
                timeout=30000
            )
            page.get_by_text('release_v001', exact=True).click()
            expect(page.get_by_role('button', name='Download complete ZIP')).to_be_visible()
            expect(page.get_by_test_id('stException')).to_have_count(0)
            approval = read_json(approval_path)
            assert approval['decision_maker'] == 'anonymous-author'
            assert len(approval['artifact_sha256']) == 5
            assert (root / 'Submission_Package' / 'release_v001' / 'Release_Manifest.json').is_file()
        finally:
            browser.close()


    # The prior process has stopped and this browser has no session cookies.
    approval_digest = sha256(approval_path.read_bytes()).hexdigest()
    package = root / 'Submission_Package' / 'release_v001'
    (package / 'unapproved-synthetic-note.txt').write_text('not approved', encoding='utf-8')
    with running_studio(tmp_path / 'after-restart') as url, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={'width': 1280, 'height': 960}, accept_downloads=True)
            page.goto(url)
            sidebar = page.get_by_test_id('stSidebar')
            field = sidebar.get_by_role('textbox', name='Workspace root')
            field.fill(str(root.parent), timeout=30000)
            field.press('Tab')
            expect(sidebar.get_by_role('combobox', name='Project')).to_have_value(re.compile(r' · Released$'))
            page.get_by_role('button', name='Release', exact=True).click()
            page.get_by_text('Final Release', exact=True).click(timeout=10000)
            expect(page.get_by_text('This project has an immutable local release.')).to_be_visible()
            expect(page.get_by_role('button', name='Build immutable release')).to_be_disabled()
            page.get_by_text('release_v001', exact=True).click()
            expect(page.get_by_role('button', name='Download unapproved-synthetic-note.txt')).to_have_count(0)
            with page.expect_download() as initiated:
                page.get_by_role('button', name='Download complete ZIP').click()
            download = initiated.value
            assert download.suggested_filename == 'release_v001.zip'
            with ZipFile(download.path()) as archive:
                release_manifest = json.loads(archive.read('Release_Manifest.json'))
                assert release_manifest == read_json(
                    root / 'Submission_Package' / 'release_v001' / 'Release_Manifest.json'
                )
                assert release_manifest['final_author_approved']
                assert len(release_manifest['artifacts']) == 6
                assert sorted(archive.namelist()) == sorted([
                    'Release_Manifest.json',
                    *(artifact['release_path'] for artifact in release_manifest['artifacts']),
                ])
                for artifact in release_manifest['artifacts']:
                    payload = archive.read(artifact['release_path'])
                    assert sha256(payload).hexdigest() == artifact['sha256']
                    assert len(payload) == artifact['size_bytes']
            assert sha256(approval_path.read_bytes()).hexdigest() == approval_digest
            damaged = package / 'Revised_Manuscript_Clean.docx'
            damaged.write_bytes(damaged.read_bytes() + b'changed synthetic bytes')
            page.get_by_role('button', name='Refresh project', exact=True).click()
            page.get_by_text('release_v001', exact=True).click()
            expect(page.get_by_text(
                'Downloads blocked: this local release did not pass its integrity check.'
            )).to_be_visible()
            expect(page.get_by_role('button', name='Download complete ZIP')).to_have_count(0)
            expect(page.get_by_role('button', name='Download Revised_Manuscript_Clean.docx')).to_have_count(0)
            expect(page.get_by_test_id('stException')).to_have_count(0)
        finally:
            browser.close()


def test_browser_recovers_interrupted_final_release_audit(tmp_path, monkeypatch):
    from scholarly_revision.models.project_state import ProjectState
    from scholarly_revision.services.project_state_service import ProjectStateService

    sys.path.insert(0, str(ROOT / 'tests'))
    try:
        from test_finalization_workflow import _setup_local_release_retry
    finally:
        sys.path.pop(0)
    root, states, service = _setup_local_release_retry(tmp_path)
    expected = f'RELEASE {root.name}'
    original_append = ProjectStateService._append

    def stop_before_audit(self, event):
        if event.event_type == 'STATE_TRANSITION' and event.to_state is ProjectState.RELEASED:
            raise RuntimeError('synthetic interruption')
        return original_append(self, event)

    with monkeypatch.context() as injected:
        injected.setattr(ProjectStateService, '_append', stop_before_audit)
        with pytest.raises(RuntimeError, match='synthetic interruption'):
            service.final_release(
                root, release_name='release_v001', confirmation=expected,
                decision_maker='anonymous-author', actor='anonymous-author',
            )
    approval_path = root / 'audit' / 'final_release_approval.json'
    approval_digest = sha256(approval_path.read_bytes()).hexdigest()

    with running_studio(tmp_path / 'audit-recovery') as url, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={'width': 1280, 'height': 960})
            page.goto(url)
            sidebar = page.get_by_test_id('stSidebar')
            field = sidebar.get_by_role('textbox', name='Workspace root')
            field.fill(str(root.parent), timeout=30000)
            field.press('Tab')
            actor = sidebar.get_by_role('textbox', name='Decision maker')
            actor.fill('anonymous-author')
            actor.press('Tab')
            page.get_by_role('button', name='Release', exact=True).click(timeout=15000)
            page.get_by_text('Final Release', exact=True).click(timeout=10000)
            recover = page.get_by_role('button', name='Recover release status', exact=True)
            expect(recover).to_be_enabled()
            page.get_by_role('textbox', name='Final approver').fill('anonymous-author')
            page.get_by_role('textbox', name=f'Type exactly: {expected}').fill(expected)
            check = page.get_by_role('checkbox', name='I approve this exact evaluated artifact set for final release.')
            check.press('Space')
            recover.click()
            expect(page.get_by_role('button', name='Build immutable release')).to_be_disabled()
            assert service.registry.get(root.name).state is ProjectState.RELEASED
            assert states.timeline()[-1].timestamp == states.load().updated_at
            assert sha256(approval_path.read_bytes()).hexdigest() == approval_digest
            expect(page.get_by_test_id('stException')).to_have_count(0)
        finally:
            browser.close()


def test_browser_visual_handoff_binds_review_to_downloaded_artifacts(tmp_path):
    from scholarly_revision.models.project_state import ProjectState
    from scholarly_revision.models.release import MANUAL_VISUAL_QA_ARTIFACTS
    from scholarly_revision.services.project_state_service import ProjectStateService

    sys.path.insert(0, str(ROOT / 'tests'))
    try:
        from phase7_helpers import make_ready_phase7_project
    finally:
        sys.path.pop(0)

    root = make_ready_phase7_project(tmp_path / 'visual-case')
    visual_record = root / 'audit' / 'manual_visual_qa_decisions.json'
    final_record = root / 'audit' / 'final_release_approval.json'
    visual_record.unlink()
    final_record.unlink()
    states = ProjectStateService(root)
    states.initialize(root.name, actor='Synthetic UI fixture')
    for target in (
        ProjectState.INTAKE_PENDING, ProjectState.GAP_ANALYSIS_PENDING,
        ProjectState.PLAN_APPROVAL, ProjectState.REVISION_DRAFTING,
        ProjectState.TEXT_APPROVAL, ProjectState.REVISION_APPLICATION,
        ProjectState.SCIENTIFIC_QA, ProjectState.RESPONSE_PREPARATION, ProjectState.VISUAL_QA,
    ):
        states.transition(target, action='synthetic-stage-setup', actor='Synthetic UI fixture')
    OrchestratorService(root.parent).registry.register(
        root, ProjectState.VISUAL_QA, project_id=root.name,
    )
    with running_studio(tmp_path / 'visual-studio') as url, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(accept_downloads=True)
            page.goto(url)
            sidebar = page.get_by_test_id('stSidebar')
            field = sidebar.get_by_role('textbox', name='Workspace root')
            field.fill(str(root.parent), timeout=30000)
            field.press('Tab')
            page.get_by_role('button', name='Resume Current Project', exact=True).click(
                timeout=30000,
            )
            submit = page.get_by_role('button', name='Record visual-QA decisions', exact=True)
            expect(submit).to_be_enabled(timeout=30000)
            for name in MANUAL_VISUAL_QA_ARTIFACTS:
                payload = (root / 'outputs' / name).read_bytes()
                expect(page.get_by_text(sha256(payload).hexdigest(), exact=True).first).to_be_visible()
                with page.expect_download() as download_info:
                    page.get_by_role('button', name=f'Download {name}', exact=True).click()
                download = download_info.value
                assert download.suggested_filename == name
                assert download.path().read_bytes() == payload
            submit.click()
            expect(page.get_by_text('Explicit inspection confirmation is required.')).to_be_visible()
            assert not visual_record.exists()
            checked = page.get_by_role('checkbox', name=re.compile('I personally inspected'))
            checked.press('Space')
            expect(checked).to_be_checked()
            submit.click()
            expect(page.get_by_text(
                'Enter a decision maker in the sidebar before recording visual QA.'
            )).to_be_visible()
            assert not visual_record.exists()
            audit_actor = sidebar.get_by_role('textbox', name='Decision maker')
            audit_actor.fill('Synthetic UI fixture')
            audit_actor.press('Tab')
            expect(audit_actor).to_have_value('Synthetic UI fixture')
            if not checked.is_checked():
                checked.press('Space')
            expect(checked).to_be_checked()
            revised = root / 'outputs' / 'Revision_Master.xlsx'
            revised.write_bytes(revised.read_bytes() + b' ')
            submit.click()
            expect(page.get_by_text(sha256(revised.read_bytes()).hexdigest(), exact=True)).to_be_visible()
            expect(checked).not_to_be_checked()
            assert not visual_record.exists() and not final_record.exists()
            assert states.load().state is ProjectState.VISUAL_QA
        finally:
            browser.close()


def test_browser_final_release_rejects_stale_visual_review_without_receipt(tmp_path):
    from scholarly_revision.models.project_state import ProjectState

    sys.path.insert(0, str(ROOT / 'tests'))
    try:
        from test_finalization_workflow import _setup_local_release_retry
    finally:
        sys.path.pop(0)
    root, states, _ = _setup_local_release_retry(tmp_path / 'stale-visual')
    (root / 'audit' / 'final_release_approval.json').unlink()
    with running_studio(tmp_path / 'stale-studio') as url, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            sidebar = page.get_by_test_id('stSidebar')
            field = sidebar.get_by_role('textbox', name='Workspace root')
            field.fill(str(root.parent), timeout=30000)
            field.press('Tab')
            actor = sidebar.get_by_role('textbox', name='Decision maker')
            actor.fill('Synthetic negative test')
            actor.press('Tab')
            expect(actor).to_have_value('Synthetic negative test')
            page.get_by_role('button', name='Resume Current Project', exact=True).click(timeout=30000)
            submit = page.get_by_role('button', name='Build immutable release', exact=True)
            expect(submit).to_be_enabled()
            page.get_by_role('textbox', name='Final approver').fill('Synthetic negative test')
            page.get_by_role('textbox', name=re.compile('Type exactly: RELEASE')).fill(f'RELEASE {root.name}')
            page.get_by_role('checkbox', name='I approve this exact evaluated artifact set for final release.').press('Space')
            artifact = root / 'outputs' / 'Revision_Master.xlsx'
            changed = artifact.read_bytes() + b' '
            artifact.write_bytes(changed)
            audit_before = states.timeline_path.read_bytes()
            submit.click()
            expect(page.get_by_text('final release requires current visual QA:', exact=False)).to_be_visible()
            assert not (root / 'audit' / 'final_release_approval.json').exists()
            assert not (root / 'Submission_Package' / 'release_v001').exists()
            assert artifact.read_bytes() == changed
            assert states.timeline_path.read_bytes() == audit_before
            assert states.load().state is ProjectState.READY_FOR_RELEASE
            review = root / 'audit' / 'manual_visual_qa_decisions.json'
            old_review = review.read_bytes()
            page.get_by_role('button', name='Return to Visual QA', exact=True).click()
            page.get_by_role('button', name='Complete Visual QA', exact=True).click()
            expect(page.get_by_role('button', name='Download Revision_Master.xlsx', exact=True)).to_be_visible()
            expect(page.get_by_role('checkbox', name=re.compile('I personally inspected'))).not_to_be_checked()
            expect(submit).to_have_count(0)
            assert states.load().state is ProjectState.VISUAL_QA
            assert review.read_bytes() == old_review
            archived, = (root / 'audit' / 'manual_visual_qa_history').glob('*.json')
            assert archived.read_bytes() == old_review
            assert not (root / 'audit' / 'final_release_approval.json').exists()
            assert artifact.read_bytes() == changed
        finally:
            browser.close()


def test_browser_response_reviewer_cannot_deselect_only_review_group(tmp_path):
    from scholarly_revision.models.project_state import ProjectState
    from scholarly_revision.services.project_state_service import ProjectStateService

    sys.path.insert(0, str(ROOT / 'tests'))
    try:
        from phase7_helpers import make_ready_phase7_project
    finally:
        sys.path.pop(0)

    root = make_ready_phase7_project(
        tmp_path / 'response-case', stop_after_response_export=True,
    )
    state = ProjectStateService(root)
    state.initialize(root.name, actor='Synthetic UI fixture')
    for target in (
        ProjectState.INTAKE_PENDING, ProjectState.GAP_ANALYSIS_PENDING,
        ProjectState.PLAN_APPROVAL, ProjectState.REVISION_DRAFTING,
        ProjectState.TEXT_APPROVAL, ProjectState.REVISION_APPLICATION,
        ProjectState.SCIENTIFIC_QA, ProjectState.RESPONSE_PREPARATION,
    ):
        state.transition(target, action='synthetic-stage-setup', actor='Synthetic UI fixture')
    service = OrchestratorService(root.parent)
    service.registry.register(root, ProjectState.RESPONSE_PREPARATION, project_id=root.name)
    response = root / 'outputs' / 'Response_to_Reviewers.docx'
    before = sha256(response.read_bytes()).hexdigest()

    with running_studio(tmp_path / 'response-studio') as url, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            sidebar = page.get_by_test_id('stSidebar')
            field = sidebar.get_by_role('textbox', name='Workspace root')
            field.fill(str(root.parent), timeout=30000)
            field.press('Tab')
            actor = sidebar.get_by_role('textbox', name='Decision maker')
            actor.fill('Synthetic UI fixture')
            actor.press('Tab')
            page.get_by_role('button', name='Resume Current Project', exact=True).click(timeout=30000)
            reviewer = page.get_by_test_id('stButtonGroup').get_by_text('REVIEWER 1', exact=True)
            expect(reviewer).to_be_visible(timeout=30000)
            reviewer.click()
            expect(page.get_by_role('textbox', name='Reviewer comment')).to_have_value(
                'Please clarify the anonymous fixture scope.',
            )
            verify = page.get_by_role('button', name='Verify response letter', exact=True)
            expect(verify).to_be_enabled()
            verify.click()
            expect(page.get_by_text('The recorded verification matches the current response and source files.')).to_be_visible()
            expect(page.get_by_test_id('stException')).to_have_count(0)
            assert state.load().state is ProjectState.VISUAL_QA
            assert sha256(response.read_bytes()).hexdigest() == before
            assert not (root / 'audit' / 'manual_visual_qa_decisions.json').exists()
            assert not (root / 'audit' / 'final_release_approval.json').exists()
        finally:
            browser.close()
