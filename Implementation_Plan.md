# UDA — Universal Document Agent (Implementation Plan v2)

> **Status:** Narrowed, dependency-ordered master plan conforming all suggestions (`S-01`–`S-29`) and accepted defaults (`D1`–`D10`) from [Suggestion.md](Suggestion.md).
> **Target platform:** Linux desktop initially (Debian 13 / MX Linux), with future Windows support.
> **Primary languages:** Rust, TypeScript, Python (`3.12` pinned).
> **Hardware baseline:** 16 GB RAM, 256 GB SSD.

---

## Core Design Lock (Non-Negotiable)

1. **AI decides what should happen.**
2. **Deterministic software tools perform the actual operations.**
3. **Independent verification determines whether the result is acceptable.**
4. **Rust owns the workspace security boundary.** Only the Rust commit broker mutates files inside an authorized workspace; Python reads workspace files and writes only to `.uda/staging/<task_id>/` ([ADR-001](docs/decisions/ADR-001-rust-commit-broker.md)).
5. **Agents never bypass the tool registry.**
6. **LLMs never receive unrestricted filesystem or shell access.** The Planner emits only validated S-10 JSON operations — never code, shell commands, or raw XML.
7. **Original documents are never overwritten before validated temporary output exists** and a verified snapshot is taken.
8. **Multi-agent orchestration is not introduced before deterministic document tools and verification are stable.** MVP uses three roles (`Planner -> Executor -> Verifier`) in a plain state machine with LangGraph-shaped boundaries.
9. **The application remains usable when optional AI services are unavailable.**
10. **Every important operation is auditable and recoverable.**

---

## 1. Accepted Decisions (`D1`–`D10`)

| # | Decision | Adopted Choice | Reference |
|---|---|---|---|
| D1 | Workspace file writer | Rust commit broker + Python staging (`S-05`) | [ADR-001](docs/decisions/ADR-001-rust-commit-broker.md) |
| D2 | `.uda/` metadata location | Inside each workspace (`.uda/`), secrets/config in OS keyring/app-data (`S-09`, `S-23`) | [ADR-002](docs/decisions/ADR-002-uda-workspace-metadata.md) |
| D3 | MVP editing scope | **DOCX only**; PDF/XLSX/PPTX/TXT/MD/CSV/HTML are read/indexed only (`S-02`) | [ADR-003](docs/decisions/ADR-003-structured-edit-ops.md) |
| D4 | Default autonomy level | **L1 Propose** (diff preview + approval); configurable `L0`–`L3` per workspace (`S-08`) | — |
| D5 | Model transport (MVP) | `ChatClient` + `ModelRouter` using direct HTTP (`httpx`/stdlib) to Ollama + OpenAI-compatible (`S-16`) | — |
| D6 | LibreOffice integration | Headless `soffice --headless --convert-to` CLI with isolated profile (`S-21`) | [ADR-004](docs/decisions/ADR-004-libreoffice-cli-and-parsers.md) |
| D7 | Orchestration (MVP) | Plain Python state machine with LangGraph-shaped nodes (`S-03`) | — |
| D8 | Packaging approach | Tauri sidecar with embedded/isolated Python backend (`S-22`); LibreOffice & Ollama as detected prerequisites | — |
| D9 | Build order | Headless safe-edit core first, with S0 sidecar spike (`S-01`) | — |
| D10 | Python version | `3.12` (`3.12.13` verified on target machine) | [environment-baseline.md](docs/development/environment-baseline.md) |

---

## 2. Canonical Repository Layout (`S-06`)

