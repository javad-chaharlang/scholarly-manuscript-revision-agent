
"""Explicit local no-edit panels for the active Revision Studio pages."""

from hashlib import sha256
import json
from pathlib import Path

import streamlit as st

from scholarly_revision.services.response_only_service import (
    response_only_preview,
)
from scholarly_revision.ui.i18n import language
from scholarly_revision.ui.state import redact_exception


def phrase(en: str, fa: str) -> str:
    return fa if language(st.session_state) == 'fa' else en


def _scope(root: Path, body: object) -> str:
    return sha256(str(root.resolve()).encode() + b'\x00' + json.dumps(
        body, ensure_ascii=False, sort_keys=True,
    ).encode()).hexdigest()


def _named(actor: str) -> bool:
    if actor.strip():
        st.caption(phrase('Researcher: ', 'پژوهشگر: ') + actor)
        return True
    st.info(phrase('Enter your researcher name in the sidebar first.', 'ابتدا نام پژوهشگر را در نوار کناری وارد کنید.'))
    return False


def _call(fn, success: tuple[str, str]) -> None:
    try:
        fn()
    except (ValueError, OSError, TypeError) as exc:
        st.error(redact_exception(exc))
    else:
        st.success(phrase(*success))
        st.rerun()


def render_response_only_plan(orchestrator, root: Path, actor: str, plan: dict) -> None:
    st.subheader(phrase('Response-only plan', 'طرح پاسخ بدون اصلاح مقاله'), anchor=False)
    st.caption(phrase('This plan cannot modify the manuscript. Approving it does not approve response text.',
                      'این طرح نمی‌تواند مقاله را تغییر دهد. تأیید آن به معنی تأیید متن پاسخ نیست.'))
    actions = plan.get('actions', [])
    if not actions or any(a.get('change_type') != 'RESPONSE_ONLY' for a in actions):
        st.error(phrase('A response-only plan cannot contain manuscript edits.',
                        'طرح پاسخ بدون اصلاح نباید دارای ویرایش مقاله باشد.'))
        return
    scope = _scope(root, actions)
    action_id = st.selectbox(phrase('Select response-only action', 'انتخاب اقدام پاسخ بدون اصلاح'),
                             [a['action_id'] for a in actions], key=f'noedit_plan_action_{scope}')
    a = next(a for a in actions if a['action_id'] == action_id)
    st.write(a.get('proposed_revision_summary', ''))
    st.write(a.get('rationale', ''))
    st.code(' · '.join(a.get('comment_ids', [])), language=None)
    st.caption(phrase('Decision status: ', 'وضعیت تصمیم: ') + str(a.get('approval_state', 'PENDING')))
    if not orchestrator.available_actions(root)['record_plan_decision'] or not _named(actor):
        return
    key = _scope(root, [scope, action_id, actor])
    reason = st.text_area(phrase('Reason for no manuscript edit', 'دلیل عدم اصلاح مقاله'), key=f'noedit_plan_reason_{key}')
    confirm = st.checkbox(phrase('I approve this action without editing the manuscript.',
                                 'این اقدام را بدون اصلاح مقاله تأیید می‌کنم.'), key=f'noedit_plan_confirm_{key}')
    if st.button(phrase('Approve response-only plan action', 'تأیید اقدام پاسخ بدون اصلاح'),
                 key=f'noedit_plan_submit_{key}', disabled=not (reason.strip() and confirm), type='primary'):
        _call(lambda: orchestrator.record_plan_decision(
            root, action_id=action_id, decision='APPROVE', decision_maker=actor,
            actor=actor, author_note=reason,
        ), ('Plan action approved. Response text still needs separate approval.',
            'اقدام طرح تأیید شد. متن پاسخ هنوز به تأیید جداگانه نیاز دارد.'))


def render_response_only_versions(orchestrator, root: Path, actor: str) -> None:
    st.subheader(phrase('Unchanged manuscript copies', 'نسخه‌های بدون تغییر مقاله'), anchor=False)
    st.caption(phrase('This route does not run manuscript editing.',
                      'در این مسیر هیچ ویرایشی روی مقاله انجام نمی‌شود.'))
    actions = orchestrator.available_actions(root)
    if actions['prepare_response_only_review'] and _named(actor):
        if st.button(phrase('Prepare unsigned response review', 'آماده‌سازی بررسی بدون امضای پاسخ'),
                     key=f'noedit_review_{_scope(root, {})}', type='primary'):
            _call(lambda: orchestrator.prepare_response_only_review(root, actor=actor),
                  ('Unsigned review prepared. Continue to Text Approval.',
                   'بررسی بدون امضا آماده شد. به بخش تأیید متن بروید.'))
    if actions['apply_response_only_outputs']:
        render_response_only_apply(orchestrator, root, actor)


