from __future__ import annotations
from pathlib import Path
import streamlit as st
from scholarly_revision.tools.release_package_builder import (
    read_verified_release_files, zip_verified_release_files,
)
from scholarly_revision.ui.components.studio import banner, empty_state, page_header, state_banner
from scholarly_revision.ui.i18n import t
from scholarly_revision.ui.project_data import release_report
from scholarly_revision.ui.state import redact_exception

def render(orchestrator, project_root, actor) -> None:
    page_header('Final Release', 'Release-control dashboard: every mandatory gate remains authoritative.',
                icon=':material/rocket_launch:')
    state_banner(orchestrator, project_root); root = Path(project_root)
    report = release_report(root)
    readiness = report.get('readiness', 'NOT_READY')
    st.badge(readiness.replace('_', ' ').title(), color='green' if readiness == 'READY' else 'red' if readiness == 'BLOCKED' else 'orange')
    checks = report.get('checklist', {}).get('checks', [])
    if checks:
        st.dataframe(checks, hide_index=True,
                     column_config={'passed': st.column_config.CheckboxColumn('Passed', disabled=True)})
    else: empty_state('Release checklist not evaluated', 'Complete response and visual QA to run final consistency checks.')
    blockers = report.get('blocker_reasons', [])
    warnings = report.get('warnings', [])
    if blockers: banner('blocker', '\n'.join(blockers))
    if warnings: banner('warning', '\n'.join(warnings))
    allowed = orchestrator.available_actions(root); project_id = root.name
    recovering = allowed.get('recover_release_status', False)
    if recovering:
        st.info(t('release_status_recovery_hint', st.session_state))
    if allowed.get('reopen_visual_qa'):
        banner('warning', t('release_stale_visual_hint', st.session_state))
        if st.button(t('release_reopen_visual_button', st.session_state)):
            if not actor.strip():
                st.error(t('release_actor_required', st.session_state))
            else:
                try:
                    orchestrator.reopen_visual_qa(root, actor=actor)
                    st.rerun()
                except Exception as exc:
                    st.error(redact_exception(exc))
    expected = f'RELEASE {project_id}'
    with st.form(f'release_v9_{project_id}', border=True):
        release_name = st.text_input('Immutable release name', value='release_v001')
        maker = st.text_input('Final approver', value=actor)
        confirmation = st.text_input(f'Type exactly: {expected}')
        acknowledged = st.checkbox('I approve this exact evaluated artifact set for final release.')
        # Streamlit form updates arrive only on submit. Gate project state
        # here, then validate the actual submitted values before any mutation.
        submitted = st.form_submit_button(
            t('release_status_recovery_button', st.session_state) if recovering else 'Build immutable release',
            type='primary', disabled=not (allowed['final_release'] or recovering),
        )
    if submitted and not acknowledged:
        st.error(t('release_ack_required', st.session_state))
    elif submitted and confirmation != expected:
        st.error(t('release_confirmation_required', st.session_state).format(expected=expected))
    elif submitted and not maker.strip():
        st.error(t('release_approver_required', st.session_state))
    elif submitted and not actor.strip():
        st.error(t('release_actor_required', st.session_state))
    elif submitted:
        try:
            with st.status('Revalidating gates and building immutable package...', expanded=True):
                orchestrator.final_release(root, release_name=release_name, decision_maker=maker.strip(),
                                           confirmation=confirmation, actor=actor)
            st.success('Immutable release created.'); st.rerun()
        except Exception as exc: st.error(redact_exception(exc))
    packages = sorted((root / 'Submission_Package').glob('release_v*')) if (root / 'Submission_Package').is_dir() else []
    for package in packages:
        with st.expander(package.name):
            try:
                files = read_verified_release_files(package)
            except (OSError, ValueError):
                st.error(t('release_download_blocked', st.session_state))
                continue
            for name, payload in sorted(files.items()):
                st.download_button(
                    f'Download {name}', payload, file_name=name,
                    mime='application/octet-stream', icon=':material/download:',
                    key=f'release_{package.name}_{name}',
                )
            st.download_button('Download complete ZIP', zip_verified_release_files(files),
                               file_name=f'{package.name}.zip', mime='application/zip',
                               icon=':material/folder_zip:', key=f'zip_{package.name}')
