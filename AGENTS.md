# Repository Instructions

## Purpose

This repository defines a scholarly manuscript revision system that assists a
senior researcher with source-grounded manuscript revision, reviewer-comment
analysis, revision tracking, quality assurance, and reviewer-response
preparation.

These instructions apply to the entire repository.

## Scientific integrity

- Ground every scientific revision in the source manuscript, verified
  references, supplied experimental records, journal instructions, or an
  explicit author decision.
- Never invent references, citations, results, experiments, methods, claims,
  page numbers, line numbers, section locations, or evidence.
- Do not infer that an experiment, analysis, check, or manuscript change was
  performed merely because it was proposed or drafted.
- Clearly distinguish draft language and unverified results from approved,
  verified, final content.
- Escalate missing evidence, ambiguous reviewer intent, and conflicts among
  manuscript sources to the author. Do not resolve them by speculation.

## Reviewer-comment identity and traceability

- Preserve reviewer comments exactly, except for documented correction of
  encoding artifacts.
- Give every reviewer comment a stable identifier in the form `R1-C01`,
  `R1-C02`, `R2-C01`, and so on.
- Use the revision workbook or project database as the single source of truth.
- Maintain traceability among, at minimum:
  - reviewer-comment identifier and exact comment;
  - interpretation;
  - required action;
  - manuscript change;
  - supporting evidence;
  - highlight color;
  - verification status; and
  - response-letter entry.
- Do not state that a change is complete until it has been applied to the
  manuscript and verified.

## Human approval gates

Obtain explicit human approval before:

- applying manuscript changes, after atomic review of each exact comment,
  editable response, and every linked exact draft;
- accepting or changing novelty claims;
- accepting experimental conclusions;
- accepting statistical interpretations;
- rejecting, declining, or only partially addressing a reviewer request; and
- releasing the final deliverables.

Treat an approval as scoped to the recorded proposal. Request approval again
when the scientific meaning, evidence, or planned response materially changes.
Bind pre-application approval to the source, exact-comment, and complete-draft
hashes; any changed approved draft invalidates the authorization.

## HybridQDL golden reference

Use HybridQDL as the process and output-quality benchmark, never as reusable
scientific prose. For any reviewer/comment count, produce a highlighted and an
equivalent clean manuscript, a professional response letter, a step-by-step
Excel registry, and machine-readable audit records. Preserve researcher
editing and approval before deterministic manuscript mutation.

## Confidentiality and source control

- Keep unpublished manuscripts, reviewer files, experimental results,
  references containing confidential annotations, author information, and
  project workspaces outside Git.
- Commit only code, policies, templates, documentation, and anonymous synthetic
  fixtures.
- Never place secrets, credentials, or real manuscript data in configuration,
  examples, logs, tests, or generated artifacts.

## Document and release quality

- Apply the repository highlight policy exactly.
- Render every Word document and visually inspect all pages before final
  release. Check pagination, tracked or highlighted text, tables, figures,
  equations, captions, references, and cross-references.
- Require exact consistency across the manuscript, revision workbook, and
  response letter. A reviewer-comment status, described change, location,
  highlight, and evidence must agree in all three.
- Block final release while any required approval, integrity check, visual
  inspection, or cross-document consistency check is unresolved.

## EJRIS interface development (L1/L2)

Every workflow or backend change must include a UI impact check: actual state, permissions, errors, empty/loading states, and appropriate controls. Never display fabricated metrics or show an approval as completed based on model output. Keep the existing Streamlit shell, shared design tokens, accessible native controls, and English/Persian localization; scientific content must not be translated automatically. Maintain the primary comment-centric approval workspace. Prioritize a clear action hierarchy, concise project context and progressive disclosure over decorative dashboards. Exercise relevant browser interactions, desktop and narrow viewport layouts, light/dark contrast, RTL and document traceability. Capture screenshots only from anonymous synthetic projects in CI; never publish real project screenshots. Record visual review status and remaining gaps. See docs/EJRIS_UI_DESIGN.md.
