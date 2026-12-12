# EJRIS execution status

Architecture authority: [EJRIS_ARCHITECTURE_V1.md](EJRIS_ARCHITECTURE_V1.md). Implementation map: [EJRIS_CODE_MAPPING.md](EJRIS_CODE_MAPPING.md). Development branch: ejris/stabilization-v0.6; [draft PR #1](https://github.com/javad-chaharlang/EJRIS/pull/1).

## M0 — baseline stabilization (open)

Evidence recorded 2026-12-06. Results below belong to exact revisions, not all subsequent commits.

| Commit | Change | Recorded CI evidence |
| --- | --- | --- |
| df1ae99 | Architecture synchronization | Both Python versions: 229/231 passed; two UI rerun failures. [Run](https://github.com/javad-chaharlang/EJRIS/actions/runs/47642716883) |
| 7426062 | Scope uploads, validate paths and archive limits, add actual browser regression | Both Python versions: 241/241 passed; browser failed workspace selection. [Run](https://github.com/javad-chaharlang/EJRIS/actions/runs/47643433189) |
| a226b12 | Preserve replaced projects; registry and exact document mutation guards | Both Python versions: 246/246 passed; browser still failed. [Run](https://github.com/javad-chaharlang/EJRIS/actions/runs/47643633534) |
| 4dbec76 | Resolve navigation before shared widgets, persist project selection | Browser: 1 passed (workspace/language/new browser session); Python regression failed on a nonserializable local formatter. [Run](https://github.com/javad-chaharlang/EJRIS/actions/runs/47643764246) |
| 48a1344 | Replace local formatter with top-level serializable function and primitive label map | Python 3.11: 246 passed; Python 3.12: 246 passed; real Chromium: 1 passed. [Run](https://github.com/javad-chaharlang/EJRIS/actions/runs/47643964909) |

The three CI jobs passed on the same head `48a13442e4b618a3cd53045e965cb2a025c8ed19`. The public development snapshot is available at [this immutable source tree](https://github.com/javad-chaharlang/EJRIS/tree/48a13442e4b618a3cd53045e965cb2a025c8ed19). M0 remains open: confidentiality/history audit and full recovery/acceptance evidence are not yet complete. The changed-file inventory contains source, tests, schemas and documentation; no new binary research artifacts were identified. This is not a content/history confidentiality certification. Do not merge while the evidence is incomplete. No production or final MVP release is claimed.

## Remaining architecture gates

- M1: W01–W12 complete with supported deterministic operations, evidence and approvals, guarded manual fallback for complex objects, full synthetic end-to-end output validation.
- M2: working minimal reusable core/skill/provider/storage contracts, initial local memory, one independent domain-pack example; no empty skeletons.
- M3: validated installation, recovery, private pilot and human visual/final QA; publish limitations and release only after required approvals.

For each iteration: inspect exact head and CI, identify a concrete defect, implement a small tested change, verify the next CI, record evidence, then advance. Never claim completion from source inventory alone. Public code and anonymous synthetic fixtures only. Do not expose private inputs or weaken approval gates. No live model calls in CI.

## UI iterations (L1/L2, G2/G3)

- `3b0f54f`: dashboard hierarchy, localized privacy, compact project context and visual artifact capture. [CI](https://github.com/javad-chaharlang/EJRIS/actions/runs/47645197766): 246 passed on each Python version, 1 real browser test passed. [Synthetic screenshots](https://github.com/javad-chaharlang/EJRIS/actions/runs/47645197766/artifacts/15986056347) uploaded; visual inspection not yet certified.
- `7e7835b`: comment-centric review workspace and stale snapshot validation. [CI](https://github.com/javad-chaharlang/EJRIS/actions/runs/47646474778): 251 passed on each Python version, 1 real Chromium test passed. Visual inspection, complete approval interaction tests and remaining M0/M1 gates are open.

## Repository identity

The existing repository was renamed to [EJRIS](https://github.com/javad-chaharlang/EJRIS), retaining the same repository ID, branches, history and PR #1. Project identity: Extensible Research Intelligence System. Python distribution and import names remain unchanged for compatibility. The rename is not a software release.

## M0 recovery and confidentiality increment

- `65a73c5`: repository rename synchronization. [CI](https://github.com/javad-chaharlang/EJRIS/actions/runs/47657458056): 251 passed on each Python version; 1 browser test passed.
- Next increment: revalidate recovered drafts at restore time, replace stale form state, return to required uploads if missing, prevalidate cleanup identities; add offline public-history hygiene job. The audit checks reachable refs, restricted paths, pinned fixture identities and selected credential signatures without printing matched content. This is not exhaustive secret detection or manual fixture content certification. [CI at ee67596](https://github.com/javad-chaharlang/EJRIS/actions/runs/47678831983): 257 passed on each Python version, 1 Chromium test passed; public-history hygiene passed (34 commits, 509 unique path/object pairs, zero findings in implemented rules). UTF-16 BOM text support corrected the initial false positive. Manual fixture-content and visual checks remain open.

## W07 document integrity increment

Clean-copy generation preserves original OPC members and validates exact permitted marking changes, restores recorded author highlight colors, refuses overwriting existing copies, and blocks QA for unauthorized package differences. Version UI exposes recorded package verification separately from text checks. [CI at b30858c](https://github.com/javad-chaharlang/EJRIS/actions/runs/47700612804): 260 passed on both Python versions, 1 Chromium test passed, public-history hygiene 35 commits / 516 path-object pairs / zero findings. Compatibility of legacy independently resaved copies and visual rendering require review.

## W05–W10 governed drafting and QA increment

Lock prepared action identity, target, operation, highlight and manual-handling policy at draft import; reject imported approval/application state. Refuse mixed-format paragraph replacement, publish staged/reopened DOCX without overwrite, and expose recorded QA findings and current manuscript hash status in the UI. Added synthetic negative/positive regressions. [CI at 865f5d0](https://github.com/javad-chaharlang/EJRIS/actions/runs/47701047157): 268 passed in both Python versions, 1 Chromium test passed, 36 commits / 523 path-object pairs / zero history findings. The manual path for complex objects and actual QA interaction/visual acceptance remain open.

## W05–W07/L6 linked support increment

Resolve draft evidence/reference IDs from project-local registries, reject unknown/duplicate/unrelated IDs, expose linked status in comment review, and bind approved support metadata hashes to G3 before mutation and response preparation. Registry verification flags are recorded author assertions, not independent source-file, bibliographic or scientific verification. Legacy packages with linked support require renewed approval; no-link legacy packets remain compatible for application. Full claim-level evidence and source-file integrity validation are still required. [CI at f3c1b98](https://github.com/javad-chaharlang/EJRIS/actions/runs/47771104213): 271 passed on each Python version, 1 Chromium test passed, 37 commits / 532 path-object pairs / zero history findings.

## W11–W12 response and output integrity increment

Bind response import and verification to current manuscript and project-source hashes; reject stale inputs, changed approved wording, omitted verified changes and unrelated actions. Require current response report hashes for download and release. Verify downloadable manuscript aliases against immutable versions. Older response packages lacking the expanded snapshot require regeneration and review. [CI at 75fdc28](https://github.com/javad-chaharlang/EJRIS/actions/runs/47771935891): 274 passed on each Python version; browser and history scan passed. Full end-to-end governed release and human visual review remain open.

## Modern Studio and product showcase

[CI at ffa61b4](https://github.com/javad-chaharlang/EJRIS/actions/runs/47786011218): 275 passed on each Python version, one Chromium test passed, 43 commits / 553 path-object pairs / zero history findings. The approved public design image is not yet present in main; this does not block software development. Next increment: modern five-stage wizard, scoped validation and actual synthetic browser upload test; [CI at 7b84240](https://github.com/javad-chaharlang/EJRIS/actions/runs/47790659537): 276 passed on both Python versions, two Chromium tests passed, 44 commits / 560 path-object pairs / zero findings.

## Revision Studio increment

Actual comment-package metrics, wrapped response preview and explicit linked-draft selection; synthetic browser test for the approval workspace. [CI at df5fb18](https://github.com/javad-chaharlang/EJRIS/actions/runs/47819361545): 277 passed on each Python version, three Chromium tests passed, 45 commits / 566 path-object pairs / zero findings. Complete interaction coverage, RTL and visual acceptance remain open.

## Public showcase and L6 source integrity

The exact approved concept image is now present in main and development, pinned by its Git object identity. [CI at 4dd6a9d](https://github.com/javad-chaharlang/EJRIS/actions/runs/47821314930): 277 tests passed on each Python version, three Chromium tests passed, 47 commits / 568 path-object pairs / zero findings. Next increment binds declared local evidence source bytes to approval snapshots, exposes a read-only support inventory and suppresses stale QA dashboard metrics. Legacy metadata-only support does not certify a source file. Full claim-level evidence, registry consistency across response workflows, localization and visual acceptance remain open. New CI pending.

### Evidence path classification correction

[CI at 714c137](https://github.com/javad-chaharlang/EJRIS/actions/runs/47822034384): 279 passed and one failed on each Python version; browser and public-history jobs passed. An absolute outside-project path was rejected but incorrectly classified as UNREADABLE because relative_to raised before the containment check. Correct the ordering, classify lexical traversal explicitly, refuse symlink ancestors before resolution, and add regression tests proving rejected paths never reach the hash function. Original failing test remains unchanged. New CI pending.

## QA currency and release gate

[CI at 8944d0b](https://github.com/javad-chaharlang/EJRIS/actions/runs/47823460100): 284 passed per Python version, three Chromium tests passed, 49 commits / 578 path-object pairs / zero findings. Next increment: bind QA to canonical project-local manuscript, manifest, change log and registered input metadata; recheck before direct decision imports, resolution verification and final release. Older reports without a project snapshot require rerun. Standalone CLI registries outside the registered project are not covered by the project-local currency guarantee; source-file content behind experimental records and QA decision-package fingerprints remain open. New CI pending.

## W11 Response Center canonical support

[CI at 2cb628d](https://github.com/javad-chaharlang/EJRIS/actions/runs/47861227383): 288 passed on each Python version, three Chromium tests, 50 commits / 587 path-object pairs / zero history findings. The concurrent push run 47861207106 failed one browser wizard check because two Continue widgets appeared transiently during a file-upload rerun; add a wait for the uploaded filename and unique widget before testing enabled state. Response now uses canonical typed working evidence and manifest input reference registry; legacy alternative reference/evidence files cannot shadow them and must be migrated. Registered results take precedence over legacy result files. Scope verified applied-draft references and approved action/draft evidence to the matching reviewer comment. Bind declared local evidence file hashes/status to the response snapshot, not just registry bytes. Two-column response review and current-verification KPI display. New CI pending. Claim-level verification and formal visual acceptance remain open.

### Response integrity fixture correction

[CI at b5a0b58](https://github.com/javad-chaharlang/EJRIS/actions/runs/47894328334): 289 passed and one failed on both Python versions; three Chromium tests passed; 51 commits / 595 path-object pairs / zero history findings. Failure: the evidence test attempted a second generation of the existing response DOCX, correctly refused by the no-overwrite guard. Introduce optional synthetic fixture setup before initial response generation; verify evidence-byte mutation also prevents release. Add a separate no-overwrite regression that checks letter, package and verification report bytes remain unchanged. Production guard unchanged. Explicit versioned regeneration/recovery of stale responses remains a workflow requirement. New CI pending.


## M0 / L7 / P09 — atomic project-manifest publication

Baseline [4237f8c](https://github.com/javad-chaharlang/EJRIS/commit/4237f8c73e78715f9d7e957c05119275fba30c88): both [push CI](https://github.com/javad-chaharlang/EJRIS/actions/runs/47905713844) and [PR CI](https://github.com/javad-chaharlang/EJRIS/actions/runs/47905797666) passed; logs confirm 291 Python tests per version and three Chromium tests per run, history scan 51/52 commits, 598 unique path/object pairs, zero findings. No confidentiality certification is implied.

The YAML writer previously truncated an existing manifest before serialization. Publish via a private same-directory temporary file, flush/fsync, then atomic replacement; refuse a symlink destination and remove temporary files on handled failure. Regression tests inject partial serialization, fsync and replacement failures, check byte preservation and typed reload, and verify retry. UI impact: existing Wizard creation error handling receives the same OSError category; no new controls, approval decisions, or EN/FA strings. This does not prove power-loss durability of directory entries, multi-file transaction recovery, or full visual acceptance. New CI pending. Next: inspect exact new SHA and CI; continue state/audit reconciliation and versioned W11 recovery.


## M0 — validate state and audit before persistence

Baseline 72725f00: push CI 47949939073 and PR CI 47949947106 both green (295 tests per Python version, 3 Chromium tests each; 601 path/object pairs, zero automated history findings). Construct and validate the audit event before writing state in all four operations; validate proposed state instead of unchecked model_copy updates. Five synthetic regression cases cover rejected details, empty blockers and invalid initialization, preserving bytes and retry sequence. No UI controls or approval policy changed; existing validation errors remain, EN/FA and RTL unchanged. This is validation atomicity only, not a two-file crash transaction or concurrency guarantee. New CI pending; next inspect exact SHA, then address interrupted state/timeline writes and versioned W11 recovery.

## Agent Monitor — context identity and queued artifact integrity

Baseline a4e56aa: PR/push CI 48001907198 / 48001902827 successful; 300 Python tests per version, three Chromium tests, 53 commits / 604 path-object pairs / zero history findings. Read and hash context from one byte snapshot; check identity and prepared hash at approval and queue, bind the UI confirmation to the reviewed hash, and recheck saved context, prompt and schema before provider detection. Add six synthetic negative regressions. Project-scoped creation controls and task counts in Agent Monitor. No new automatic transmission or import authorization. Direct API callers without a displayed fingerprint still check the prepared hash; full transaction locking, immutable task-purpose approval, schema use-time race protection, output import snapshot and visual acceptance remain open. New CI pending.

## L6 — initial project research memory

[CI at 98bef17](https://github.com/javad-chaharlang/EJRIS/actions/runs/48003552721): both runs green, 306 Python tests per version, three Chromium tests, 55 commits / 611 path-object pairs / zero history findings. Add a real project-local SQLite note store, standard-library only, with explicit author-controlled create/edit/delete/export, casefold text search, categories and optimistic revision conflict checks. No creation on empty read; refuse source repository, symlinked working directories, nonregular or multiply linked database/sidecars. Add bilingual System navigation and a project-scoped memory page with explicit delete confirmation. No agent retrieval/transmission, automatic ingestion, cross-project transfer or evidence authority. Logical deletion and SQLite secure_delete are not forensic erasure or removal of exports/backups. Other four memory scopes, domain packs, import policy, database recovery/concurrency stress and visual/browser acceptance remain open. New CI pending.


### Memory UI serialization repair

Baseline edb0709: push CI 48012537867 and PR CI 48012545291 both failed (314 passed, 3 failed per Python version; three Chromium tests each; 620 path/object pairs, zero history findings). All failures trace to local lambda formatters retained by Streamlit AppTest under enforced serializable session state. Replace all three category formatters with a module-level function and pickle-compatible partial binding of localized string dictionaries. Preserve category IDs, EN/FA labels, project isolation, existing tests and serialization enforcement. Add two pickle round-trip regressions. New CI pending; next verify exact SHA and resume M0 state/audit recovery. Visual acceptance and full memory interaction browser coverage remain open.

## M2 increment — executable integration of declarative skill registration

Baseline 7b7282c: push/PR CI 48018363767 / 48018373791 successful; 319 Python tests per version, three Chromium tests, 57 commits / 623 path-object pairs / zero history findings. Introduce actual `src/ejris/core` SkillManifest and SkillRegistry with strict identifiers, semantic versions, compatible core API, immutable declarations, mandatory governance and explicit local registration. Ship the manuscript manifest as package data, wire it into existing task creation/queue and Agent Monitor task inventory, and require exact task coverage of the existing adapter. Independent anonymous checklist registration demonstrates generic registry reuse, not execution of a new workflow. No dynamic module loading, plugin execution or grant of permissions. Existing task/approval/workspace schema unchanged. Thirteen new contract tests; new CI pending. Generic workflow execution, provider/storage ports, domain pack, full manifest-version binding to runs and acceptance gates remain open. M0/M1 still have outstanding recovery and E2E/visual requirements; this increment is not an M2 or release certification.

## M2 increment — provider-neutral execution port

Baseline e4235b8: push CI 48022068321 passed; PR CI 48022076641 had 332 Python tests passed per version, 58 commits / 635 path-object pairs / zero history findings, but one browser test failed again on transient duplicate Continue buttons. Use stage-keyed locator and enabled/disabled filtering; preserve both missing-input negative checks and actual stage navigation. Introduce `ModelProvider`, `ProviderCapabilities`, `ProviderResult`, `ProviderError` and explicit in-process `MockProvider` in reusable core. Adapt existing Codex bridge through `CodexProvider` and call the port from the governed worker; retain existing CLI bridge tests and legacy run fields. Record provider receipt with actual provider identity and synthetic flag; validate output against the already checked schema in memory. Five new worker regressions cover successful offline review, malformed output, timeout, cancellation and no background fallback. No automatic provider selection, remote call, or approval bypass; mock is a trusted test double, not a UI-selectable scientific provider. Provider-specific schema-file use-time race, full provider/skill version binding before approval, process isolation, real offline scientific model and visual acceptance remain open. New CI pending.

## M2 increment — governed domain guidance

Baseline ae399eb: push and PR CI 48039673750 / 48039687966 passed; 337 Python tests each, three Chromium tests each, 59 commits / 646 path-object pairs / zero history findings. Add reusable declarative DomainPack/DomainRegistry and three packaged checklists: general science, AI/ML and quantum computing. Optional per-context selection in Agent Monitor, default none. Snapshot exact version/checklist inside reviewed context and prompt; approval/queue/prompt build refuse changed or unregistered packs. Reserve guidance key against custom payload impersonation. No automatic memory retrieval, scientific evidence authority, executable extensions or cross-project transmission. Twelve new tests; new CI pending. Domain checklists are authored generic review guidance, not independently validated field-specific scientific criteria or automated scientific QA. Full bilingual content, browser interaction and end-to-end/visual acceptance remain open.

## L6 increment — explicitly selected memory retrieval

Baseline 8413385: push and PR CI 48040901687 / 48040913122 successful; 349 tests per Python version, three Chromium tests, 60 commits / 659 path-object pairs / zero history findings. Resolve selected memory IDs and exact revisions in a single parameterized SQLite query against the active project only. Bound selection to three notes and 12,000 source characters; redact title/body and omit actor/time metadata. Include only explicitly selected notes in approved context; reject reserved-key impersonation. Check selected revisions and redacted content before approval, queue, worker preflight and provider invocation; unrelated note changes do not invalidate approved context. Agent Monitor supports optional version selection, freshness warnings, and disabled stale actions. Six new regression cases; new CI pending. No automatic ingestion, cross-project reuse, scientific evidence authority, or external request in tests. Existing approved historical prompts/backups are not erased by memory deletion. Final TOCTOU gap and broader context-source/approval binding, multi-scope memory, visual and E2E acceptance remain open.

## M2 increment — reusable workflow state policy

Baseline 9b89ddd: push/PR CI 48075157055 / 48075171358 passed, 367 Python tests per version, five Chromium tests, 66 commits / 694 path-object pairs / zero automated history findings. Earlier memory selection and release/download/restart corrections are included in this baseline. Introduce immutable provider/domain-independent WorkflowDefinition validating state identities, edge coverage, terminal reachability, explicit blocking and exact prior-state resume. Existing manuscript graph now composes this core and ProjectStateService uses it for persisted transitions; navigation shares the state ordering. Preserve normal graph and intentional rework edges. Fix NEW blocking/resume inconsistency; require explicit block command, not direct transition into BLOCKED. Audit Timeline shows read-only structural targets, not authorization. Twelve new tests including independent checklist graph, invalid graphs and persistent recovery. New CI pending. This is a state-policy extraction, not a fully generic task executor, dependency scheduler, crash transaction or scientific approval mechanism. M0/M1/M2/M3 gates remain open where not independently certified.

## M2 increment — governed task dependencies

Baseline 07d209b: push/PR CI 48149331357 / 48149346614 successful; 387 tests per Python version, six Chromium tests, installed wheel smoke, 73 commits / 732 path-object pairs / zero automated history findings. Earlier release publication/recovery and installed-launcher corrections are included. Add reusable immutable TaskDependencyGraph and explicit same-project prerequisite selection in Agent Monitor, default empty. Validate transitive dependency graph at creation, reject unknown/foreign/cyclic prerequisites, require recorded IMPORTED task/run plus passing validation and explicit import approval before context preparation, approval, queue and worker invocation. Store prerequisite run identity snapshot in local context manifest only, never automatically transmit prerequisite output. Retry retains dependencies; no automatic execution or replacement of failed prerequisite IDs. Twelve new tests; new CI pending. Existing recorded import status is not independent proof of scientific validity or destination artifact integrity. General-purpose durable scheduler, transaction locking, complete approval-source binding, retry substitution policy, advanced memory scopes and visual/E2E acceptance remain open. No merge or release authorization implied.

## Agent output integrity — exact validation and approval binding

Baseline c5e4cff: push/PR CI 48242786774 / 48242793560 successful; 412 tests per Python version, six Chromium tests, Linux and Windows installed-wheel smoke, 81 commits / 781 path-object pairs / zero automated history findings. Earlier storage, queue publication/recovery, native Windows install and anonymous installed-wheel manuscript rehearsal included. Record validated-output and validation-report byte hashes on the run, check both with report normalized output, bind explicit import approval to combined fingerprint and verify its decision receipt. Agent Monitor displays exact JSON with fingerprint-scoped acknowledgement; workflow validates a single output snapshot before handler mutation; mark_imported rechecks. Six regressions for byte tampering before and after approval, stale displayed fingerprint, empty actor, altered receipt, successful staged import and legacy unbound output. Legacy pending runs require a new validation run, not inferred approval. Historical imported runs remain readable. New CI pending. This is not a transaction spanning handler writes, audit event and import state; concurrency/recovery and current source-scientific consistency still need review. No external model request or private data in tests.

## M2 increment — context currency at output gates

Baseline `457fbbec`: [PR CI 48250811487](https://github.com/javad-chaharlang/EJRIS/actions/runs/48250811487) successful. Issue #2 increment: validate exact task/queued context bytes, identity, policy, selected domain/memory and prerequisite snapshot, contained non-symlink source hashes at review/approval and before import handlers. Reject stale or missing context without renewing approval. Eight synthetic negative cases plus existing unchanged-context positive rehearsal. Historical imported runs remain readable. Post-handler receipt check intentionally does not repeat source currency checks because handlers may update those sources. This is preflight, not a transaction, and does not prove independent scientific accuracy or prevent concurrent source mutation. CI on the new head pending; crash-safe import and final acceptance remain open.

## W11 recovery evidence — after response DOCX publication

Baseline `99e67981`: exact [draft PR CI](https://github.com/javad-chaharlang/EJRIS/actions/runs/48812714799) passed on Python 3.11/3.12 (458 tests each), eight Chromium checks, and Linux/Windows installed-wheel smoke. That runtime publishes a complete response DOCX without overwrite and atomically replaces a validated workbook; neither is a transaction spanning the document, workbook, report, and workflow state.

The synthetic Orchestrator regression here interrupts the workbook save after Generate published the DOCX and its generation report. The previous workbook and the new, readable DOCX survive. The project is still in Response Preparation; Generate cannot overwrite the letter. After the failure condition is removed, the existing Verify response action checks the exact DOCX, refreshes the workbook and moves to unsigned Visual QA. It records verification, not a fabricated successful generation event. The current report hashes match; no human QA or release approval is written. This covers that specific interruption, not all transaction boundaries, concurrent writers, desktop Office, or the private pilot. User-facing controls and production code are unchanged.

## Response Letter Center — keep reviewer selection valid

The single-select reviewer segment permitted deselection. The framework deserializes this to no value; the exact Response Letter Center renderer then built an empty comment list and raised `StopIteration` before showing Verify. The fix requires a selection and safely uses the first visible reviewer for a stale/empty value. This is navigation only: it does not change available Orchestrator actions, scientific decisions, or approvals. A Chromium regression presses the current reviewer segment in the installed Studio flow, checks the response remains visible, and performs normal verification into unsigned Visual QA using only the anonymous test fixture. The local focused render probe used the real Streamlit deselection serializer; the hosted browser check has not yet run for this increment.


## M0 / P01 / L1 — fail-closed artifact download preparation

Baseline `da55fb7241e3148bb7d85148bb425ce86f0609b5`: [push CI 48957225392](https://github.com/javad-chaharlang/EJRIS/actions/runs/48957225392) and [PR CI 48957230345](https://github.com/javad-chaharlang/EJRIS/actions/runs/48957230345) completed successfully. Six PR job logs confirm 478 tests per Python version, 12 Chromium tests, Linux/Windows installed-wheel smoke, and 102 commits / 879 path-object pairs / zero automated history findings. The approved preview blob `11800ec5fed1044d6d6c69b5e541f6bc79751620` matches main, development and the exact history allowlist.

The shared Studio download helper previously read and passed real artifact bytes to Streamlit even when a caller had disabled the control (for example a stale verification). It also allowed an OSError during reads to escape and abort rendering. Disabled controls now perform no file inspection or read, and receive only empty bytes. Missing/unreadable artifacts stay disabled; read errors show a generic EN/FA warning without the exception text. Valid enabled downloads retain exact file bytes. Five synthetic regression cases cover these behaviors. A local isolated pytest probe (Python 3.13, exact helper body, mocked widgets; not a full Streamlit run) reproduced three failures on the old body and passed all five on the corrected body. No approval or release gate is relaxed. New exact-SHA CI pending. This change does not certify Streamlit media URL revocation, enabled-path containment, complete transaction recovery, visual acceptance or private pilot. Next: verify CI, review state/timeline interruption recovery and enabled download path policy.
