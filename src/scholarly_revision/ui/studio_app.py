'''Scholarly Revision Studio: Phase 9 Streamlit entry point.'''
from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any, Callable

import streamlit as st

from scholarly_revision.models.project_state import ProjectState
from scholarly_revision.services.orchestrator_service import OrchestratorService
from scholarly_revision.services.project_state_service import ProjectStateService
from scholarly_revision.ui.components import render_project_selector
from scholarly_revision.ui.i18n import is_rtl, t
from scholarly_revision.ui.layout_shell import (
    render_application_shell,
    render_sidebar_brand,
    render_sidebar_project_context,
    render_sidebar_system_controls,
)
from scholarly_revision.ui.navigation import PAGE_SPECS, page_available
from scholarly_revision.ui.pages.dashboard_v9 import APPLICATION_VERSION
from scholarly_revision.ui.state import initialize_session, redact_exception
from scholarly_revision.ui.theme import apply_theme


# Compatibility map retained for integrations that predate the System-level
# Agent Tasks workspace. Live navigation is built from PAGE_SPECS below.
PAGES = {
    spec.title: spec.module for spec in PAGE_SPECS if spec.key not in {'agent_tasks', 'knowledge_memory'}
}
V9_PAGE_KEYS = {
    'dashboard', 'new_project', 'input_files', 'reviewer_comments',
    'gap_analysis', 'revision_plan', 'text_approval', 'manuscript_versions',
    'reference_audit', 'scientific_qa', 'response_letter', 'visual_qa',
    'final_release', 'settings',
    'agent_tasks',
}


def _renderer(
    spec: Any, orchestrator: Any, selected: Any, actor: str,
    page_handles: dict[str, Any],
) -> Callable[[], None]:
    def page() -> None:
        module_name = f'{spec.module}_v9' if spec.key in V9_PAGE_KEYS else spec.module
        module = importlib.import_module(
            f'scholarly_revision.ui.pages.{module_name}'
        )
        if spec.project_required and selected is None:
            st.title(t(spec.key, st.session_state), anchor=False)
            st.info(
                t('getting_started_hint', st.session_state),
                icon=':material/folder_off:',
            )
            return
        project_root = selected.project_root if selected else None
        if spec.key == 'dashboard':
            module.render(
                orchestrator, project_root, actor,
                page_handles=page_handles,
            )
        else:
            module.render(orchestrator, project_root, actor)
    page.__name__ = f'page_{spec.key}'
    return page


def _sync_global_context() -> None:
    '''Keep canonical state separate from widget identity across page reruns.'''
    state = st.session_state
    state['actor'] = state.get('global_actor', state.get('actor', ''))
    previous = state.get('workspace_root', '')
    state['workspace_root'] = state.get('global_workspace', previous)
    if state['workspace_root'] != previous:
        state['project_id'] = None
        state['project_root'] = None
        state.pop('global_project_selection', None)


def _resolve_context() -> tuple[Any | None, Any | None, str, str | None]:
    state = st.session_state
    workspace = str(state.get('workspace_root', ''))
    actor = str(state.get('actor', ''))
    if not workspace.strip():
        state['project_id'] = None
        state['project_root'] = None
        return None, None, actor, None
    try:
        service = OrchestratorService(Path(workspace))
        projects = service.registry.list_projects()
        selected = next((p for p in projects if p.project_id == state.get('project_id')), None)
        if selected is None and projects:
            selected = projects[0]
        if selected is not None:
            state['project_id'] = selected.project_id
            state['project_root'] = selected.project_root
        else:
            state['project_id'] = None
            state['project_root'] = None
        return service, selected, actor, None
    except Exception as exc:
        state['project_id'] = None
        state['project_root'] = None
        return None, None, actor, redact_exception(exc)


def _render_context(service: Any, selected: Any, error: str | None) -> None:
    state = st.session_state
    st.sidebar.markdown(f"### {t('project_context', state)}")
    # Canonical values survive even if Streamlit discards a page-scoped widget.
    state['global_actor'] = state.get('actor', '')
    state['global_workspace'] = state.get('workspace_root', '')
    st.sidebar.text_input(t('decision_maker', state), key='global_actor',
                          on_change=_sync_global_context)
    st.sidebar.text_input(t('workspace_root', state), key='global_workspace',
                          help=t('getting_started_hint', state),
                          on_change=_sync_global_context)
    if error:
        st.sidebar.error(error)
    elif service is not None:
        render_project_selector(service)


def main() -> None:
    st.set_page_config(
        page_title='EJRIS | Scholarly Revision Studio',
        page_icon=':material/science:',
        layout='wide',
        initial_sidebar_state='expanded',
    )
    initialize_session(st.session_state)
    orchestrator, selected, actor, context_error = _resolve_context()
    state: ProjectState | None = None
    if selected is not None:
        state = ProjectStateService(selected.project_root).load().state
    grouped: dict[str, list[Any]] = {}
    handles: dict[str, Any] = {}
    group_keys = {
        'Overview': 'overview',
        'Intake & Analysis': 'intake_analysis',
        'Revision': 'revision',
        'Quality Assurance': 'quality_assurance',
        'Release': 'release',
        'System': 'system',
    }
    for spec in PAGE_SPECS:
        if not page_available(
            spec.key, state, project_selected=selected is not None,
        ):
            continue
        page = st.Page(
            _renderer(spec, orchestrator, selected, actor, handles),
            title=t(spec.key, st.session_state),
            icon=spec.icon,
            url_path=None if spec.key == 'dashboard' else spec.url_path,
            default=spec.key == 'dashboard',
        )
        handles[spec.key] = page
        group_label = t(group_keys[spec.group], st.session_state)
        grouped.setdefault(group_label, []).append(page)
    # Establish the current page before rendering any shared widgets. Their
    # callbacks update canonical state before this entrypoint reruns.
    current = st.navigation(grouped, position='top', expanded=True)
    render_sidebar_brand()
    apply_theme(rtl=is_rtl(st.session_state))
    _render_context(orchestrator, selected, context_error)
    render_sidebar_project_context(selected, orchestrator)
    render_sidebar_system_controls(
        handles,
        active_page=current.title,
        application_version=APPLICATION_VERSION,
    )
    render_application_shell(selected, orchestrator, handles,
                             overview=current == handles.get('dashboard'))
    current.run()


if __name__ == '__main__':
    main()
