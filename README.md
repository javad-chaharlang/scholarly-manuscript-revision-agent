<div align="center">

# EJRIS

### Extensible Research Intelligence System

**Intelligent Research · Evidence-Grounded Decisions · Scientific Integrity**

Local-first, skill-based research intelligence for rigorous scholarly workflows.

[Explore the Studio](#scholarly-revision-studio) · [Core capabilities](#core-capabilities) · [Quick start](#quick-start) · [Documentation](#documentation)

</div>

## Scholarly Revision Studio

<div align="center">
  <img src="docs/assets/ejris-studio-preview.webp" alt="EJRIS Scholarly Revision Studio — approved dashboard concept" width="100%">
</div>

<div align="center">
  <sub>Approved interface design concept using illustrative project data; not a screenshot of the running application.</sub>
</div>

## A professional AI research workspace

EJRIS combines AI-assisted reasoning, controlled document processing, scientific evidence and explicit researcher decisions in a unified local research environment. Its first specialist application is **Scholarly Revision Studio**, designed to help researchers revise journal manuscripts and respond systematically to editors and reviewers.

## Core capabilities

| | Capability | What it provides |
| :---: | --- | --- |
| 🧠 | **AI-assisted research** | Structured comment interpretation, gap analysis and revision planning with controlled model context. |
| 📝 | **Manuscript revision** | Exact-text review, explicit author approval, versioned Word editing and reviewer-specific highlights. |
| 💬 | **Reviewer responses** | Point-by-point response preparation linked to exact reviewer comments, applied changes and checked locations. |
| 🔬 | **Scientific quality assurance** | Deterministic checks for citations, references, numerical consistency, figures, tables, equations and document structure. |
| 📚 | **Evidence and references** | Project-local evidence records, reference identifiers and approval-bound support snapshots. |
| 🛡️ | **Privacy and governance** | Confidential local workspaces, controlled external transmission, approval gates and audit trails. |

## Designed around scientific integrity

- **Researcher in control:** AI proposes; the researcher authorizes; deterministic tools apply; QA verifies.
- **Source-grounded:** no fabricated references, experimental results or manuscript locations.
- **Traceable:** stable comment identifiers connect decisions, evidence, document changes and responses.
- **Local-first:** private project files stay outside Git. External semantic processing is optional and requires explicit approval of the transmitted context.
- **Extensible by design:** manuscript revision is the first specialist skill; reusable research-agent contracts, domain packs and local memory are development targets.

## Research deliverables

| Output | Purpose |
| --- | --- |
| Marked manuscript (.docx) | Reviewer-specific, traceable revisions |
| Clean manuscript (.docx) | Equivalent scientific content without system markings |
| Revision master (.xlsx) | Comment, action, evidence and change registry |
| Response to reviewers (.docx) | Structured, individually linked responses |
| Scientific QA report | Findings, blockers and documented review |
| Local submission package | Approved files, version records and release manifest |

Complex Word elements remain guarded or manual where automatic editing has not been validated. Independent scientific review and rendered-page visual inspection remain necessary.

## Quick start

For the current development candidate (Python 3.11 or 3.12):

```bash
git clone --branch ejris/stabilization-v0.6 https://github.com/javad-chaharlang/EJRIS.git
cd EJRIS
python -m pip install -e .
python scripts/run_app.py
```

Open the local URL printed by the launcher. If you have built and installed the development wheel instead of using an editable checkout, launch the local Studio from any folder with `ejris-studio` (add `--headless` to open the printed URL yourself). On Linux, smoke tests exercise installed launch, local intake, deterministic QA, packaged prompts, and governed offline agent execution. They do not test live model access or publish a release. Select a private workspace outside the repository. The optional semantic integration uses the authenticated Codex CLI; no model API key is needed for local deterministic workflows.

## Development status

**Active development · v0.6.0 candidate · Architecture V1.0**

The modern Studio is under incremental implementation. The default branch retains the v0.4.0 implementation; newer functionality is in the [development pull request](https://github.com/javad-chaharlang/EJRIS/pull/1). The [verified functional checkpoint](https://github.com/javad-chaharlang/EJRIS/actions/runs/47771935891) passed 274 tests on each of Python 3.11 and 3.12, one Chromium browser regression and the implemented public-history hygiene scan. The [modern overview CI](https://github.com/javad-chaharlang/EJRIS/actions/runs/47776804613) passed 275 tests on each Python version, one Chromium browser regression and the public-history hygiene scan with zero findings. This is not a certified production release, and detailed UI visual acceptance and end-to-end release validation remain open.

## Documentation

[User guide](docs/user-interface-guide.md) · [Manuscript revision skill](.agents/skills/manuscript-revision/SKILL.md) · [Agent integration](docs/agent-integration-workflow.md) · [Privacy and transmission](docs/privacy-and-transmission.md)

[Architecture V1.0](docs/EJRIS_ARCHITECTURE_V1.md) · [Architecture-to-code mapping](docs/EJRIS_CODE_MAPPING.md) · [Implementation architecture](docs/architecture.md) · [Development status](docs/EJRIS_EXECUTION_STATUS.md) · [CI results](https://github.com/javad-chaharlang/EJRIS/actions)

---

<div align="center">

**EJRIS — Research intelligence with scientific accountability.**

</div>
