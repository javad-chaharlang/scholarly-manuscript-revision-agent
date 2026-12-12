
"""Browser acceptance of the real Studio's response-only path, synthetic only."""

import os
import re
from hashlib import sha256
from pathlib import Path

from docx import Document
import pytest
from playwright.sync_api import expect, sync_playwright

from test_studio_browser import running_studio
from scholarly_revision.models.project_state import ProjectState
from scholarly_revision.services.gap_analysis_service import read_json, write_json
from scholarly_revision.services.orchestrator_service import NewProjectRequest, OrchestratorService


def _project(tmp_path):
    source = tmp_path / 'synthetic-no-edits.docx'
    statement = 'The tabulated scale uses arbitrary units.'
    d = Document()
    d.add_heading('Anonymous No-Edit Browser Fixture', 0)
    d.add_heading('Methods', 1)
    d.add_paragraph(statement)
    d.save(source)
    reviewer = tmp_path / 'synthetic-comment.docx'
    question = 'Can you state the existing scale units in your response?'
    d = Document()
    d.add_heading('Reviewer 1', 1)
    d.add_paragraph(f'Comment 1: {question}')
    d.save(reviewer)
    actor = 'Synthetic Researcher'
    workspace = tmp_path / 'workspace'
    studio = OrchestratorService(workspace)
    state = studio.create_project(NewProjectRequest(
        workspace_root=workspace, project_name='Synthetic response-only browser',
        manuscript_id='SYNTHETIC-NO-EDIT-BROWSER', manuscript_title='Anonymous No-Edit Browser Fixture',
        journal='Synthetic Journal', revision_round=1, reviewer_count=1,
        manuscript_language='English', response_language='English', citation_style='numeric',
        result_status='DRAFT', reviewer_file=reviewer, manuscript_file=source,
    ), actor=actor)
    root = Path(studio.registry.get(state.project_id).project_root)
    template = read_json(studio.prepare_gap_analysis(root, actor=actor).gap_analysis_template_path)
    evidence = next(x for x in template['manuscript_structural_elements'] if x['text'] == statement)
    template['assessments'][0].update(
        coverage_status='FULLY_ADDRESSED',
        interpretation='The existing Methods paragraph confirms the units, so no manuscript edit is needed.',
        manuscript_evidence=[{
            'evidence_id': 'EVID-SYN-UI', 'element_ids': [evidence['element_id']],
            'description': statement, 'status': 'VERIFIED', 'location': 'Methods', 'location_verified': True,
        }], author_decision_required=True, manual_review_required=False,
        verification_status='VERIFIED', target_sections=['Methods'], target_objects=[evidence['element_id']],
        action_proposals=[{
            'change_type': 'RESPONSE_ONLY', 'target_section': 'Methods',
            'proposed_revision_summary': 'Explain existing units without editing.',
            'rationale': 'The original already defines them.',
        }],
    )
    completed = write_json(root / 'working' / 'synthetic_browser_gap.json', template)
    result = studio.import_gap_analysis(root, completed, actor=actor)
    assert result.action_count == 1
    return workspace, root, actor, question, source.read_bytes(), studio, state.project_id


