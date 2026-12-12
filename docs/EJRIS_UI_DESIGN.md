# EJRIS Studio — UI/UX baseline

Architecture: [EJRIS Architecture V1.0](EJRIS_ARCHITECTURE_V1.md), L1/L2. Status: initial implementation and acceptance plan; not a visual certification.

## Design direction

Retain the native Streamlit application, navy/indigo/cyan tokens, light and dark themes, readable neutral surfaces, consistent spacing, and reviewer-specific document highlights. Use explicit labels and identifiers independent of color. No external fonts or trackers. Desktop-first for document-intensive tasks, responsive controls for narrow windows.

## Workspace design and acceptance

| Workspace | Target experience | Evidence required |
| --- | --- | --- |
| Overview | Actual project status, next eligible action, compact metrics and workflow map | No invented counts, clear empty state, desktop and narrow screen |
| Projects / intake | Five-step persistent upload wizard, validation and recovery | Upload replacement, restart, invalid input and workspace isolation |
| Revision | Reviewer inventory, exact comment, original text, proposed edits, evidence, response, scoped decisions | Shared actions, stale approval, rejection, missing evidence and exact IDs |
| QA and release | Findings, severity, evidence, document preview and explicit approval | Blockers prevent release; verify all artifacts and versions |
| Knowledge | Project evidence, authorized memory and retrieval only when available | No cross-project exposure; actual capabilities only |
| Settings / agent monitor | Provider availability, permitted context, run status, local storage and language | Explicit external consent; truthful error and cancellation states |

The architecture's six logical workspaces are a target organization; existing routes remain available during migration. Do not expose a placeholder as an operational feature.

## First increment

Brand the existing Studio as EJRIS, localize privacy and missing chrome labels, move inactive shortcuts behind an expander, limit repeated context on task pages, split the metric row and label workflow position as distinct from verified completion. Preserve existing approval gates. Capture actual English/Persian synthetic screenshots in browser CI. Desktop and narrow viewport, dark theme and detailed comment-package interaction tests remain required.

## Definition of done for UI changes

Verify relevant backend and frontend behavior on the same commit, including negative paths. Inspect screenshots at representative widths and both themes; verify keyboard use, RTL, scroll and text readability. Record exact test evidence and visual limitations before integrating. Do not mark visual QA complete merely because browser automation passed.

## Second increment — comment-centric review

Show package coverage and recorded decisions first, allow read-only review of recorded packets, show original and approved text side by side, expose target IDs and highlight category, and restrict authorization selection to eligible non-manual drafts. Form state is scoped to project and review snapshot; a new record requires explicit decision and confirmation. Backend verifies current comment/draft/display identity and the displayed record fingerprint before saving. Existing mandatory exact-text and package gates remain in force. Full evidence explorer, no-change route and browser acceptance for all review decisions are pending.

## Approved modern overview redesign — third increment

The approved dashboard concept is a visual direction, not a source of project data. The implementation uses native Streamlit controls and local CSS/HTML only: navy sidebar, locally drawn geometric document illustration, indigo/teal accents, compact responsive metric tiles, a connected eleven-stage workflow rail with explicit state labels, and available actions through the existing guarded page handles. The empty overview uses unavailable markers instead of sample numbers and does not invent a release-readiness percentage. Project analytics are progressively disclosed. EN/FA labels share the same keys; existing workflow and scientific approval rules are unchanged. The five metric categories follow the concept, but verified-response counts are suppressed when the current response-report fingerprint does not match. Release readiness is recorded, not independently certified by the dashboard. Detailed workspace redesigns, visual screenshot inspection and narrow/dark/RTL acceptance remain required. Do not treat this increment as the complete redesign of all pages.

## Modern project intake — fourth increment

Apply the modern EJRIS hero and five-stage responsive rail to the project wizard, with a two-column identity and required upload layout. Previous stage styling indicates navigation position, not validation certification. Continue is disabled until required fields and scoped uploads are valid; final creation requires a nonempty workspace and valid metadata/optional inputs. Explicit privacy confirmation remains mandatory. New EN/FA chrome labels; full field/error translation remains open. Synthetic browser coverage exercises actual wizard navigation and upload gating; CI and visual acceptance pending.

## Fifth increment — Revision Studio

Add actual comment-package metrics, compact selected-comment heading, collapsible decision inventory, readable wrapped response previews, and explicit selection of authorized drafts. The recorded decision is not a fresh authorization. Preserve native forms and backend snapshot validation. Add synthetic real-browser entry into the approval workspace. CI and manual visual review pending.

## Sixth increment — local Evidence Explorer and QA currency

Expose canonical typed evidence and manifest reference records through Input Files and Reference Audit, with real counts and project-scoped search. If an evidence record declares a local source, bind its SHA-256 to the support snapshot and block approval/application on missing, unreadable or out-of-project sources. Metadata-only legacy evidence remains explicitly distinguishable. This proves file identity, not scientific validity. Dashboard QA KPIs are suppressed if current manuscript hashes cannot be verified; reference findings are explicitly marked stale. English explorer labels and visual acceptance remain open. New CI pending.

## Seventh increment — Scientific QA Center

Use a shared backend current-project QA snapshot rather than file existence or a UI-only manuscript hash check. Show unresolved severity counts, suppress stale KPIs, retain recorded findings for inspection and disable stale decision download/import. Release gate also requires current QA. Visual and localization acceptance pending.

## Eighth increment — Response Letter Center

Separate historical responses from a current passing verification; use real counts, two-column exact comment and author-response previews, expandable traceability and scoped read-only widgets. Canonical support records and source bytes are checked by backend. Legacy registries need migration. No change to external transmission approvals. CI and visual acceptance pending.

## Agent Monitor increment

Show project-specific recorded, active, human-review and imported task counts. Scope creation and selection widgets to the project; display task purpose, retry instruction and exact context fingerprint. Review checkbox is scoped to the current context snapshot. No provider execution is initiated by passive review. Backend rejects changed queued artifacts. Visual and localization acceptance pending.

## Knowledge & Memory Center — initial local implementation

System navigation includes a bilingual project-only note workspace with count metrics, category/search filters, explicit create/edit/delete and JSON export. Form identity is scoped to project and record revision. Notes are not evidence and are not automatically provided to agents. No vector or external retrieval. Full responsive visual acceptance remains pending.

### Registered skill inventory

Agent Monitor displays the installed manuscript skill identity, manifest version, core API and declared capability list; semantic task options come from the validated adapter manifest. A declaration is not a permission grant or scientific approval. EN/FA inventory labels added; full visual review pending.
