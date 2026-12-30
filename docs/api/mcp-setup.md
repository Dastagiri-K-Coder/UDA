# UDA MCP Setup Guide

UDA includes a zero-dependency **MCP (Model Context Protocol)** JSON-RPC 2.0 server over `stdio` at [server.py](../../services/backend/app/mcp/server.py). It wraps UDA's existing workspace guard, FTS5 indexer, deterministic DOCX engine, `TaskOrchestrator`, and Rust `uda-broker` ([ADR-005](../decisions/ADR-005-external-agentic-and-mcp.md)).

## 1. Prerequisites

- Build the Rust broker once:
  ```bash
  cargo build --offline --manifest-path apps/desktop/src-tauri/Cargo.toml
  ```
- Python 3.12 (no extra PyPI packages required for stdio MCP).
- Optional: LibreOffice (`soffice`) for `verify_render: true` PDF verification.
- Optional: Ollama or the External Agentic server (`scripts/development/external_agentic_server.py`) for natural-language planning inside `uda_stage_edit` (explicit S-10 `plan` JSON also works with no LLM running).

## 2. Start the External Agentic Server (Optional)

```bash
# Auto mode (deterministic local S-10 simulator)
python3 scripts/development/external_agentic_server.py --mode auto --port 11434

# Relay mode (routes /api/chat via .uda/llm_relay/ to an external agent/LLM)
python3 scripts/development/external_agentic_server.py --mode relay --port 11434 --relay-dir .uda/llm_relay
```

## 3. MCP Client Configuration

Add this entry to your MCP client's configuration (replacing `/absolute/path/to/workspace` and verifying the Python/repo paths):

```json
{
  "mcpServers": {
    "uda": {
      "command": "python3",
      "args": [
        "-m",
        "app.mcp.server",
        "--workspace",
        "/absolute/path/to/workspace",
        "--ollama-url",
        "http://127.0.0.1:11434",
        "--autonomy-level",
        "l1_propose"
      ],
      "env": {
        "PYTHONPATH": "/absolute/path/to/UDA/services/backend"
      }
    }
  }
}
```

## 4. Exposed Tools (11)

| Tool | Purpose |
|---|---|
| `uda_get_prerequisites` | Check Python, LibreOffice CLI, Ollama/External Agentic reachability, and Rust broker |
| `uda_index_workspace` | Incrementally parse and FTS5-index supported documents (skips `.uda/`) |
| `uda_list_documents` | List indexed workspace documents and SHA-256 hashes |
| `uda_search_documents` | FTS5 search with section, page, and `para_id` locations |
| `uda_inspect_docx` | Extract DOCX `base_hash`, paragraph IDs/hashes, styles, and OOXML metadata |
| `uda_stage_edit` | Plan (or apply explicit S-10 `plan`), stage, and deterministically verify a DOCX edit |
| `uda_approve_task` | Approve an `L1` staged task to commit atomically via Rust `uda-broker` |
| `uda_cancel_task` | Cancel/reject a pending task without modifying workspace files |
| `uda_list_snapshots` | List pre-commit snapshots recorded for the workspace |
| `uda_rollback_snapshot` | Restore a snapshot byte-for-byte with SHA-256 tamper verification |
| `uda_get_audit_log` | Read recent audit log entries |
