'''Professional shared shell for the local revision workspace.'''
from __future__ import annotations

from datetime import datetime
import os
from html import escape
from pathlib import Path
from typing import Any, Mapping

import streamlit as st

from scholarly_revision.services.config_loader import load_project_manifest
from scholarly_revision.services.project_state_service import ProjectStateService
from scholarly_revision.ui.i18n import LANGUAGES, status_label, t
from scholarly_revision.ui.layout import abbreviate_path, state_progress, workflow_step_states
from scholarly_revision.ui.state import redact_exception

def _privacy_badges() -> None:
    with st.container(horizontal=True):
        st.badge(
            t('local_confidential', st.session_state),
            icon=':material/save:', color='green',
        )
        st.badge(
            t('ai_transmission_approval', st.session_state),
            icon=':material/privacy_tip:', color='orange',
        )


def _sync_language() -> None:
    selected = st.session_state.get('ui_language_selector')
    if selected in LANGUAGES:
        st.session_state['ui_language'] = LANGUAGES[selected]


def render_sidebar_brand() -> None:
    with st.sidebar:
        brand = st.empty()
        _privacy_badges()
        current_code = st.session_state.get('ui_language', 'en')
        current_name = next(
            (name for name, code in LANGUAGES.items() if code == current_code),
            'English',
        )
        st.session_state['ui_language_selector'] = current_name
        selected = st.segmented_control(
            t('language', st.session_state),
            list(LANGUAGES), key='ui_language_selector',
            on_change=_sync_language,
        )
        st.session_state['ui_language'] = LANGUAGES.get(selected or current_name, 'en')
        brand.markdown(f"## :material/menu_book: EJRIS\n{t('product', st.session_state)}")


def render_sidebar_project_context(
    selected: Any | None, orchestrator: Any | None,
) -> None:
    with st.sidebar:
        if selected is None or orchestrator is None:
            with st.container(border=True, key='srs_privacy_panel'):
                st.markdown('**:material/shield_lock: ' + t('privacy_panel', st.session_state) + '**')
                st.caption(t('privacy_notice', st.session_state))
            st.caption(t('getting_started_hint', st.session_state))
            return
        root = Path(selected.project_root)
        record = ProjectStateService(root).load()
        data = orchestrator.dashboard(root)
        progress = state_progress(record.state, record.blocked_from)
        state_label = status_label(record.state, st.session_state)
        st.badge(
            state_label,
            color='red' if record.state.value == 'BLOCKED' else 'blue',
        )
        completion = t('workflow_position', st.session_state)
        st.progress(progress, text=f'{completion} | {progress}%')
        next_label = t('next_action', st.session_state)
        next_value = data.get('next_recommended_action', record.next_required_action)
        st.caption(f'**{next_label}:** {next_value}')
        blocker_count = len(data.get('blockers') or [])
        st.metric(t('blockers', st.session_state), blocker_count, border=True)


def render_sidebar_system_controls(
    page_handles: Mapping[str, Any], *, active_page: str,
    application_version: str,
) -> None:
    with st.sidebar:
        controls = t('system_controls', st.session_state)
        st.markdown(f'### {controls}')
        settings = page_handles.get('settings')
        if settings is not None:
            st.page_link(
                settings, label=t('settings', st.session_state),
                icon=':material/settings:',
            )
        workspace = str(st.session_state.get('workspace_root', '')).strip()
        if st.button(
            t('open_workspace', st.session_state),
            icon=':material/folder_open:',
            disabled=not bool(workspace),
            key='open_workspace_folder',
        ):
            try:
                os.startfile(str(Path(workspace).resolve()))
            except (AttributeError, OSError, ValueError) as exc:
                st.error(redact_exception(exc))
        if st.button(
            t('refresh_project', st.session_state),
            icon=':material/refresh:',
            key='refresh_project',
        ):
            st.rerun()
        st.badge(
            t('saved_locally', st.session_state),
            icon=':material/save:', color='green',
        )
        active_label = t('active_page', st.session_state)
        st.caption(f'{active_label}: {active_page}')
        version_label = t('application_version', st.session_state)
        st.caption(f'{version_label}: {application_version}')


def render_welcome_context(page_handles: Mapping[str, Any]) -> None:
    with st.container(border=True, key='srs_welcome_hero'):
        st.caption('EJRIS  /  ' + t('overview', st.session_state))
        product = t('product', st.session_state)
        left, right = st.columns([3, 1], vertical_alignment='center')
        with left:
            st.markdown(f'# EJRIS · {product}')
            st.markdown(t('value_proposition', st.session_state))
            st.caption(t('welcome_hint', st.session_state))
        with right:
            st.html('<div class="ejris-hero-art" aria-hidden="true"><div class="ejris-art-book book-1"></div><div class="ejris-art-book book-2"></div><div class="ejris-art-book book-3"></div><div class="ejris-art-paper"><i></i><i></i><i></i><b>✓</b></div></div>')
        with st.container(horizontal=True, key='srs_feature_row'):
            for icon, key in [('verified', 'source_grounded'), ('shield', 'local_only'), ('account_tree', 'governed_workflow')]:
                st.badge(t(key, st.session_state), icon=f':material/{icon}:', color='blue')
        actions = (
            ('create_new_project', 'new_project', 'primary', ':material/add:'),
            ('open_existing_project', 'projects', 'secondary', ':material/folder_open:'),
            ('configure_workspace', 'settings', 'secondary', ':material/tune:'),
        )
        with st.container(horizontal=True, key='srs_hero_actions'):
            for label_key, page_key, button_type, icon in actions:
                page = page_handles.get(page_key)
                if st.button(
                    t(label_key, st.session_state),
                    icon=icon,
                    type=button_type,
                    disabled=page is None,
                    key=f'hero_{page_key}',
                ):
                    st.switch_page(page)


