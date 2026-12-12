from __future__ import annotations
from pathlib import Path
from hashlib import sha256
from scholarly_revision.services.linked_support_service import support_inventory
from scholarly_revision.ui.state import redact_exception
import streamlit as st
from scholarly_revision.ui.components.studio import empty_state, page_header, state_banner

def render(orchestrator, project_root, actor) -> None:
    page_header('Input Files · Evidence Explorer', 'Local file identities, evidence records, immutable hashes, and privacy-safe inventory.',
                icon=':material/upload_file:')
    state_banner(orchestrator, project_root)
    rows = orchestrator.file_inventory(project_root)
    with st.expander('Evidence Explorer · Local support registry', expanded=True):
        render_evidence_inventory(Path(project_root))
    if not rows:
        empty_state('No files registered', 'Complete project intake to create a governed inventory.'); return
    st.warning('Original inputs are never overwritten and are not offered for download from this page.',
               icon=':material/lock:')
    st.dataframe(rows, hide_index=True,
                 column_config={'size_bytes': st.column_config.NumberColumn('Size', format='%d B'),
                                'sha256': st.column_config.TextColumn('SHA-256', width='large')})
    with st.container(border=True):
        st.subheader('Privacy boundary', anchor=False)
        st.write('Only file identities and derived metadata are displayed. Full manuscript and reviewer text remain in the selected local project workspace.')


def render_evidence_inventory(root: Path) -> None:
    try:
        rows = support_inventory(root)
    except (OSError, ValueError, RuntimeError) as exc:
        st.error('Support registry cannot be read: ' + redact_exception(exc))
        return
    if not rows:
        empty_state('No support records', 'Add evidence or a reference registry through the existing project workflow.')
        return
    cols = st.columns(3)
    cols[0].metric('Evidence records', sum(i['kind'] == 'Evidence' for i in rows), border=True)
    cols[1].metric('Reference records', sum(i['kind'] == 'Reference' for i in rows), border=True)
    cols[2].metric('Needs support review', sum(not i['verified'] for i in rows), border=True)
    st.caption('Verification is a recorded researcher assertion, not an independent scientific check. A present source is hashed locally; no external lookup is performed.')
    scope = sha256(str(root.resolve()).encode()).hexdigest()[:16]
    query = st.text_input('Search support ID, title or comment', key=f'evidence_query_{scope}')
    pending = st.toggle('Needs review only', key=f'evidence_pending_{scope}')
    filtered = [row for row in rows if (not pending or not row['verified'])
                and (not query or query.casefold() in ' '.join([row['id'], row['title'], *row['comments']]).casefold())]
    if not filtered:
        st.info('No matching support records.')
        return
    st.dataframe(filtered, hide_index=True)
