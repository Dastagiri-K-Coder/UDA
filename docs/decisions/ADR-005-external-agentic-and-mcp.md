# ADR-005: External Agentic Server and MCP Stdio Adapter

- **Status:** Accepted
- **Context:** UDA needs to be usable and testable end-to-end with external AI agents and IDEs (and before local Ollama or the Node.js desktop shell are installed), without weakening the Core Design Lock.
- **Decision:**
  1. Rename the Ollama-compatible bridge script from `dummy_ollama_server.py` to `scripts/development/external_agentic_server.py` with two modes:
     - `--mode auto`: deterministic local S-10 planner simulator for unattended E2E verification.
     - `--mode relay`: file-queue relay (`.uda/llm_relay/{pending,responses,completed}/`) allowing an external agent/LLM to answer `/api/chat` requests directly.
  2. Add a zero-dependency **MCP (Model Context Protocol) JSON-RPC 2.0 server over stdio** (`services/backend/app/mcp/server.py`) that acts strictly as a thin adapter over `BackendContext`, `TaskOrchestrator`, `resolve_safe_path`, and Rust `uda-broker`.
  3. **Security & privacy invariants:**
     - MCP exposes only 11 schema-validated tools — zero raw filesystem write or shell execution tools.
     - Every workspace mutation still passes through `.uda/staging/<task_id>/`, deterministic verification, `L1 Propose` approval by default (task overrides can only lower autonomy), and Rust `uda-broker`.
     - Connecting a *cloud* MCP client counts as an explicit user-authorized external data channel; document content returned to the MCP client is never uploaded silently.
