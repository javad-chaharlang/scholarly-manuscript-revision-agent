from __future__ import annotations
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
import streamlit as st
from scholarly_revision.models.release import MANUAL_VISUAL_QA_ARTIFACTS
from scholarly_revision.ui.components.studio import banner, page_header, state_banner
from scholarly_revision.ui.state import redact_exception

def render(orchestrator, project_root, actor) -> None:
    page_header('Visual QA', 'Explicit human inspection of every required deliverable.',
                icon=':material/visibility:')
    state_banner(orchestrator, project_root); root = Path(project_root)
    artifacts = {name: root / 'outputs' / name for name in MANUAL_VISUAL_QA_ARTIFACTS}
    missing = [
        name for name, path in artifacts.items()
        if not path.is_file() or path.is_symlink() or path.parent.is_symlink()
    ]
    if missing:
        banner('blocker', 'MANUAL_VISUAL_QA_REQUIRED · Missing artifacts: ' + ', '.join(missing)); return
    banner('warning', 'MANUAL_VISUAL_QA_REQUIRED remains active until every current artifact has an explicit decision.')
    allowed = orchestrator.available_actions(root)
    snapshots = {}
    try:
        for name, path in artifacts.items():
            data = path.read_bytes()
            snapshots[name] = (sha256(data).hexdigest(), data)
    except OSError as exc:
        st.error(redact_exception(exc))
        return

    # Bind the draft/confirmation to the displayed and downloadable bytes.
    # If any artifact changes during the review, a new form starts unsigned.
    version = sha256(''.join(digest for digest, _ in snapshots.values()).encode()).hexdigest()
    st.caption('Open these exact local files in Word or Excel. If a file changes, review the new artifact set.')
    for name, (_, data) in snapshots.items():
        st.download_button(
            f'Download {name}', data, file_name=name, on_click='ignore',
            key=f'visual_download_{name}',
        )
    decisions = []
    with st.form(f'visual_qa_v9_{version}', border=False):
        maker = st.text_input('Visual reviewer', value=actor, key=f'visual_maker_{version}')
        for name, (digest, _) in snapshots.items():
            key = f'{name}_{version}'
            with st.container(border=True):
                st.subheader(name, anchor=False); st.code(digest, language=None)
                opened = st.checkbox('Opened successfully', key=f'v9_opened_{key}')
                repair = st.checkbox('Repair warning present', key=f'v9_repair_{key}')
                layout = st.checkbox('Layout acceptable', key=f'v9_layout_{key}')
                highlights = st.checkbox('Highlights verified', key=f'v9_highlights_{key}')
                tables = st.checkbox('Tables and captions acceptable', key=f'v9_tables_{key}')
                equivalence = st.checkbox('Text equivalence confirmed', key=f'v9_equiv_{key}')
                notes = st.text_area('Inspection notes', key=f'v9_notes_{key}')
                decision = st.segmented_control('Explicit decision', ['REJECTED', 'APPROVED'],
                                                default=None, key=f'v9_decision_{key}')
                decisions.append({'artifact_name': name, 'artifact_sha256': digest,
                    'opened_successfully': opened, 'repair_warning_present': repair,
                    'layout_acceptable': layout, 'highlights_verified': highlights,
                    'tables_and_captions_acceptable': tables,
                    'clean_highlight_text_equivalence_confirmed': equivalence,
                    'reviewer_notes': notes, 'decision_maker': maker,
                    'decision_timestamp': datetime.now(UTC).isoformat(), 'decision': decision})
        confirmed = st.checkbox(
            'I personally inspected every artifact and explicitly recorded these decisions.',
            key=f'visual_confirmation_{version}',
        )
        submitted = st.form_submit_button('Record visual-QA decisions', type='primary',
                                          disabled=not allowed['record_visual_qa'])
    if submitted:
        if not confirmed:
            st.error('Explicit inspection confirmation is required.')
            return
        if not actor.strip():
            st.error('Enter a decision maker in the sidebar before recording visual QA.')
            return
        if not all(item['decision'] for item in decisions):
            st.error('Choose an explicit decision for every artifact.')
            return
        try:
            orchestrator.record_visual_qa(root, {'schema_version': 1, 'decisions': decisions}, actor=actor)
            st.success('Visual decisions saved; release consistency was reevaluated.'); st.rerun()
        except Exception as exc: st.error(redact_exception(exc))