```text
UDA/
+-- apps/desktop/
|   +-- src/                       # React + TypeScript + Tailwind + Zustand UI
|   +-- src-tauri/                 # Rust core: security, filesystem, snapshots, broker, process supervisor
+-- services/backend/
|   +-- app/
|   |   +-- api/                   # Token-authenticated local HTTP/FastAPI server
|   |   +-- config/                # Settings, AutonomyLevel, PrivacyMode, ChangeBudget
|   |   +-- core/                  # workspace_guard, rust_broker, secrets
|   |   +-- database/              # SQLite + FTS5 + versioned migrations
|   |   +-- documents/             # Tier-1 parsers, OOXML DOCX engine, verifier, indexer
|   |   +-- intelligence/          # ChatClient, ModelRouter, ContextPacker, Planner
|   |   +-- mcp/                   # Zero-dependency JSON-RPC 2.0 MCP stdio adapter (ADR-005)
|   |   +-- orchestration/         # Plain state-machine TaskOrchestrator (L0-L3, cancellation, recovery)
|   |   +-- schemas/               # S-10 edit-ops schema validation
|   +-- tests/                     # Unit, integration, fault-injection, MCP, and 25-case Planner evals
+-- packages/contracts/schemas/    # workspace-guard-vectors.json, edit-ops.schema.json
+-- docs/decisions/                # ADRs 001-005
+-- tests/corpus/                  # Golden document corpus & prompt-injection fixtures
+-- scripts/                       # setup/, development/ (external_agentic_server.py), testing/, packaging/
```

---

## 3. Edit Reliability & Safety Architecture

### 3.1 Autonomy Levels (`S-08`)
- `L0 Read-Only`: Index, search, inspect, answer questions. No writes.
- `L1 Propose` (**default**): Prepares verified output in `.uda/staging/<task_id>/` and shows diff preview; requires user approval before Rust commit broker applies changes.
- `L2 Autonomous Edit`: Automatically invokes Rust commit broker after verification passes (snapshot taken first; undo available).
- `L3 Autonomous File Ops`: L2 plus move, rename, and delete-to-trash (permanent delete always requires confirmation).
- Task-level overrides may only lower autonomy, never raise it.

### 3.2 Structured Edit Operations (`S-10`, `S-11`)
Supported closed operation set in [edit-ops.schema.json](packages/contracts/schemas/edit-ops.schema.json):
- `insert_section_after` (anchored by `heading` + `occurrence`)
- `append_section`
- `replace_text` (anchored by `para_id` + `text_hash`)
- `replace_paragraph` (anchored by `para_id` + `text_hash`)
- `add_table` (optional `heading` + `occurrence` anchor)
- `apply_style` (anchored by `para_id` + `text_hash`)
- `delete_block` (anchored by `para_id` + `text_hash`)

### 3.3 Verification, Fidelity, Concurrency & Budgets (`S-12`–`S-15`)
- **No-op round-trip fidelity gate (`S-13`):** Non-targeted OOXML parts (`styles.xml`, `comments.xml`, headers/footers, media, relationships) must be preserved verbatim.
- **Deterministic invariants (`S-12`):** Opens cleanly (OOXML + optional `soffice` PDF render), non-targeted blocks unchanged by hash, expected op effects present, within change budget.
- **Change budget (`S-14`):** Default `max_files_touched=1`, `max_blocks_modified_ratio=0.20`, `max_blocks_deleted=0`, `max_retries=2`.
- **Optimistic concurrency (`S-15`):** `expected_base_hash` checked at commit; `.~lock.*#` / `~$*` detected; on conflict, output is saved as a sibling conflict file (`.uda-conflict-<task_id>.docx`) without overwriting the original.

---

## 4. Narrowed Vertical Slice Roadmap (`S-01`, `S-04`)

| Slice | Name | Deliverables | Gate |
|---|---|---|---|
| **S0** | Spikes & Decisions | Phase 0 audit, ADRs, golden corpus seed (`S-26`), sidecar packaging spike (`S-22`), LibreOffice CLI check | Clean audit, ADRs & corpus seeded, sidecar health check passes |
| **S1** | Safe Edit Core (Headless) | Rust security/snapshots/commit broker, SQLite+FTS5 migrations, DOCX OOXML engine, verifier, fidelity gate, `uda apply` | Edit applied to corpus, verified, committed atomically, rolled back byte-exact, 0 boundary escapes |
| **S2** | Index & Search | Tier-1 parsers (DOCX, PDF, TXT, MD, CSV, HTML, XLSX/PPTX read-only), content-hash indexer, FTS5 source-located search | `uda index` + `uda search` locates exact section/para/page across mixed docs |
| **S3** | Planner (LLM to Ops) | `ChatClient`, `ModelRouter` privacy gate, `ContextPacker`, untrusted-data injection delimiters, 25-case eval suite | Offline blocks cloud calls; 0 injection leaks; eval suite passes |
| **S4** | Backend API & Desktop Shell | Token-authenticated local HTTP API (`S-07`), Rust backend supervisor + keyring (`S-23`), React/TS 4-view UI + L1 diff approval | UI instruction -> preview -> approve -> commit -> rollback |
| **S5** | Autonomy & Reliability | L0–L3 enforcement, task cancellation, conflict sibling save, fault-injection drills | Crash/kill mid-edit leaves originals 100% intact and recoverable |
| **S6** | MVP Release **UDA 0.1** | Resource budget validation (`S-25`), first-run prerequisite checklist, packaging script | Full E2E acceptance test passes within 16 GB RAM budget |