def render_project_context(project_root: str, orchestrator: Any) -> None:
    root = Path(project_root)
    manifest = load_project_manifest(root / 'config' / 'project_manifest.yaml')
    record = ProjectStateService(root).load()
    data = orchestrator.dashboard(root)
    progress = state_progress(record.state, record.blocked_from)
    modified = datetime.fromtimestamp(root.stat().st_mtime).astimezone()
    with st.container(border=True, key='srs_context_bar'):
        with st.container(horizontal=True):
            _privacy_badges()
            readiness = str(data.get('release_readiness', 'NOT_EVALUATED'))
            st.badge(
                status_label(readiness, st.session_state),
                color='green' if readiness == 'READY' else 'orange',
            )
        st.markdown(f'## {manifest.manuscript_title}')
        manuscript_label = t('manuscript_id', st.session_state)
        journal_label = t('journal', st.session_state)
        round_label = t('revision_round', st.session_state)
        st.caption(
            f'{manuscript_label}: {manifest.manuscript_id} | '
            f'{journal_label}: {manifest.journal} | '
            f'{round_label}: {manifest.revision_round}'
        )
        state_label = status_label(record.state, st.session_state)
        workflow_label = t('current_state', st.session_state)
        st.progress(
            progress,
            text=f'{workflow_label}: {state_label} | {progress}%',
        )
        next_label = t('next_action', st.session_state)
        next_value = data.get('next_recommended_action', record.next_required_action)
        st.markdown(f'**{next_label}:** {next_value}')
        modified_label = t('last_modified', st.session_state)
        workspace_label = t('workspace_root', st.session_state)
        st.caption(
            f'{modified_label}: {modified:%Y-%m-%d %H:%M} | '
            f'{workspace_label}: {abbreviate_path(root)}'
        )


def render_workflow_stepper(
    record: Any | None, page_handles: Mapping[str, Any],
) -> None:
    st.subheader(t('workflow_overview', st.session_state), anchor=False)
    icons = {
        'complete': ':material/check_circle:',
        'active': ':material/radio_button_checked:',
        'pending': ':material/schedule:',
        'warning': ':material/warning:',
        'blocked': ':material/error:',
    }
    steps = workflow_step_states(record)
    symbols = {'complete': '✓', 'active': '●', 'pending': '', 'warning': '!', 'blocked': '!'}
    items = []
    for index, step in enumerate(steps, 1):
        status = str(step['state'])
        label = escape(t(str(step['label_key']), st.session_state))
        state_label = escape(t(status, st.session_state))
        current = ' aria-current="step"' if status in {'active', 'warning', 'blocked'} else ''
        items.append(f'<li class="ejris-stage {status}"{current}><span class="ejris-stage-dot" aria-hidden="true">{symbols[status]}</span><span class="ejris-stage-name">{index}. {label}</span><small>{state_label}</small></li>')
    with st.container(border=True, key='srs_stepper'):
        st.caption(t('workflow_position', st.session_state))
        st.html('<ol class="ejris-timeline">' + ''.join(items) + '</ol>')
        with st.expander(t('workflow_navigation', st.session_state)):
            with st.container(horizontal=True):
                for index, step in enumerate(steps, 1):
                    status = str(step['state'])
                    page = page_handles.get(str(step['page']))
                    label = f"{index}. {t(str(step['label_key']), st.session_state)}"
                    if step['enabled'] and page is not None:
                        st.page_link(page, label=label, icon=icons[status])
                    else:
                        st.button(label, icon=icons[status], disabled=True, key=f'step_{index}')


def render_application_shell(
    selected: Any | None, orchestrator: Any | None,
    page_handles: Mapping[str, Any], *, overview: bool = True,
) -> None:
    if selected is None or orchestrator is None:
        if overview:
            render_welcome_context(page_handles)
        return
    project_root = str(selected.project_root)
    record = ProjectStateService(project_root).load()
    if overview:
        render_project_context(project_root, orchestrator)
    else:
        # Preserve the workflow map without consuming the editing workspace.
        with st.expander(t('project_workflow_details', st.session_state), expanded=False):
            render_project_context(project_root, orchestrator)
            render_workflow_stepper(record, page_handles)
