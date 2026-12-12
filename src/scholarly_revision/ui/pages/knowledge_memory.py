"""Project-scoped, explicitly managed research notes."""
from __future__ import annotations

from functools import partial
from hashlib import sha256
from pathlib import Path

import streamlit as st

from scholarly_revision.services.project_memory_service import MEMORY_KINDS, ProjectMemoryStore
from scholarly_revision.ui.components.studio import page_header
from scholarly_revision.ui.i18n import is_rtl
from scholarly_revision.ui.state import redact_exception


def _category_label(value: str, *, labels: dict[str, str]) -> str:
    return labels[value]


def render(orchestrator, project_root, actor) -> None:
    fa = is_rtl(st.session_state)

    def label(en, persian):
        return persian if fa else en

    page_header(label('Knowledge & Memory Center', 'مرکز دانش و حافظه'),
                label('Researcher-curated, project-local notes. Memory is never scientific evidence.',
                      'یادداشت‌های پژوهشگر در پروژه محلی؛ حافظه جایگزین شواهد علمی نیست.'),
                icon=':material/library_books:')
    if not project_root:
        st.info(label('Select a project first.', 'ابتدا پروژه‌ای انتخاب کنید.'))
        return
    scope = sha256(str(Path(project_root).resolve()).encode()).hexdigest()[:16]
    kinds = dict(zip(MEMORY_KINDS, [
        label('General note', 'یادداشت عمومی'), label('Preference', 'ترجیح'),
        label('Method note', 'یادداشت روش'), label('Workflow lesson', 'تجربه گردش کار'),
        label('Terminology', 'اصطلاح‌شناسی'),
    ]))
    try:
        store = ProjectMemoryStore(project_root)
        rows = store.records()
    except Exception as exc:
        st.error(redact_exception(exc))
        return
    st.info(label('Project-only storage. No automatic ingestion, cross-project reuse or AI transmission.',
                  'ذخیره محدود به همین پروژه؛ بدون ثبت خودکار، استفاده میان‌پروژه‌ای یا ارسال به هوش مصنوعی.'))
    a, b, c = st.columns(3)
    a.metric(label('Saved notes', 'یادداشت‌ها'), len(rows), border=True)
    b.metric(label('Method notes', 'یادداشت‌های روش'), sum(row['kind'] == 'METHOD_NOTE' for row in rows), border=True)
    c.metric(label('Workflow lessons', 'تجربه‌ها'), sum(row['kind'] == 'WORKFLOW_LESSON' for row in rows), border=True)
    with st.expander(label('Add research note', 'افزودن یادداشت'), expanded=not rows):
        with st.form(f'memory_create_{scope}', clear_on_submit=True):
            kind = st.selectbox(label('Category', 'دسته'), MEMORY_KINDS, format_func=partial(_category_label, labels=kinds))
            title = st.text_input(label('Title', 'عنوان'), max_chars=200)
            body = st.text_area(label('Note', 'یادداشت'), max_chars=20000, height=180)
            save = st.form_submit_button(label('Save local note', 'ذخیره محلی'), disabled=not bool(actor.strip()))
        if save:
            try:
                store.create(kind=kind, title=title, body=body, actor=actor)
                st.rerun()
            except Exception as exc:
                st.error(redact_exception(exc))
    query = st.text_input(label('Search notes', 'جست‌وجوی یادداشت‌ها'), key=f'memory_search_{scope}')
    category = st.selectbox(label('Filter category', 'فیلتر دسته'), ['ALL', *MEMORY_KINDS],
                            format_func=partial(_category_label, labels={'ALL': label('All categories', 'همه دسته‌ها'), **kinds}),
                            key=f'memory_filter_{scope}')
    filtered = store.records(query=query, kind=None if category == 'ALL' else category)
    if filtered:
        st.dataframe([{'ID': row['memory_id'], label('Title', 'عنوان'): row['title'],
                       label('Category', 'دسته'): kinds[row['kind']], label('Revision', 'نسخه'): row['version']}
                      for row in filtered], hide_index=True)
        ids = [row['memory_id'] for row in filtered]
        selected = st.selectbox(label('Inspect note', 'مشاهده یادداشت'), ids, index=None,
                                key=f'memory_selected_{scope}', placeholder=label('Choose a note', 'انتخاب یادداشت'))
        if selected:
            record = next(row for row in filtered if row['memory_id'] == selected)
            version = record['version']
            key = f'{scope}_{selected}_{version}'
            st.caption(label('Recorded by', 'ثبت‌کننده') + ': ' + record['updated_by'] + ' · ' + record['updated_at'])
            with st.form(f'memory_edit_{key}'):
                new_kind = st.selectbox(label('Edit category', 'ویرایش دسته'), MEMORY_KINDS,
                                        index=MEMORY_KINDS.index(record['kind']), format_func=partial(_category_label, labels=kinds))
                new_title = st.text_input(label('Edit title', 'ویرایش عنوان'), value=record['title'], max_chars=200)
                new_body = st.text_area(label('Edit note', 'ویرایش یادداشت'), value=record['body'], max_chars=20000, height=220)
                update = st.form_submit_button(label('Save revision', 'ذخیره نسخه'), disabled=not bool(actor.strip()))
            if update:
                try:
                    store.update(selected, expected_version=version, kind=new_kind, title=new_title,
                                 body=new_body, actor=actor)
                    st.rerun()
                except Exception as exc:
                    st.error(redact_exception(exc))
            with st.expander(label('Delete note', 'حذف یادداشت')):
                confirmed = st.checkbox(label('Confirm deletion of this revision', 'حذف این نسخه را تأیید می‌کنم'), key=f'memory_delete_{key}')
                if st.button(label('Delete local note', 'حذف یادداشت محلی'), key=f'memory_delete_button_{key}',
                             disabled=not confirmed or not bool(actor.strip())):
                    try:
                        store.delete(selected, expected_version=version, actor=actor)
                        st.rerun()
                    except Exception as exc:
                        st.error(redact_exception(exc))
    else:
        st.caption(label('No matching notes.', 'یادداشت منطبقی وجود ندارد.'))
    st.warning(label('Export contains private notes. Deletion affects the active store, not existing exports, backups or forensic copies.',
                     'خروجی شامل یادداشت‌های محرمانه است. حذف فقط مخزن فعال را تغییر می‌دهد، نه خروجی‌ها، پشتیبان‌ها یا نسخه‌های قابل بازیابی.'))
    st.download_button(label('Export project memory (JSON)', 'خروجی حافظه پروژه (JSON)'),
                       store.export_json(), file_name='research-memory.json', mime='application/json',
                       key=f'memory_export_{scope}', disabled=not rows)
