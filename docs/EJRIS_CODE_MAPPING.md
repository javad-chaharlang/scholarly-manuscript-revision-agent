# EJRIS V1.0 — Architecture-to-Code Mapping

**Status:** initial implementation map, 2026-12-06.  
**Target authority:** [EJRIS_ARCHITECTURE_V1.md](EJRIS_ARCHITECTURE_V1.md).  
**Inventory snapshot:** stabilization commit `40255e2eb198a51581a9630fcd74536a9ca80eb0` ([PR #1](https://github.com/javad-chaharlang/EJRIS/pull/1)). Main may not yet include all files below. File presence and static review do not certify runtime behavior.

Paths in the table are relative to `src/scholarly_revision/` unless otherwise noted. Preserve the existing implementation first; do not generate empty parallel packages merely to match the diagram.

| Target | Existing code / source | Decision and gap |
| --- | --- | --- |
| L1 | ui/studio_app.py, ui/layout_shell.py, ui/navigation.py, ui/pages/*_v9.py, ui/i18n.py; scripts/run_app.py | Preserve Streamlit; fix failing state/language tests, verify navigation and restart; consolidate only as needed. |
| L2 | workflows/unified_workflow.py, services/orchestrator_service.py, services/project_registry.py, services/project_workspace.py, services/config_loader.py | Preserve facade and workspace; extract reusable commands and enforce path/ownership boundaries. |
| L3 workflow/state | models/project_state.py, services/project_state_service.py, services/orchestrator_service.py, workflows/* | Audit transitions and recovery; separate generic runtime policy from manuscript workflow. |
| L3 approvals | services/approval_service.py, services/revision_text_approval_service.py, services/comment_approval_service.py (v0.6), models/comment_approval.py (v0.6) | Preserve explicit gates; validate coverage, exact hashes, invalidation, retry, no-change route and release scope. |
| L3 task/run | models/agent_task.py, models/agent_run.py, services/agent_task_service.py, services/agent_run_registry.py, services/agent_worker_service.py | Reuse existing state and persistence; expose minimal task/run contracts and test concurrency/recovery. |
| L4 skill | .agents/skills/manuscript-revision/SKILL.md and references; src/scholarly_revision/agent_prompts/; workflows/ | Keep portable skill; register existing implementation via manifest; add domain-pack and trusted plugin contracts only after baseline passes. |
| L5 semantic | services/agent_context_service.py, services/codex_bridge_service.py, services/agent_output_validation_service.py, tools/structured_output_reader.py, tools/codex_capability_detector.py | Preserve Codex and mock tests; add ModelProvider port; audit exact payload, validation, redaction, cancellation. |
| L5 deterministic | tools/docx_reader.py, tools/manuscript_structure_reader.py, tools/docx_revision_applier.py, tools/docx_highlight_manager.py, tools/docx_clean_copy.py, tools/workbook_builder.py | Keep verified operations; improve typed document-object support and preservation. |
| L6 evidence | models/evidence.py, models/reference.py, services/gap_analysis_service.py, tools/reference_auditor.py, tools/result_integrity_auditor.py | Preserve evidence IDs; enforce provenance and verification; add scoped retrieval and approved memory gradually. |
| L7 storage | services/project_workspace.py, services/project_registry.py, services/document_version_service.py, services/change_log_service.py, services/agent_run_registry.py | Preserve files; resolve JSON/workbook authority and transactional checkpoint/recovery behavior. |
| L8 security | services/agent_context_service.py, services/agent_task_service.py, services/codex_bridge_service.py, services/wizard_upload_service.py (v0.6), .gitignore, docs/privacy-and-transmission.md | Audit boundaries and path safety; no unrestricted plugin or network access. |
| W01-W02 | services/intake_service.py, workflows/intake_workflow.py, tools/reviewer_parser.py, services/wizard_upload_service.py (v0.6) | Exact inventory, arbitrary reviewer counts, upload persistence and source identity. |
| W03-W06 | workflows/gap_analysis_workflow.py, services/revision_plan_service.py, services/revision_drafting_service.py, services/revision_text_approval_service.py, services/comment_approval_service.py (v0.6), ui/pages/text_approval_v9.py | Preserve comment-centric flow; verify evidence links, shared changes and decisions. |
| W07 | workflows/revision_execution_workflow.py, services/revision_application_service.py, tools/docx_revision_applier.py | Fix authorization defects; verify source hashes, marked/clean parity and failure atomicity. |
| W08-W10 | services/scientific_qa_service.py, workflows/scientific_qa_workflow.py, tools/*_auditor.py, services/manual_visual_qa_service.py | Extend QA coverage; test unsupported Word object fallback and rendered inspection. |
| W11-W12 | services/response_letter_service.py, services/response_verification_service.py, services/final_release_service.py, workflows/finalization_workflow.py, tools/release_package_builder.py | Reconcile response claims, locations, versioned artifacts, QA and final authorization. |
| Evaluation | tests/, evals/, .github/workflows/regression.yml (stabilization branch) | Expand negative tests, synthetic full lifecycle, privacy checks and measurable performance; do not claim readiness without evidence. |

## Execution order and acceptance gates

| Gate | Required outcome | Evidence |
| --- | --- | --- |
| M0 Baseline | v0.6 candidate recovered without unintended regressions; inspect public diff/history, resolve existing failing tests, validate upload/workspace security and restart. | Passing CI on declared supported Python versions, reviewed synthetic fixtures, actual logs and versioned code. |
| M1 Manuscript skill | W01-W12 work end to end for supported operations, with mandatory gates and documented manual path for complex objects. | Synthetic project artifacts, negative approval tests, source/hash preservation, marked/clean equality, response/registry reconciliation, visual inspection. |
| M2 Reusable contracts | Core/skill, provider, storage and extension interfaces; initial local memory and domain pack. | Compatibility tests, independent registration example, mock provider, project isolation tests. |
| M3 MVP release | Local installation, complete supported workflow and recovery, private pilot, release notes and verified limitations. | Repeatable installation, synthetic E2E and locally approved pilot, audit and release manifests. |

## Development rules

Every change references the applicable L/P/W/G/QA identifier, explains the concrete gap, includes tests, and preserves private workspace compatibility or provides an explicit migration. Keep the existing branch stable and do not merge failed CI. No fabricated test results. Establish measured baselines before performance optimization.

At the snapshot, main remained v0.4.0 and the v0.6 candidate was in a draft PR. The latest candidate CI was unsuccessful; this mapping does not resolve or override that blocker. See [PR #1](https://github.com/javad-chaharlang/EJRIS/pull/1) and [Actions](https://github.com/javad-chaharlang/EJRIS/actions).

## Status vocabulary

- Present: source inspected or inventory confirmed; not proof of correct execution.
- Verified: acceptance test evidence exists for the exact revision.
- Target: design requirement not yet certified.
- Blocked: required evidence, approval or verification is unresolved.

Update implementation status only from actual code/test evidence. Do not conflate Architecture V1.0 with a software v1.0 release.

## Incremental M2 implementation

`src/ejris/core/skills.py`: strict `SkillManifest`, `SkillPermissions`, `SkillGovernance`, `SkillRegistry`; no manuscript, UI or provider dependency. `src/scholarly_revision/skill_manifest.json` and `skill_registration.py`: explicit packaged manuscript composition adapter. AgentTaskService creation/queue checks declared capability; Agent Monitor reads the manifest. Existing standalone skill remains authoritative for scientific policy. Independent registration test is not a second executable skill. CI and further migration pending.

### Provider port increment

`src/ejris/core/providers.py` defines generic execution and capability contracts plus deterministic MockProvider. `services/codex_provider.py` adapts the existing CLI bridge; `services/agent_worker_service.py` composes the adapter after existing context/source validation. Provider receipt is local run metadata, not scientific approval. In-process dependency injection is for tests; production background worker remains Codex-only. CI pending.

### Domain guidance increment

`src/ejris/core/domains.py` provides validated immutable domain manifests and compatible registry. `src/scholarly_revision/domain_registration.py` and packaged `domain_packs.json` provide explicit trusted composition and exact snapshot validation. Agent context preparation opt-in, reviewed hash and prompt generation retain existing transmission gates. No domain pack grants permissions or evidence authority. CI pending.

### Project memory retrieval increment

`services/project_memory_service.py::selected_records` resolves explicit bounded revisions; `services/agent_context_service.py` creates and revalidates redacted note snapshots. Existing approval and provider worker enforce freshness. Notes remain non-evidence; no vector index or cross-project retrieval. CI pending.

### Reusable workflow-state policy

`src/ejris/core/workflows.py` defines immutable WorkflowDefinition with validated graph, terminal reachability and exact blocked recovery. `src/scholarly_revision/manuscript_workflow.py` composes the existing manuscript graph; ProjectStateService delegates structural guards and UI navigation shares state ordering. An independent synthetic checklist validates reuse without executing arbitrary tasks. Existing scientific and release authorization is unchanged. Full dependency scheduler and durable transaction recovery remain open. CI pending.

### Task dependency policy

`src/ejris/core/dependencies.py`: deterministic transitive dependency and cycle validation. `services/agent_dependencies.py`: local task/run prerequisite checks. `AgentTask` and `AgentContextManifest` add backward-compatible default-empty dependency fields; UI creation and run guards use the same service. No automatic task launch or transfer of prior output. CI pending.

### Exact agent-output approval

`services/agent_output_integrity.py` validates byte-level output/report and the combined review fingerprint, plus named import receipt. Worker persists hashes; task service and AgentAssistedWorkflow enforce them. Local UI renders reviewed JSON and scopes acknowledgement to the fingerprint. No automatic import, no migration that fabricates historical approvals. CI pending.
