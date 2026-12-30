# Difference Between `Implementation_Plan.md` (v2) and `Upgraded_Implementation_Plan.md`

## 1. Quick Answer: React + Node.js vs Rust + HTTP Server

**No — both plans use the exact same 3-layer technology stack:**

1. **Desktop UI (`apps/desktop/src/`):** Tauri 2 + React + TypeScript + Vite + Tailwind CSS + Zustand (built with Node.js).
2. **Native Security & Process Core (`apps/desktop/src-tauri/`):** Rust (`uda-core` / `uda-broker` + `BackendSupervisor`).
3. **Document & AI Backend (`services/backend/`):** Python 3.12 local HTTP API bound to `127.0.0.1` (`FastAPI` in the target stack; currently also runnable via stdlib `ThreadingHTTPServer` in `app/api/server.py` when offline).

**Why it looked different:**
- **Build order (`D9`):** `Upgraded_Implementation_Plan.md` starts with the Tauri + React shell in Phase 1, whereas `Implementation_Plan.md` (v2) builds and proves the **headless safe-edit core first** (Slices `S0`–`S3`: Rust broker + Python CLI/HTTP API) and attaches the React UI in Slice `S4`.
- **Current local environment state:** `apps/desktop/src/` (all React + TypeScript + Zustand views) is written, but `node`/`npm` and `FastAPI` are not installed in this offline environment yet—so only the Rust core and Python HTTP server have been compiled and executed so far.

---

## 2. Side-by-Side Comparison

| Dimension | `Upgraded_Implementation_Plan.md` (Master Reference) | `Implementation_Plan.md` (v2 Narrowed Active Plan) |
|---|---|---|
| **Planning role** | Full 1,900-line consolidated vision (Phases 0–14 + Appendices A–C) | Narrowed MVP execution plan conforming all 29 items (`S-01`–`S-29`) from `Suggestion.md` |
| **Roadmap structure** | Layer-by-layer Phases 0–14 + Releases 0.1–1.0 + Milestones M0–M7 | Demoable vertical slices **S0–S6** ending in **UDA 0.1 (MVP)** |
| **Build order (`D9`)** | UI shell first (Phase 1), editing in Phase 8, hardening in Phase 14 | Headless safe-edit core (`S1`) + S0 sidecar spike first; UI in `S4` |
| **Who writes workspace files (`D1`, `S-05`)** | Rust owns boundary conceptually, but Python `python-docx`/LibreOffice saves files directly | **Single write path:** Python writes only to `.uda/staging/<task_id>/`; **only Rust `uda-broker`** mutates workspace files |
| **`.uda/` location (`D2`, `S-09`)** | Mixed: `data/` in repo (Sec 4) vs `.uda/` in workspace (Appendix A) | Standardized: `.uda/` inside each workspace (excluded from watchers/indexers); secrets in OS keyring |
| **Snapshots (`S-06`)** | Specified in both Rust (Phase 2) and Python (Phase 3 / Appendix A) | **Rust only** (`apps/desktop/src-tauri/src/snapshots/`); Python calls the Rust broker |
| **MVP edit formats (`D3`, `S-02`)** | DOCX, XLSX, PPTX, plus controlled PDF editing | **DOCX only** in MVP; PDF/XLSX/PPTX/TXT/MD/CSV/HTML are read/indexed only; PDF is never an edit target |
| **Edit contract (`S-10`, `S-11`)** | "Create edit plan" (format unspecified) | Strict JSON schema (`edit-ops.schema.json`) with closed 7-op set + stable `para_id`/`text_hash` & `heading`/`occurrence` anchors |
| **Verification (`S-12`–`S-14`)** | "Verification Agent" + reopen check | Deterministic invariants (preservation hash check, expected changes, change budget, S-13 no-op fidelity gate) + optional `soffice` PDF check |
| **Autonomy & concurrency (`S-08`, `S-15`)** | "Full autonomy" + late hash-mismatch note in Phase 14 | Per-workspace `L0`–`L3` (default `L1 Propose` with diff approval); lock detection + sibling `.uda-conflict-*` save in MVP |
| **Local API security (`S-07`)** | Unauthenticated localhost FastAPI endpoints | Bound to `127.0.0.1:0` with per-session `X-UDA-Token` and strict `Host`/`Origin` checks |
| **AI layer (`D5`, `S-16`–`S-19`)** | LiteLLM + Ollama + custom `ModelRouter` | Direct HTTP `ChatClient` + `ModelRouter` privacy gate + `ContextPacker` (outline/snippets only, `<UNTRUSTED_DOCUMENT_CONTENT>` delimiters) + 25-case eval set |
| **LibreOffice & Parsers (`D6`, `S-20`, `S-21`)** | Docling primary parser + LibreOffice `python3-uno` | Tier-1 lightweight parsers first (Docling/MinerU optional Post-MVP); headless `soffice --headless --convert-to` CLI first |
| **Orchestration (`D7`, `S-03`)** | LangGraph + 7 named agents (Supervisor, Research, Document, Formatting, Verification, Knowledge, Data) | Plain state machine (`Planner -> Executor -> Verifier`) with LangGraph-shaped boundaries; multi-agent deferred Post-MVP |
| **Knowledge graph & monitoring (`S-03`)** | Phases 11–12 included in main sequence | Explicitly moved to **Post-MVP Roadmap** after UDA 0.1 |
| **Naming & consistency fixes** | `backend/...` vs `services/backend/app/...`, `audit_log` vs `audit_logs`, three "v0.1" meanings | Canonical `services/backend/app/...` layout, `audit_logs` table, single `UDA 0.1` numbering |
| **External Agentic & MCP (ADR-005)** | Not originally specified | Adds `scripts/development/external_agentic_server.py` (`--mode auto|relay`) and zero-dependency stdio MCP server (`services/backend/app/mcp/server.py`) preserving Rust broker, `L1` approval, and tool-only access |
