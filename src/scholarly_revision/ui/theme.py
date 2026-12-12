'''Isolated, static CSS enhancements for the Streamlit shell.'''

from __future__ import annotations

import streamlit as st


_BASE_CSS = '''
<style>
.stApp { overflow-x: clip; }
.stMainBlockContainer { max-width: 1500px; padding-top: 1.25rem; padding-bottom: 2rem; }
.st-key-srs_product_bar { border: 1px solid rgba(100,116,139,.20); border-radius: 14px;
  padding: .6rem .8rem; box-shadow: 0 4px 16px rgba(15,23,42,.06); }
.st-key-srs_context_bar, .st-key-srs_welcome_hero { border-radius: 14px; padding: .45rem .65rem;
  box-shadow: 0 4px 16px rgba(15,23,42,.06); }
.st-key-srs_stepper { border-radius: 12px; padding: .35rem; overflow: visible; }
.st-key-srs_stepper button, .st-key-srs_stepper a {
  min-height: 2.75rem; white-space: normal; font-size: .92rem; line-height: 1.2;
}
.st-key-srs_quick_actions button, .st-key-srs_action_row button { min-height: 2.65rem; }
.st-key-srs_hero_actions button { min-height: 2.8rem; }
[data-testid='stNavigation'] a { border-radius: 8px; font-size: .96rem; font-weight: 500; }
[data-testid='stNavigation'] a:hover { background: rgba(79,70,229,.09); }
[data-testid='stNavigation'] a:focus-visible, button:focus-visible, a:focus-visible {
  outline: 3px solid rgba(37,99,235,.45); outline-offset: 2px;
}
.st-key-srs_blocker { border-inline-start: 5px solid #DC2626; }
.st-key-srs_warning { border-inline-start: 5px solid #D97706; }
.st-key-srs_success { border-inline-start: 5px solid #059669; }
.st-key-srs_info { border-inline-start: 5px solid #2563EB; }
.st-key-srs_exact_comment textarea { font-family: ui-serif, Georgia, serif; }
[data-testid='stMetric'] { min-width: 0; }
[data-testid='stMetricLabel'] { white-space: normal; }
[data-testid='stMetricValue'] { font-variant-numeric: tabular-nums; }
.st-key-srs_welcome_hero h1 { letter-spacing: -.025em; font-weight: 650; }
.st-key-srs_action_row button { min-width: 8rem; }
[data-testid='stExpander'] summary:focus-visible { outline: 2px solid #2563EB; outline-offset: 2px; }
@media (max-width: 900px) {
  .stMainBlockContainer { padding-inline: 1rem; padding-top: .75rem; }
  .st-key-srs_product_bar, .st-key-srs_context_bar,
  .st-key-srs_welcome_hero { padding: .35rem .45rem; }
  .st-key-srs_stepper button { min-height: 3rem; }
  [data-testid='stNavigation'] a { font-size: .92rem; }
}

/* EJRIS Studio modern overview: native controls remain authoritative. */
.stMainBlockContainer { padding-inline: clamp(1rem, 3vw, 2.8rem); }
[data-testid='stSidebar'] { background: linear-gradient(165deg,#0f172a 0%,#15243d 70%,#102b40 100%); }
[data-testid='stSidebar'] h2 { font-size: 1.8rem; letter-spacing: -.04em; }
[data-testid='stSidebar'] [data-testid='stVerticalBlock'] { gap: .8rem; }
.st-key-srs_privacy_panel { background: rgba(99,179,237,.07); border-radius: 14px; }
.st-key-srs_welcome_hero, .st-key-srs_context_bar {
  background: linear-gradient(115deg,rgba(79,70,229,.07),rgba(6,182,212,.035) 75%,transparent);
  padding: clamp(.85rem,2vw,1.55rem); border-radius: 20px;
}
.st-key-srs_welcome_hero h1 { font-size: clamp(1.7rem,2.7vw,2.55rem); line-height: 1.16; font-weight: 750; }
.st-key-srs_hero_actions button { border-radius: 12px; min-height: 3rem; font-weight: 600; }
.st-key-srs_feature_row { gap: .35rem; }
.ejris-hero-art { position: relative; height: 128px; max-width: 230px; margin-inline: auto; }
.ejris-art-book { height: 27px; width: 75%; position: absolute; inset-inline-start: 4%; border-radius: 7px; box-shadow: 0 7px 14px #0f172a20; }
.ejris-art-book::after { content: ''; position: absolute; inset-inline: 12px; top: 5px; height: 2px; background: #ffffff60; }
.book-1 { bottom: 8px; background: linear-gradient(90deg,#0e7490,#22a9b7); }
.book-2 { bottom: 38px; background: linear-gradient(90deg,#4338ca,#818cf8); }
.book-3 { bottom: 68px; background: linear-gradient(90deg,#1d4ed8,#60a5fa); }
.ejris-art-paper { position: absolute; inset-inline-end: 7%; bottom: 8px; width: 48%; height: 113px; transform: rotate(9deg); border: 1px solid #c7d2fe; background: #f8fafc; border-radius: 8px; box-shadow: 0 6px 18px #0f172a22; padding: 18px 10px; }
.ejris-art-paper i { display: block; height: 3px; margin-bottom: 10px; background: #c7d2fe; border-radius: 4px; }
.ejris-art-paper b { position: absolute; inset-inline-end: 8px; bottom: 9px; color: white; background: #0d9488; border-radius: 50%; width: 25px; height: 25px; text-align:center; }
.ejris-review-heading { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:14px 18px; border:1px solid #818cf866; border-radius:14px; background:linear-gradient(110deg,#4f46e512,#0d94880b); }
.ejris-review-heading strong { font-size:1.15rem; }
.ejris-review-heading span { font-size:.85rem; font-weight:600; overflow-wrap:anywhere; }
.ejris-kpi-grid { display:grid; grid-template-columns: repeat(auto-fit,minmax(154px,1fr)); gap: 12px; }
.ejris-kpi { display:flex; align-items:flex-start; gap: .65rem; min-height: 100px; padding: 16px 13px;
  border:1px solid rgba(100,116,139,.23); border-radius:15px; box-shadow:0 3px 12px rgba(15,23,42,.045); background: rgba(79,70,229,.055); }
.ejris-kpi.teal { background:rgba(13,148,136,.065); }
.ejris-kpi.amber { background:rgba(217,119,6,.06); }
.ejris-kpi.rose { background:rgba(220,38,38,.05); }
.ejris-kpi.blue { background:rgba(37,99,235,.055); }
.ejris-kpi-icon { display:grid; place-items:center; flex:0 0 30px; height:30px; border-radius:9px; color:#4338ca; background:#e0e7ff; font-weight:700; font-size:19px; }
.teal .ejris-kpi-icon { background:#ccfbf1;color:#0f766e; }
.amber .ejris-kpi-icon { background:#fef3c7;color:#92400e; }
.rose .ejris-kpi-icon { background:#ffe4e6;color:#9f1239; }
.blue .ejris-kpi-icon { background:#dbeafe;color:#1d4ed8; }
.ejris-kpi-label { font-size:.8rem; line-height:1.3; font-weight:600; }
.ejris-kpi-value { font-size:1.5rem; line-height:1.25; font-weight:750; font-variant-numeric:tabular-nums; overflow-wrap:anywhere; margin-top:7px; }
.ejris-timeline { display:grid; grid-template-columns:repeat(11,minmax(0,1fr)); gap:0; margin:.6rem 0 1rem; padding:0; list-style:none; }
.ejris-stage { display:flex; flex-direction:column; align-items:center; position:relative; text-align:center; padding:0 2px; gap:6px; min-width:0; }
.ejris-stage:not(:last-child)::after { content:''; position:absolute; top:13px; inset-inline-start:50%; width:100%; height:2px; background:#94a3b85c; z-index:0; }
.ejris-stage.complete::after { background:#0d9488; }
.ejris-stage-dot { z-index:1; display:grid; place-items:center; width:28px;height:28px; border:2px solid #94a3b8; border-radius:50%; background:#f1f5f9; color:#0f172a; font-weight:800; }
.ejris-stage.complete .ejris-stage-dot { background:#0f766e;color:white;border-color:#0f766e; }
.ejris-stage.active .ejris-stage-dot { background:#4f46e5;color:white;border-color:#a5b4fc;box-shadow:0 0 0 4px #818cf833; }
.ejris-stage.warning .ejris-stage-dot { background:#b45309;color:white; border-color:#f59e0b; }
.ejris-stage.blocked .ejris-stage-dot { background:#b91c1c;color:white;border-color:#f87171; }
.ejris-stage-name { font-size:.74rem; font-weight:600; line-height:1.3; overflow-wrap:anywhere; }
.ejris-stage small { font-size:.66rem; opacity:.78; }
.st-key-srs_getting_started [data-testid='stVerticalBlockBorderWrapper'], .st-key-srs_recent_grid [data-testid='stVerticalBlockBorderWrapper'] { border-radius:15px; }
@media (max-width: 1100px) {
  .ejris-timeline { grid-template-columns:repeat(6,minmax(0,1fr)); row-gap:18px; }
  .ejris-stage:nth-child(6)::after { display:none; }
}
/* Guided project intake shares the overview visual language. */
.st-key-srs_wizard_hero { padding:1rem 1.3rem; border-radius:20px; background:linear-gradient(115deg,rgba(79,70,229,.08),rgba(6,182,212,.035)); }
.st-key-srs_wizard_body { padding:1rem 1.3rem; border-radius:16px; }
.ejris-wizard-rail { list-style:none; padding:0; margin:.4rem 0; display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:9px; }
.ejris-wizard-stage { display:flex; align-items:center; gap:9px; padding:12px; min-width:0; border:1px solid #94a3b84d; border-radius:12px; background:rgba(100,116,139,.04); font-size:.8rem; overflow-wrap:anywhere; }
.ejris-wizard-stage span { display:grid; place-items:center; flex:0 0 29px; height:29px; border-radius:9px; color:#334155; background:#e2e8f0; font-weight:700; }
.ejris-wizard-stage.active { border-color:#818cf8; background:#818cf81a; }
.ejris-wizard-stage.active span { background:#4f46e5; color:white; }
.ejris-wizard-stage.visited span { background:#ccfbf1; color:#0f766e; }
@media(max-width:1100px) { .ejris-wizard-rail {grid-template-columns:repeat(3,minmax(0,1fr));} }
@media (max-width: 650px) {
  .ejris-wizard-rail {grid-template-columns:repeat(2,minmax(0,1fr));}
  .st-key-srs_wizard_body, .st-key-srs_wizard_hero {padding:.7rem;}
  .ejris-timeline { grid-template-columns:repeat(3,minmax(0,1fr)); }
  .ejris-stage:nth-child(3n)::after { display:none; }
  .ejris-hero-art { display:none; }
  .ejris-kpi-grid { grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; }
  .ejris-kpi { padding:10px; min-height:88px; }
}
</style>
'''

_RTL_CSS = '''
<style>
[data-testid='stMain'] { direction: rtl; }
[data-testid='stMain'] input, [data-testid='stMain'] textarea, [data-testid='stMain'] [data-testid="stDataFrame"] { direction: ltr; text-align: left; }
[data-testid='stMain'] .stMarkdown, [data-testid='stMain'] label, [data-testid='stMain'] button { text-align: right; }
</style>
'''

_RTL_ENHANCEMENT_CSS = '''
<style>
[data-testid='stSidebar'], [data-testid='stNavigation'] { direction: rtl; }
[data-testid='stSidebar'] .stMarkdown,
[data-testid='stSidebar'] label { text-align: right; }
[data-testid='stMain'] input, [data-testid='stMain'] textarea,
[data-testid='stMain'] [data-testid='stDataFrame'] {
  direction: inherit; unicode-bidi: plaintext; text-align: start;
}
.stApp code { direction: ltr; unicode-bidi: isolate; }
</style>
'''


def apply_theme(*, rtl: bool = False) -> None:
    st.html(_BASE_CSS)
    if rtl:
        st.html(_RTL_CSS)
        st.html(_RTL_ENHANCEMENT_CSS)
