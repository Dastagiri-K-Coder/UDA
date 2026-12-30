<div align="center">

# UDA — Universal Document Agent

**Local-first, workspace-scoped autonomous document management & editing agent.**

*AI decides what should happen. Deterministic tools execute in staging. Independent verification validates. **Rust owns the workspace security boundary.***

[![Rust Core](https://img.shields.io/badge/Rust-1.95%20%7C%20uda--broker-orange?logo=rust)](apps/desktop/src-tauri)
[![Python Backend](https://img.shields.io/badge/Python-3.12%20%7C%20Zero--Dep%20Core-3776AB?logo=python&logoColor=white)](services/backend)
[![Desktop UI](https://img.shields.io/badge/Tauri%202-React%2019%20%2B%20TS-24C8DB?logo=tauri&logoColor=white)](apps/desktop)
[![MCP Ready](https://img.shields.io/badge/MCP-JSON--RPC%202.0%20stdio-6E56CF)](docs/api/mcp-setup.md)
[![Offline First](https://img.shields.io/badge/Mode-Offline--First%20%7C%20SQLite%20FTS5-10B981)](docs/decisions/ADR-002-uda-workspace-metadata.md)
[![Tests](https://img.shields.io/badge/Tests-7%20Rust%20%2B%2017%20Python%20Passing-brightgreen)](scripts/testing/run_all.sh)

[Architecture](#-architecture) · [Core Capabilities](#-core-capabilities) · [Quick Start](#-quick-start) · [MCP Setup](#-mcp--external-agentic-integration) · [Docs](#-documentation-index)

</div>

---

## Why UDA?

Most AI document tools ask you to trust a model to write directly to your files—risking silent formatting loss, overwritten work, or accidental changes outside your project folder.

**UDA makes one guarantee:**

> *"The agent edited my real document correctly—and I can prove it and undo it byte-for-byte."*

---

## 🏗 Architecture

Every mutation flows through a **single write path** controlled by the Rust commit broker (`uda-broker`). Python engines and external agents never write directly into your workspace.

```mermaid
flowchart LR
    U["User / Desktop UI / MCP Client"] --> P["Planner (Ollama or External Agentic)"]
    P -->|"S-10 JSON EditPlan"| E["Deterministic Executor"]
    E -->|"writes only to"| S[".uda/staging/&lt;task_id&gt;/"]
    S --> V["Verifier + LibreOffice PDF Check"]
    V -->|"L1 Diff Preview & Approval"| B["Rust uda-broker"]
    B -->|"1. Boundary & Symlink Check<br/>2. Lock & base_hash Check<br/>3. Verified Snapshot<br/>4. Atomic Replace + Audit Log"| W["Authorized Workspace"]
```

---

## ✨ Core Capabilities

| Layer | What UDA Does |
|---|---|
| **Rust Security Boundary** | `resolve_safe_path` blocks `..` traversal, external absolute paths, direct/intermediate/dangling symlink escapes, NUL bytes, and unauthorized `.uda/` access ([ADR-001](docs/decisions/ADR-001-rust-commit-broker.md)). |
| **Atomic Commit & Recovery** | Pre-commit SHA-256 snapshots, tamper verification, office lock-file detection (`.~lock.*#`, `~$*`), optimistic concurrency (`base_hash`), sibling conflict saves (`.uda-conflict-*`), recoverable trash, and byte-exact rollback. |
| **Structured Edit Engine** | Closed 7-operation JSON schema ([edit-ops.schema.json](packages/contracts/schemas/edit-ops.schema.json)) with stable `para_id`/`text_hash` and `heading`/`occurrence` anchors—the LLM never emits code, shell commands, or raw XML ([ADR-003](docs/decisions/ADR-003-structured-edit-ops.md)). |
| **Deterministic Verification** | No-op round-trip fidelity gate, untouched-paragraph preservation hash checks, change budgets, and optional headless LibreOffice (`soffice`) PDF render verification ([ADR-004](docs/decisions/ADR-004-libreoffice-cli-and-parsers.md)). |
| **Tier-1 Indexing & Search** | Incremental SHA-256-cached parsing across `DOCX`, `PDF`, `XLSX`, `PPTX`, `MD`, `TXT`, `CSV`, and `HTML` into **SQLite FTS5** with section, page, and `para_id` locations. |
| **Hybrid AI & Privacy Gate** | Direct HTTP `ChatClient` + `ModelRouter` enforcing `offline_only`, `local_first`, and explicit-approval `hybrid` policies, bounded `ContextPacker`, and `<UNTRUSTED_DOCUMENT_CONTENT>` prompt-injection delimiters. |
| **Autonomy Levels (`L0`–`L3`)** | Per-workspace control defaulting to **`L1 Propose`** (diff preview + explicit approval). Task overrides can only lower autonomy, never raise it. |
| **External Agentic & MCP** | Ollama-compatible bridge (`--mode auto|relay`) and zero-dependency **MCP JSON-RPC 2.0 stdio server** exposing 11 schema-validated tools ([ADR-005](docs/decisions/ADR-005-external-agentic-and-mcp.md)). |
| **Authenticated Local API** | Bound to `127.0.0.1:0` with per-session `X-UDA-Token` and strict `Host`/`Origin` validation, supervised by Rust `BackendSupervisor` with OS keyring secret support. |
| **Desktop Shell** | React 19 + TypeScript + Tailwind + Zustand 4-view interface (`Workspace Browser`, `Agent Chat`, `Task Center`, `History / Rollback`) ready for Tauri 2 packaging. |

---

## 🚀 Quick Start

### 1. Audit Environment & Run the Full Suite

```bash
# Inspect system toolchains (Rust, Python 3.12, SQLite FTS5, LibreOffice, Tauri libs)
bash scripts/setup/audit_env.sh

# Seed golden corpus + Rust clippy/tests + Python 3.12 E2E + sidecar spike + benchmark
bash scripts/testing/run_all.sh
```

### 2. Headless CLI (`uda`)

```bash
cd services/backend

# Index all supported documents in a workspace into .uda/uda.db (FTS5)
python3 -m app.cli index --workspace /path/to/workspace

# Search with source locations (file, section, page, para_id)
python3 -m app.cli search --workspace /path/to/workspace "implementation risks"

# Apply a validated S-10 edit plan with LibreOffice PDF verification + Rust atomic commit
python3 -m app.cli apply --workspace /path/to/workspace --ops-file plan.json --render-pdf
```

### 3. External Agentic Server (Use Without Local Ollama)

UDA talks to any Ollama-compatible HTTP endpoint via `UDA_OLLAMA_URL` (default `http://127.0.0.1:11434`):

```bash
# Automatic deterministic S-10 planner simulator (great for unattended E2E tests)
python3 scripts/development/external_agentic_server.py --mode auto --port 11434

# Interactive relay mode (routes /api/chat via .uda/llm_relay/ to an external agent/LLM)
python3 scripts/development/external_agentic_server.py --mode relay --port 11434 --relay-dir .uda/llm_relay
```

---

## 🔌 MCP & External Agentic Integration

Connect UDA to any MCP-capable IDE or AI client over `stdio` (zero extra PyPI dependencies):

```json
{
  "mcpServers": {
    "uda": {
      "command": "python3",
      "args": [
        "-m", "app.mcp.server",
        "--workspace", "/absolute/path/to/workspace",
        "--ollama-url", "http://127.0.0.1:11434",
        "--autonomy-level", "l1_propose"
      ],
      "env": {
        "PYTHONPATH": "/absolute/path/to/UDA/services/backend"
      }
    }
  }
}
```

**11 Exposed Tools:** `uda_get_prerequisites` · `uda_index_workspace` · `uda_list_documents` · `uda_search_documents` · `uda_inspect_docx` · `uda_stage_edit` · `uda_approve_task` · `uda_cancel_task` · `uda_list_snapshots` · `uda_rollback_snapshot` · `uda_get_audit_log`

See [docs/api/mcp-setup.md](docs/api/mcp-setup.md) for the full guide.

---

## 📊 Verified Metrics

Latest verified results from `bash scripts/testing/run_all.sh` (Debian 13, Rust `1.95.0`, Python `3.12.13`, LibreOffice `26.8.3.1`, SQLite `3.46.1`):

| Check | Result | Target |
|---|---|---|
| Rust `cargo clippy --all-targets -- -D warnings` | **0 warnings** | 0 |
| Rust `cargo test` (security, broker, snapshots, supervisor, keyring) | **7 / 7 passed** | 100% |
| Python `unittest` (parsers, FTS5, verifier, planner evals, API, External Agentic, MCP) | **17 / 17 passed** | 100% |
| Writes outside workspace in boundary suite | **0** | 0 |
| Snapshot rollback byte-for-byte restoration | **100%** | 100% |
| Sidecar backend idle RSS | **~29 MB** | < 300 MB |
| 14-document golden corpus indexing | **~271 ms** | < 2 min |

---

## 🗂 Repository Structure

```text
UDA/
├── apps/desktop/
│   ├── src/                   # React 19 + TypeScript + Tailwind + Zustand UI (4 views)
│   └── src-tauri/             # Rust security boundary, snapshots, uda-broker, supervisor, keyring
├── services/backend/
│   ├── app/
│   │   ├── api/               # Token-authenticated local HTTP server (127.0.0.1:0)
│   │   ├── config/            # Settings, AutonomyLevel, PrivacyMode, ChangeBudget
│   │   ├── core/              # workspace_guard, rust_broker client
│   │   ├── database/          # SQLite + FTS5 + versioned SQL migrations
│   │   ├── documents/         # Tier-1 parsers, OOXML DOCX engine, verifier, indexer
│   │   ├── intelligence/      # ChatClient, ModelRouter, ContextPacker, Planner
│   │   ├── mcp/               # Zero-dependency JSON-RPC 2.0 MCP stdio server
│   │   ├── orchestration/     # TaskOrchestrator state machine (L0-L3, conflict saves)
│   │   ├── schemas/           # S-10 edit-ops schema validation
│   │   └── cli.py             # uda index | search | apply
│   └── tests/                 # Unit, integration, E2E, External Agentic & MCP suites
├── packages/contracts/schemas/# edit-ops.schema.json, workspace-guard-vectors.json
├── scripts/                   # setup/, development/, testing/, packaging/
├── docs/                      # architecture, api (mcp-setup.md), development, decisions (ADR-001..005)
└── tests/corpus/              # Golden document corpus generator & specs
```

---

## 🗺 Roadmap

- [x] **S0–S1:** Environment audit, ADRs, golden corpus, Rust security/snapshots/broker, DOCX OOXML engine, verifier, `uda apply`
- [x] **S2:** Tier-1 multi-format parsers (`DOCX`, `PDF`, `XLSX`, `PPTX`, `MD`, `TXT`, `CSV`, `HTML`) + incremental FTS5 search
- [x] **S3:** `ChatClient`, `ModelRouter` privacy gate, `ContextPacker`, prompt-injection delimiters, 25-case Planner eval
- [x] **S4–S6:** Authenticated local API, Rust `BackendSupervisor` + keyring, React/TS 4-view UI, `L0`–`L3` autonomy, conflict saves, resource benchmarks
- [x] **S7:** External Agentic bridge (`--mode auto|relay`) + zero-dependency MCP stdio server ([ADR-005](docs/decisions/ADR-005-external-agentic-and-mcp.md))
- [ ] **Environment Build:** Install Node.js 20+ LTS (`npm install && npm run build` for Tauri desktop bundle), live Ollama model evaluation (`qwen2.5:7b`), and optional `fastapi`/`python-docx` venv packages
- [ ] **Post-MVP:** XLSX/PPTX editing, Docling/OCR plugins, multi-agent LangGraph orchestration, provenance knowledge graph, proactive workspace monitoring, Windows port

---

## 📚 Documentation Index

| Document | Purpose |
|---|---|
| [Memory.md](Memory.md) | Compact low-token session index linking all core docs & current state |
| [Implementation_Plan.md](Implementation_Plan.md) | Active narrowed vertical-slice plan (v2, `S0`–`S7`) |
| [Upgraded_Implementation_Plan.md](Upgraded_Implementation_Plan.md) | Full long-term consolidated vision (Phases 0–14 + Post-MVP) |
| [Suggestion.md](Suggestion.md) | Architectural review (`S-01`–`S-29`) and accepted defaults (`D1`–`D10`) |
| [Difference.md](Difference.md) | Side-by-side comparison of v2 vs. Upgraded plan |
| [docs/api/mcp-setup.md](docs/api/mcp-setup.md) | MCP server setup, configuration, and tool reference |
| [docs/decisions/](docs/decisions/) | Architecture Decision Records (`ADR-001` through `ADR-005`) |
| [docs/development/environment-baseline.md](docs/development/environment-baseline.md) | Verified Phase 0 hardware and toolchain baseline |

---

<div align="center">

*Built local-first with safety, determinism, and recoverability at the core.*

</div>