@pytest.mark.parametrize('locale,width', [('en', 1280), ('fa', 1080), ('fa', 700)])
def test_studio_response_only_route(tmp_path, locale, width):
    workspace, root, actor, question, original, studio, pid = _project(tmp_path)
    def tr(en, fa):
        return fa if locale == 'fa' else en
    with running_studio(tmp_path / 'runtime') as url, sync_playwright() as pw:
        executable = os.getenv('EJRIS_CHROMIUM_EXECUTABLE_PATH')
        kwargs = {'executable_path': executable, 'args': ['--no-sandbox']} if executable else {}
        browser = pw.chromium.launch(headless=True, **kwargs)
        page = browser.new_page(viewport={'width': width, 'height': 1020})
        page.set_default_timeout(15000)

        def setup(p, named=True):
            p.goto(url)
            side = p.get_by_test_id('stSidebar')
            expect(side.get_by_role('radio', name='فارسی')).to_be_attached()
            expand = p.get_by_role('button', name='Expand sidebar', exact=True)
            if expand.is_visible():
                expand.click()
            if locale == 'fa':
                selector = side.get_by_role('radio', name='فارسی')
                expect(selector).to_be_in_viewport()
                selector.click()
                expect(side.get_by_role('textbox', name='تصمیم‌گیرنده')).to_be_visible()
                if expand.is_visible():
                    expand.click()
            ws = side.get_by_role('textbox', name=tr('Workspace root', 'ریشه فضای کاری'))
            ws.fill(str(workspace))
            ws.press('Tab')
            expect(p.get_by_text('Anonymous No-Edit Browser Fixture', exact=True).first).to_be_visible(timeout=30000)
            if named:
                who = side.get_by_role('textbox', name=tr('Decision maker', 'تصمیم‌گیرنده'))
                who.fill(actor)
                who.press('Tab')
                expect(who).to_have_value(actor)

        def resume(p):
            p.get_by_role('button', name=tr('Resume Current Project', 'ادامه پروژه کنونی'), exact=True).click()

        def button(p, en, fa):
            return p.get_by_role('button', name=tr(en, fa), exact=True)

        def confirm(p, en, fa):
            control = p.get_by_role('checkbox', name=tr(en, fa), exact=True)
            expect(control).not_to_be_checked()
            control.locator('xpath=ancestor::label[1]').click()
            expect(control).to_be_checked()

        def input_text(p, en, fa, value):
            control = p.get_by_role('textbox', name=tr(en, fa), exact=True)
            control.fill(value)
            control.press('Tab')
            return control

        setup(page, named=False)
        resume(page)
        expect(page.get_by_text(tr('Enter your researcher name in the sidebar first.',
                                   'ابتدا نام پژوهشگر را در نوار کناری وارد کنید.'), exact=True)).to_be_visible()
        expect(button(page, 'Approve response-only plan action', 'تأیید اقدام پاسخ بدون اصلاح')).to_have_count(0)
        who = page.get_by_test_id('stSidebar').get_by_role('textbox', name=tr('Decision maker', 'تصمیم‌گیرنده'))
        who.fill(actor)
        who.press('Tab')
        plan = button(page, 'Approve response-only plan action', 'تأیید اقدام پاسخ بدون اصلاح')
        expect(plan).to_be_disabled()
        input_text(page, 'Reason for no manuscript edit', 'دلیل عدم اصلاح مقاله', 'Existing paragraph has the requested fact.')
        expect(plan).to_be_disabled()
        confirm(page, 'I approve this action without editing the manuscript.',
                 'این اقدام را بدون اصلاح مقاله تأیید می‌کنم.')
        expect(plan).to_be_enabled()
        plan.click()
        expect(plan).to_have_count(0)
        setup(page)
        resume(page)
        expect(button(page, 'Prepare unsigned response review', 'آماده‌سازی بررسی بدون امضای پاسخ')).to_be_enabled()
        expect(page.get_by_role('button', name='Apply and verify approved revisions')).to_have_count(0)
        prepare = button(page, 'Prepare unsigned response review', 'آماده‌سازی بررسی بدون امضای پاسخ')
        prepare.click()
        expect(prepare).to_have_count(0)
        setup(page)
        resume(page)
        expect(page.get_by_text(question, exact=True)).to_be_visible()
        base = root / 'working' / 'response_only_review.json'
        expect(page.get_by_text(sha256(base.read_bytes()).hexdigest(), exact=True)).to_be_visible()
        previous = 'The original Methods section uses arbitrary units.'
        exact = 'The original Methods section states that units are arbitrary.\nNo edit was made.'
        field = input_text(page, 'Exact response for R1-C01', 'متن دقیق پاسخ به R1-C01', previous)
        stage = button(page, 'Stage exact responses for review', 'آماده‌سازی متن دقیق پاسخ‌ها برای بررسی')
        expect(stage).to_be_enabled()
        stage.click()
        approve = button(page, 'Approve exact staged responses', 'تأیید متن دقیق پاسخ‌های آماده بررسی')
        expect(approve).to_be_enabled()
        old_hash = sha256((root / 'working' / 'response_only_exact_responses.json').read_bytes()).hexdigest()
        input_text(page, 'Exact response for R1-C01', 'متن دقیق پاسخ به R1-C01', exact)
        expect(approve).to_be_disabled()
        expect(page.get_by_text(tr('The visible edits are not staged. Stage them before approval.',
                                   'ویرایش‌های نمایش‌داده‌شده هنوز آماده بررسی نشده‌اند. ابتدا آن‌ها را ثبت کنید.'), exact=True)).to_be_visible()
        stage.click()
        expect(page.get_by_text(old_hash, exact=True)).to_have_count(0)
        new_hash = sha256((root / 'working' / 'response_only_exact_responses.json').read_bytes()).hexdigest()
        assert new_hash != old_hash
        p = browser.new_page(viewport={'width': width, 'height': 1020})
        setup(p)
        resume(p)
        expect(p.get_by_role('textbox', name=tr('Exact response for R1-C01', 'متن دقیق پاسخ به R1-C01'))).to_have_value(exact)
        expect(p.get_by_text(new_hash, exact=True)).to_be_visible()
        def researcher_form(name):
            marker = p.get_by_text(tr('Approving researcher: ', 'پژوهشگر تأییدکننده: ') + name, exact=True)
            form = p.get_by_test_id('stForm').filter(has=marker)
            expect(form).to_have_count(1)
            expect(marker).to_be_visible()
            # The outer identity caption can arrive before Streamlit replaces
            # the keyed form. Wait for this form and the native script idle state.
            expect(p.get_by_test_id('stApp')).to_have_attribute('data-test-script-state', 'notRunning')
            expect(marker).to_be_visible()
            return form

        def approval_fields(form):
            return (
                form.get_by_role('button', name=tr('Approve exact staged responses',
                                                  'تأیید متن دقیق پاسخ‌های آماده بررسی'), exact=True),
                form.get_by_role('textbox', name=tr('Reason for exact response approval', 'دلیل تأیید متن دقیق پاسخ')),
                form.get_by_role('checkbox', name=tr('I reviewed the exact staged wording and approve it.',
                                                     'متن دقیق آماده بررسی را خواندم و تأیید می‌کنم.')),
            )

        def confirm_exact(check):
            expect(check).not_to_be_checked()
            check.focus()
            expect(check).to_be_focused()
            check.press('Space')
            expect(check).to_be_checked()

        form = researcher_form(actor)
        locked = form.get_by_role('textbox', name=tr('Locked staged response for R1-C01',
                                                     'پاسخ آماده بررسی و فقط‌خواندنی برای R1-C01'))
        expect(locked).to_have_value(exact)
        expect(locked).to_be_disabled()
        approve, reason, check = approval_fields(form)
        expect(approve).to_be_enabled()
        approval_file = root / 'audit' / 'response_only_response_approval.json'
        assert not approval_file.exists()
        approve.click()
        expect(p.get_by_text(tr('Confirm that you reviewed the locked staged wording.',
                                'تأیید کنید که متن فقط‌خواندنی آماده بررسی را خوانده‌اید.'), exact=True)).to_be_visible()
        assert not approval_file.exists()
        form = researcher_form(actor)
        approve, reason, check = approval_fields(form)
        reason.fill('Exact synthetic explanation reviewed.')
        confirm_exact(check)
        who = p.get_by_test_id('stSidebar').get_by_role('textbox', name=tr('Decision maker', 'تصمیم‌گیرنده'))
        other_actor = 'Different Synthetic Researcher'
        who.fill(other_actor)
        who.press('Tab')
        other_form = researcher_form(other_actor)
        expect(form).to_have_count(0)
        _, other_reason, other_check = approval_fields(other_form)
        expect(other_check).not_to_be_checked()
        expect(other_reason).to_have_value('')
        assert not approval_file.exists()
        who.fill(actor)
        who.press('Tab')
        form = researcher_form(actor)
        expect(other_form).to_have_count(0)
        approve, reason, check = approval_fields(form)
        expect(check).not_to_be_checked()
        expect(reason).to_have_value('')
        confirm_exact(check)
        approve.click()
        expect(p.get_by_text(tr('Enter a reason for approving the exact response.',
                                'دلیل تأیید متن دقیق پاسخ را وارد کنید.'), exact=True)).to_be_visible()
        assert not approval_file.exists()
        form = researcher_form(actor)
        approve, reason, check = approval_fields(form)
        reason.fill('Exact synthetic explanation reviewed.')
        expect(check).to_be_checked()
        approve.click()
        publish = button(p, 'Create unchanged manuscript copies', 'ایجاد نسخه‌های بدون تغییر مقاله')
        expect(publish).to_be_disabled()
        receipt = read_json(root / 'audit' / 'response_only_response_approval.json')
        assert receipt['reviewed_responses_sha256'] == new_hash
        assert receipt['actor'] == actor
        assert not (root / 'outputs' / 'Revised_Manuscript_Clean.docx').exists()
        confirm(p, 'Create verified copies identical to the original.',
                 'نسخه‌های تأییدشده و یکسان با اصل را ایجاد می‌کنم.')
        expect(publish).to_be_enabled()
        publish.click()
        expect(publish).to_have_count(0)
        setup(p)
        resume(p)
        qa = button(p, 'Run deterministic scientific QA', 'اجرای کنترل کیفیت علمی قطعی')
        expect(qa).to_be_enabled()
        qa.click()
        expect(qa).to_be_disabled()
        setup(p)
        resume(p)
        button(p, 'Prepare approved response letter', 'آماده‌سازی نامه پاسخ تأییدشده').click()
        generate = button(p, 'Generate exact Word response', 'تولید پاسخ دقیق Word')
        expect(generate).to_be_enabled()
        verify = button(p, 'Verify exact response letter', 'بررسی نامه پاسخ دقیق')
        expect(verify).to_be_disabled()
        generate.click()
        expect(verify).to_be_enabled()
        verify.click()
        expect(p.get_by_text(tr('Exact response verified against current inputs.',
                                 'متن دقیق پاسخ با ورودی‌های فعلی تطبیق داده شد.'), exact=True)).to_be_visible()
        assert studio.resume(pid).state is ProjectState.VISUAL_QA
        assert all((root / 'outputs' / name).read_bytes() == original for name in (
            'Revised_Manuscript_Clean.docx', 'Revised_Manuscript_Highlighted.docx',
        ))
        assert not (root / 'audit' / 'manual_visual_qa_decisions.json').exists()
        assert not studio.available_actions(root)['final_release']
        setup(p)
        resume(p)
        expect(p.get_by_text(re.compile(r'MANUAL_VISUAL_QA_REQUIRED remains active'))).to_be_visible()
        expect(p.get_by_role('button', name=re.compile(r'^Download .+\.(docx|xlsx)$'))).to_have_count(5)
        expect(p.get_by_role('checkbox', name='I personally inspected every artifact and explicitly recorded these decisions.')).not_to_be_checked()
        assert not (root / 'audit' / 'manual_visual_qa_decisions.json').exists()
        assert not (root / 'audit' / 'final_release_approval.json').exists()
        expect(p.get_by_test_id('stException')).to_have_count(0)
        browser.close()