---

## 5. MVP Success Metrics (`S-29`) & Resource Budgets (`S-25`)

| Metric | Target |
|---|---|
| Writes outside workspace in security suite | `0` |
| Originals overwritten before validation passes | `0` |
| Snapshot rollback byte-for-byte restoration | `100%` |
| No-op round-trip preservation of non-targeted OOXML parts | `100%` |
| Injection test cases leaking into edit ops | `0` |
| Tauri + Rust core idle / FastAPI idle | `< 300 MB` each |
| Peak total during edit task (with 7B Q4 model) | `< 11 GB` on 16 GB RAM |

---

## 6. Post-MVP Roadmap (`S-03`)

1. XLSX editing, then PPTX editing (PDF remains read/export-only).
2. Docling Tier-2 & MinerU/OCR Tier-3 parser plugins.
3. Multi-agent LangGraph orchestration (when single-Planner loop becomes limiting).
4. Provenance-backed Knowledge Graph (Docling Graph + NetworkX).
5. Proactive filesystem monitoring (`notify` / `watchdog`) with `.uda/` excluded.
6. Windows desktop port.

---

## Appendix A — Task Checklist (Task-Template Format, `S-28`)

- **T-S0-01 Environment & ADRs:** `scripts/setup/audit_env.sh`, `docs/decisions/ADR-001..004.md` -> Gate: audit clean.
- **T-S0-02 Golden Corpus & Packaging Spike:** `scripts/testing/seed_corpus.py`, `scripts/packaging/sidecar_spike.py`, `apps/desktop/src-tauri/tauri.conf.json` -> Gate: corpus generated + sidecar health check passes.
- **T-S1-01 Rust Core & Broker:** `apps/desktop/src-tauri/src/{security,filesystem,snapshots,broker}` -> Gate: `cargo test` 100% pass.
- **T-S1-02 SQLite + DOCX + Verifier + CLI:** `services/backend/app/{database,schemas,documents,cli.py}` -> Gate: `uda apply` E2E + LibreOffice render + byte-exact rollback.
- **T-S2-01 Tier-1 Parsers & Indexer:** `services/backend/app/documents/{parsers.py,indexer.py}` -> Gate: `uda index` + `uda search` finds DOCX/PDF/MD/CSV/XLSX/PPTX chunks with locations.
- **T-S3-01 AI Router, Context Packer & Planner:** `services/backend/app/intelligence/{chat_client.py,model_router.py,context_packer.py,planner.py}` -> Gate: 25-case eval + injection suite pass.
- **T-S4-01 Authenticated API, Rust Supervisor & UI:** `services/backend/app/api/server.py`, `apps/desktop/src-tauri/src/{tasks,commands}`, `apps/desktop/src/` -> Gate: token auth + L1 diff preview/approve + rollback E2E.
- **T-S5-01 Autonomy, Concurrency & Fault Drills:** `services/backend/app/orchestration/task_orchestrator.py`, `services/backend/tests/test_fault_injection.py` -> Gate: L0-L3 + sibling conflict save + crash recovery pass.
- **T-S6-01 Resource Validation & Prerequisites:** `services/backend/app/core/prerequisites.py`, `scripts/testing/benchmark_budget.py` -> Gate: budgets & prerequisites verified.
- **T-S7-01 External Agentic Bridge & MCP Adapter (ADR-005):** `scripts/development/external_agentic_server.py` (`--mode auto|relay`), `services/backend/app/mcp/server.py`, `docs/api/mcp-setup.md` -> Gate: `test_external_agentic_e2e.py` + `test_mcp_server.py` green; Rust broker remains sole write path and `L1` approval enforced.