def render_response_only_apply(orchestrator, root: Path, actor: str) -> None:
    try:
        preview = response_only_preview(root)
    except (ValueError, OSError, TypeError) as exc:
        st.error(redact_exception(exc))
        return
    if not preview.approved or actor != preview.approved_by or not _named(actor):
        return
    key = _scope(root, [preview.candidate_sha256, actor])
    confirm = st.checkbox(phrase('Create verified copies identical to the original.',
                                 'نسخه‌های تأییدشده و یکسان با اصل را ایجاد می‌کنم.'), key=f'noedit_publish_confirm_{key}')
    if st.button(phrase('Create unchanged manuscript copies', 'ایجاد نسخه‌های بدون تغییر مقاله'),
                 key=f'noedit_publish_{key}', type='primary', disabled=not confirm):
        _call(lambda: orchestrator.apply_response_only_outputs(root, actor=actor),
              ('Unchanged copies verified. Scientific QA is next.',
               'نسخه‌های بدون تغییر بررسی شدند. کنترل کیفیت علمی مرحله بعد است.'))


def render_response_only_text(orchestrator, root: Path, actor: str) -> None:
    st.subheader(phrase('Exact response approval', 'تأیید متن دقیق پاسخ'), anchor=False)
    st.caption(phrase('Only the reviewed response wording is approved here. Manuscript edits and release are separate.',
                      'اینجا فقط متن بررسی‌شده پاسخ تأیید می‌شود. اصلاح مقاله و انتشار جداگانه هستند.'))
    try:
        preview = response_only_preview(root)
    except (ValueError, OSError, TypeError) as exc:
        st.error(redact_exception(exc))
        return
    st.caption(phrase('Unsigned review fingerprint (SHA-256)', 'اثر انگشت بررسی بدون امضا (SHA-256)'))
    st.code(preview.review_sha256, language=None)
    st.caption(phrase('Original manuscript fingerprint (SHA-256)', 'اثر انگشت نسخه اصلی مقاله (SHA-256)'))
    st.code(preview.source_sha256, language=None)
    named = _named(actor)
    draft_key = _scope(root, [preview.review_sha256, preview.candidate_sha256, actor])
    responses = {}
    for record in preview.comments:
        cid = record['comment_id']
        st.code(cid, language=None)
        st.write(record['exact_comment'])
        if preview.approved:
            st.text_area(phrase('Approved exact response', 'پاسخ دقیق تأییدشده'),
                         value=preview.responses[cid], disabled=True, key=f'noedit_saved_{draft_key}_{cid}')
        else:
            responses[cid] = st.text_area(phrase('Exact response for ', 'متن دقیق پاسخ به ') + cid,
                value=preview.responses.get(cid, ''), key=f'noedit_draft_{draft_key}_{cid}')
    if preview.candidate_sha256:
        st.caption(phrase('Staged exact-response fingerprint (SHA-256)', 'اثر انگشت متن دقیق پاسخِ آماده بررسی (SHA-256)'))
        st.code(preview.candidate_sha256, language=None)
    if preview.approved:
        st.success(phrase('Exact responses approved by ', 'پاسخ‌های دقیق تأیید شدند توسط ') + str(preview.approved_by))
        if actor != preview.approved_by:
            st.info(phrase('The named response approver must create the unchanged copies.',
                           'نسخه‌های بدون تغییر را تأییدکننده نام‌برده پاسخ ایجاد می‌کند.'))
        elif orchestrator.available_actions(root)['apply_response_only_outputs']:
            render_response_only_apply(orchestrator, root, actor)
        return
    if not named:
        return
    actions = orchestrator.available_actions(root)
    changed = responses != preview.responses
    if st.button(phrase('Stage exact responses for review', 'آماده‌سازی متن دقیق پاسخ‌ها برای بررسی'),
                 key=f'noedit_stage_{draft_key}', disabled=not actions['prepare_response_only_exact_responses'] or not changed
                 or not all(v.strip() for v in responses.values())):
        _call(lambda: orchestrator.prepare_response_only_exact_responses(
            root, responses=responses, actor=actor, replace_reviewed_sha256=preview.candidate_sha256,
        ), ('Exact response staged, not approved.', 'متن دقیق پاسخ آماده بررسی است و هنوز تأیید نشده است.'))
    if not preview.candidate_sha256:
        return
    if changed:
        st.warning(phrase('The visible edits are not staged. Stage them before approval.',
                          'ویرایش‌های نمایش‌داده‌شده هنوز آماده بررسی نشده‌اند. ابتدا آن‌ها را ثبت کنید.'))
    # Submit these two fields together. Separate reruns can drop a freshly
    # entered reason while an identity-scoped checkbox is being rebuilt.
    with st.form(f'noedit_approval_form_{draft_key}', enter_to_submit=False):
        for record in preview.comments:
            cid = record['comment_id']
            st.text_area(phrase('Locked staged response for ', 'پاسخ آماده بررسی و فقط‌خواندنی برای ') + cid,
                         value=preview.responses[cid], disabled=True, key=f'noedit_locked_{draft_key}_{cid}')
        reason = st.text_area(phrase('Reason for exact response approval', 'دلیل تأیید متن دقیق پاسخ'),
                              key=f'noedit_reason_{draft_key}')
        confirm = st.checkbox(phrase('I reviewed the exact staged wording and approve it.',
                                     'متن دقیق آماده بررسی را خواندم و تأیید می‌کنم.'),
                              key=f'noedit_approve_confirm_{draft_key}')
        submitted = st.form_submit_button(
            phrase('Approve exact staged responses', 'تأیید متن دقیق پاسخ‌های آماده بررسی'),
            type='primary', disabled=not actions['approve_response_only_exact_responses'] or changed,
        )
        st.caption(phrase('Approving researcher: ', 'پژوهشگر تأییدکننده: ') + actor)
    if submitted:
        if changed or not actions['approve_response_only_exact_responses']:
            return
        if not confirm:
            st.error(phrase('Confirm that you reviewed the locked staged wording.',
                            'تأیید کنید که متن فقط‌خواندنی آماده بررسی را خوانده‌اید.'))
            return
        if not reason.strip():
            st.error(phrase('Enter a reason for approving the exact response.',
                            'دلیل تأیید متن دقیق پاسخ را وارد کنید.'))
            return
        _call(lambda: orchestrator.approve_response_only_exact_responses(
            root, reviewed_sha256=preview.candidate_sha256, actor=actor,
            decision_maker=actor, rationale=reason,
        ), ('Exact responses approved. No manuscript copies were created.',
            'متن دقیق پاسخ‌ها تأیید شد. هنوز نسخه‌ای از مقاله ایجاد نشده است.'))


