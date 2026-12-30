# UDA Project Memory (Low-Token Session Index)

> **Purpose:** Read this file first in new sessions instead of re-reading the 1,900-line planning docs. Links all 4 core plan/comparison docs and records verified implementation state.

## 1. Authoritative Planning & Comparison Docs

1. **[Implementation_Plan.md](Implementation_Plan.md)** — **Active master plan (v2, narrowed).** Use this for current scope, vertical slices `S0`–`S6`, and MVP gates.
2. **[Suggestion.md](Suggestion.md)** — Design review (`S-01`–`S-29`) and accepted architectural defaults (`D1`–`D10`).
3. **[Upgraded_Implementation_Plan.md](Upgraded_Implementation_Plan.md)** — Full long-term vision (Phases 0–14, Core Design Lock, Post-MVP Phases 10–12, Appendices A–C). Consult only for Post-MVP specs (XLSX/PPTX editing, LangGraph multi-agent, Knowledge Graph, Monitoring).
4. **[Difference.md](Difference.md)** — Exact diff between `Implementation_Plan.md` (v2) and `Upgraded_Implementation_Plan.md` (including React+Node vs Rust+HTTP clarification).

## 2. Non-Negotiable Architecture Locks

- **ADRs:** [ADR-001](docs/decisions/ADR-001-rust-commit-broker.md) (Rust commit broker), [ADR-002](docs/decisions/ADR-002-uda-workspace-metadata.md) (per-workspace `.uda/`), [ADR-003](docs/decisions/ADR-003-structured-edit-ops.md) (S-10 DOCX edit-ops), [ADR-004](docs/decisions/ADR-004-libreoffice-cli-and-parsers.md) (LibreOffice CLI + Tier-1 parsers), [ADR-005](docs/decisions/ADR-005-external-agentic-and-mcp.md) (External Agentic server + stdio MCP adapter).
- **Contracts:** [edit-ops.schema.json](packages/contracts/schemas/edit-ops.schema.json), [workspace-guard-vectors.json](packages/contracts/schemas/workspace-guard-vectors.json).
- **Write rule:** Python reads workspace read-only and writes **only** to `.uda/staging/<task_id>/`. Only Rust `uda-broker` mutates workspace files (checks path/symlinks, office locks, `expected_base_hash`, creates snapshot, atomic swap, writes `.uda/logs/audit.jsonl`).
- **Autonomy:** `L0`–`L3` per workspace (default `L1 Propose` with diff preview + approval). Task overrides can only lower level.

## 3. Code Map & Entrypoints

- **Rust core (`apps/desktop/src-tauri/`):** `src/security/mod.rs` (boundary + lock detection), `src/filesystem/mod.rs`, `src/snapshots/mod.rs`, `src/broker/mod.rs`, `src/tasks/mod.rs` (`BackendSupervisor`), `src/commands/mod.rs` (`KeyringSecretStore`), `src/main.rs` (`uda-broker` CLI).
- **Python backend (`services/backend/app/`):**
  - `config/settings.py` (`Settings`, `AutonomyLevel`, `PrivacyMode`, `ChangeBudget`)
  - `core/workspace_guard.py`, `core/rust_broker.py`
  - `database/sqlite_store.py` + `database/migrations/0001_initial.sql` (12 tables + `documents_fts` FTS5)
  - `schemas/edit_ops.py`, `documents/docx_ooxml.py`, `documents/verifier.py`, `documents/parsers.py`, `documents/indexer.py`
  - `intelligence/` (`chat_client.py`, `model_router.py`, `context_packer.py`, `planner.py`)
  - `orchestration/task_orchestrator.py` (state machine, `L0`–`L3`, sibling conflict save)
  - `api/server.py` (`127.0.0.1:0` token-authenticated HTTP API with wired `OllamaHttpClient -> ModelRouter -> Planner` and endpoint health probe), `mcp/server.py` (zero-dependency JSON-RPC 2.0 MCP stdio server, 11 tools; see [mcp-setup.md](docs/api/mcp-setup.md)), `cli.py` (`uda apply|index|search`)
- **Desktop UI (`apps/desktop/src/`):** React 19 + TypeScript + Tailwind + Zustand (`App.tsx`, `stores/udaStore.ts`, `services/api.ts`, 4 feature views + `PrerequisiteBanner.tsx`).
- **Scripts:** [audit_env.sh](scripts/setup/audit_env.sh), [external_agentic_server.py](scripts/development/external_agentic_server.py) (`--mode auto|relay`), [seed_corpus.py](scripts/testing/seed_corpus.py), [sidecar_spike.py](scripts/packaging/sidecar_spike.py), [benchmark_budget.py](scripts/testing/benchmark_budget.py), [run_all.sh](scripts/testing/run_all.sh).

## 4. Verified Current State (as of 2026-12-16)

- **Environment ([environment-baseline.md](docs/development/environment-baseline.md)):** Debian 13 (`trixie`), Rust `1.95.0`, Python `3.12.13`, SQLite `3.46.1` FTS5, `LibreOffice 26.8.3.1` (`soffice`), `webkit2gtk-4.1`, `gtk+-3.0`.
- **Single-command full check:** `bash scripts/testing/run_all.sh`
  - Seeds 16 golden corpus docs (`tests/corpus/generated/`).
  - `cargo clippy --offline --all-targets -- -D warnings`: 0 warnings.
  - `cargo test --offline`: 7/7 passed (5 security/broker + 2 supervisor/keyring).
  - Python `unittest`: 17/17 passed (includes `test_external_agentic_e2e.py` auto + relay HTTP modes, `test_mcp_server.py` stdio JSON-RPC 2.0 + security boundaries, LibreOffice PDF render check, FTS5 search, 25-case Planner eval, HTTP token auth, L1 approval, L2 edit, conflict sibling save, byte-exact rollback).
  - Sidecar RSS: `~29 MB` (< 300 MB budget); 14-doc corpus indexing: `~106 ms`.

## 5. Remaining Gaps (Require Online / System Installs)

1. Install **Node.js 20+ LTS & npm** -> run `cd apps/desktop && npm install && npm run build` and wire full `tauri` bundle.
2. Install **Python `.venv` packages** (`fastapi`, `uvicorn`, `pydantic`, `httpx`, `python-docx`, `pypdf`, `openpyxl`, `python-pptx`, `pytest`) from `services/backend/pyproject.toml` and swap `app/api/server.py` onto FastAPI/Uvicorn if desired.
3. Install **Ollama** + quantized 7B–8B model (e.g., `qwen2.5:7b`) -> run live evaluation against `tests/corpus/generated/` and validate `< 11 GB` peak RAM.
