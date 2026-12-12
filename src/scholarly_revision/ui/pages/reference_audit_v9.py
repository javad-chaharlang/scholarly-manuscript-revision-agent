from __future__ import annotations
from pathlib import Path
import streamlit as st
from scholarly_revision.ui.components.studio import empty_state, kpis, load_json, page_header, state_banner
from scholarly_revision.ui.pages.input_files_v9 import render_evidence_inventory
from scholarly_revision.services.linked_support_service import reference_records
from scholarly_revision.ui.pages.scientific_qa_v9 import manuscript_report_current

def render(orchestrator, project_root, actor) -> None:
    page_header('Reference Audit', 'Structural citation and bibliography checks with explicit verification boundaries.',
                icon=':material/library_books:')
    state_banner(orchestrator, project_root); root = Path(project_root)
    with st.expander('Evidence and reference inventory', expanded=True):
        render_evidence_inventory(root)
    report = load_json(root / 'audit' / 'scientific_qa_report.json', {})
    if not report: empty_state('Reference audit not run', 'Run Scientific QA to populate structural findings.'); return
    if not manuscript_report_current(root, report):
        st.warning('Recorded citation findings may be stale. Rerun Scientific QA on the current manuscript versions.')
    try:
        requested = sum(bool(record.requested_by_comment_ids) for record in reference_records(root).values())
    except (OSError, ValueError, RuntimeError):
        requested = '—'
    issues = [i for i in report.get('issues', []) if i.get('category') in {'REFERENCE', 'CITATION'}]
    ref = report.get('auditor_summaries', {}).get('REFERENCE', {})
    cit = report.get('auditor_summaries', {}).get('CITATION', {})
    kpis([('Total references', ref.get('total_reference_count', 0), None),
          ('Cited references', len(cit.get('cited_reference_numbers', [])), None),
          ('Uncited references', sum(i.get('issue_id', '').startswith('REF-UNCITED') for i in issues), None),
          ('Missing numbers', sum('MISSING' in i.get('issue_id', '') for i in issues), None),
          ('Duplicates', sum('DUPLICATE' in i.get('issue_id', '') for i in issues), None),
          ('Unverified records', sum('UNVERIFIED' in i.get('issue_id', '') for i in issues), None),
          ('Reviewer-linked references', requested, 'Count of records linked to reviewer comments in the registered reference inventory.')])
    st.info('DOI strings are checked structurally only. No external DOI or bibliographic validation is claimed.',
            icon=':material/info:')
    query = st.text_input('Search citation and bibliography issues', icon=':material/search:')
    filtered = [i for i in issues if not query or query.casefold() in str(i).casefold()]
    st.dataframe(filtered, hide_index=True)
    st.caption('Structural findings and recorded bibliographic verification are separate checks.')