def render_response_only_letter(orchestrator, root: Path, actor: str) -> None:
    from scholarly_revision.ui.components.studio import download, load_json
    from scholarly_revision.services.response_verification_service import response_report_current
    st.subheader(phrase('No-edit response letter', 'نامه پاسخ بدون اصلاح مقاله'), anchor=False)
    st.caption(phrase('Generate and verify the exact approved text without a manuscript location.',
                      'متن دقیق تأییدشده را بدون درج محل اصلاح در مقاله تولید و بررسی کنید.'))
    actions = orchestrator.available_actions(root)
    named = _named(actor)
    if st.button(phrase('Prepare approved response letter', 'آماده‌سازی نامه پاسخ تأییدشده'),
                 key='prepare_noedit_letter', disabled=not (named and actions['prepare_response'])):
        _call(lambda: orchestrator.prepare_response(root, actor=actor),
              ('Exact approved response prepared.', 'متن دقیق تأییدشده آماده شد.'))
    template = root / 'working' / 'response_drafting_package.json'
    if st.button(phrase('Generate exact Word response', 'تولید پاسخ دقیق Word'),
                 key='generate_noedit_letter', disabled=not (named and template.is_file() and actions['generate_response'])):
        _call(lambda: orchestrator.generate_response(root, template, actor=actor),
              ('Word response created. Verification is separate.', 'پاسخ Word ایجاد شد. بررسی آن جداگانه است.'))
    letter = root / 'outputs' / 'Response_to_Reviewers.docx'
    package = root / 'working' / 'response_package.json'
    if st.button(phrase('Verify exact response letter', 'بررسی نامه پاسخ دقیق'),
                 key='verify_noedit_letter',
                 disabled=not (named and actions['verify_response'] and letter.is_file() and package.is_file()),
                 type='primary'):
        def verify():
            result = orchestrator.verify_response(root, actor=actor)
            if not result.passed:
                raise ValueError(phrase('Response verification did not pass.', 'بررسی نامه پاسخ موفق نبود.'))
        _call(verify, ('Response verified. Visual review remains unsigned.',
                       'پاسخ بررسی شد. بازبینی بصری هنوز امضا نشده است.'))
    report = load_json(root / 'audit' / 'response_verification_report.json', {})
    current = bool(report) and response_report_current(root, report)
    if current:
        st.success(phrase('Exact response verified against current inputs.',
                          'متن دقیق پاسخ با ورودی‌های فعلی تطبیق داده شد.'))
    download(root / 'outputs' / 'Response_to_Reviewers.docx',
             phrase('Download verified Word response', 'دریافت نامه Word بررسی‌شده'), 'noedit_letter_download',
             disabled=not current)
