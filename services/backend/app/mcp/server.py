"""Zero-dependency MCP (Model Context Protocol) JSON-RPC 2.0 server over stdio.

Thin, security-preserving adapter over UDA's existing BackendContext,
TaskOrchestrator, deterministic DOCX engine, and Rust `uda-broker` (ADR-005).

Non-negotiable invariants preserved:
- Rust `uda-broker` remains the sole write path to workspace files (ADR-001).
- No raw filesystem write or shell tools are exposed.
- Every path passes through `resolve_safe_path` inside the configured workspace.
- Workspace autonomy defaults to `L1 Propose` (task overrides can only lower).
- Stdout carries strictly newline-delimited JSON-RPC 2.0 messages.

Usage:
  python3 -m app.mcp.server --workspace /path/to/workspace [--ollama-url http://127.0.0.1:11434]
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import secrets
import sys
from typing import Any, TextIO

from app.api.server import BackendContext, _serialize_task, check_prerequisites
from app.config.settings import AutonomyLevel, Settings
from app.core.workspace_guard import WorkspaceBoundaryError, resolve_safe_path
from app.documents.docx_ooxml import inspect_docx
from app.documents.indexer import index_workspace
from app.orchestration.task_orchestrator import AutonomyDeniedError
from app.schemas.edit_ops import EditPlan, EditSchemaError

MCP_PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "uda-mcp"
SERVER_VERSION = "0.1.0"

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "uda_get_prerequisites",
        "description": "Report status of UDA runtime prerequisites (Python, LibreOffice CLI, Ollama/External Agentic endpoint, Rust broker).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "uda_index_workspace",
        "description": "Incrementally parse and FTS5-index all supported documents inside the authorized workspace (skips .uda/ and unchanged SHA-256 hashes).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "uda_list_documents",
        "description": "List indexed documents and metadata (relative_path, extension, sha256, size_bytes) in the authorized workspace.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "uda_search_documents",
        "description": "Search indexed workspace content using SQLite FTS5 and return source-located snippets (section, page_number, para_id).",
        "inputSchema": {
            "type": "object",
            "required": ["query"],
            "properties": {
                "query": {"type": "string", "minLength": 1},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "uda_inspect_docx",
        "description": "Inspect a DOCX document inside the workspace, returning SHA-256 base_hash, paragraph IDs/hashes, styles, heading levels, and OOXML part metadata.",
        "inputSchema": {
            "type": "object",
            "required": ["relative_path"],
            "properties": {
                "relative_path": {"type": "string", "minLength": 1},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "uda_stage_edit",
        "description": (
            "Plan (via Ollama/External Agentic or explicit S-10 JSON plan), stage in .uda/staging/<task_id>/, "
            "and deterministically verify a DOCX edit. Defaults to L1 Propose (awaiting_approval + diff_preview); "
            "task autonomy overrides can only lower the workspace autonomy level."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["instruction", "target_relative_path"],
            "properties": {
                "instruction": {"type": "string", "minLength": 1},
                "target_relative_path": {"type": "string", "minLength": 1},
                "plan": {
                    "type": "object",
                    "description": "Optional explicit EditPlan conforming to packages/contracts/schemas/edit-ops.schema.json.",
                },
                "autonomy_level": {
                    "type": "string",
                    "enum": [lvl.value for lvl in AutonomyLevel],
                },
                "verify_render": {
                    "type": "boolean",
                    "default": False,
                    "description": "Run headless LibreOffice PDF render check on the staged DOCX.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "uda_approve_task",
        "description": "Approve a staged L1 task so the Rust uda-broker verifies base_hash/locks, takes a snapshot, and atomically commits the file.",
        "inputSchema": {
            "type": "object",
            "required": ["task_id"],
            "properties": {
                "task_id": {"type": "string", "minLength": 1},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "uda_cancel_task",
        "description": "Cancel or reject a pending/awaiting_approval task without mutating workspace files.",
        "inputSchema": {
            "type": "object",
            "required": ["task_id"],
            "properties": {
                "task_id": {"type": "string", "minLength": 1},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "uda_list_snapshots",
        "description": "List verified pre-commit snapshots recorded for the authorized workspace.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "uda_rollback_snapshot",
        "description": "Restore a previous version byte-for-byte via the Rust snapshot engine (with SHA-256 tamper verification).",
        "inputSchema": {
            "type": "object",
            "required": ["snapshot_id"],
            "properties": {
                "snapshot_id": {"type": "string", "minLength": 1},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "uda_get_audit_log",
        "description": "Read recent workspace audit log entries recorded by UDA and the Rust broker.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
            },
            "additionalProperties": False,
        },
    },
]


class UdaMcpDispatcher:
    """Dispatches MCP JSON-RPC 2.0 requests against a UDA BackendContext."""

    def __init__(self, ctx: BackendContext) -> None:
        self.ctx = ctx

    def handle_request(self, request: dict[str, Any]) -> dict[str, Any] | None:
        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}

        # Notifications have no id and produce no response.
        if req_id is None and isinstance(method, str) and method.startswith("notifications/"):
            return None

        if method == "initialize":
            return _rpc_result(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                },
            )

        if method == "ping":
            return _rpc_result(req_id, {})

        if method == "tools/list":
            return _rpc_result(req_id, {"tools": TOOL_DEFINITIONS})

        if method == "tools/call":
            if not isinstance(params, dict):
                return _rpc_error(req_id, -32602, "params must be an object")
            tool_name = params.get("name")
            arguments = params.get("arguments") or {}
            if not isinstance(tool_name, str) or not isinstance(arguments, dict):
                return _rpc_error(req_id, -32602, "invalid tool call parameters")
            return self._call_tool(req_id, tool_name, arguments)

        return _rpc_error(req_id, -32601, f"method not found: {method!r}")

    def _call_tool(
        self, req_id: Any, tool_name: str, args: dict[str, Any]
    ) -> dict[str, Any]:
        try:
            payload = self._execute_tool(tool_name, args)
            return _rpc_result(
                req_id,
                {
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                    "structuredContent": payload,
                    "isError": False,
                },
            )
        except KeyError as exc:
            return _rpc_error(req_id, -32601, str(exc))
        except (WorkspaceBoundaryError, AutonomyDeniedError, EditSchemaError, ValueError) as exc:
            return _rpc_result(
                req_id,
                {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                    "isError": True,
                },
            )
        except Exception as exc:
            return _rpc_result(
                req_id,
                {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                    "isError": True,
                },
            )

    def _execute_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        ctx = self.ctx

        if name == "uda_get_prerequisites":
            return check_prerequisites(ctx.settings)

        if name == "uda_index_workspace":
            summary = index_workspace(ctx.settings.workspace_root, ctx.workspace_id, ctx.store)
            return asdict(summary)

        if name == "uda_list_documents":
            rows = ctx.store._conn.execute(
                "SELECT id, relative_path, file_name, extension, sha256, size_bytes, indexed_at_ms "
                "FROM documents WHERE workspace_id = ? ORDER BY relative_path",
                (ctx.workspace_id,),
            ).fetchall()
            return {"documents": [dict(r) for r in rows]}

        if name == "uda_search_documents":
            query = str(args.get("query", "")).strip()
            if not query:
                raise ValueError("query is required")
            limit = int(args.get("limit", 20))
            hits = ctx.store.search_fts(query, limit=limit)
            return {"hits": [asdict(h) for h in hits]}

        if name == "uda_inspect_docx":
            rel = str(args.get("relative_path", "")).strip()
            if not rel:
                raise ValueError("relative_path is required")
            target = resolve_safe_path(ctx.settings.workspace_root, rel)
            return asdict(inspect_docx(target, relative_path=rel))

        if name == "uda_stage_edit":
            instruction = str(args.get("instruction", "")).strip()
            target_rel = str(args.get("target_relative_path", "")).strip()
            if not instruction or not target_rel:
                raise ValueError("instruction and target_relative_path are required")
            # Validate requested target path upfront via workspace guard.
            resolve_safe_path(ctx.settings.workspace_root, target_rel)

            explicit_plan = None
            raw_plan = args.get("plan")
            if raw_plan is not None:
                explicit_plan = EditPlan.from_dict(raw_plan)
                if explicit_plan.target.relative_path != target_rel:
                    raise WorkspaceBoundaryError(
                        f"Plan target {explicit_plan.target.relative_path!r} does not match authorized target {target_rel!r}"
                    )

            req_auto = (
                AutonomyLevel(args["autonomy_level"])
                if args.get("autonomy_level")
                else None
            )
            state = ctx.orchestrator.run_edit_task(
                workspace_id=ctx.workspace_id,
                instruction=instruction,
                target_relative_path=target_rel,
                requested_autonomy=req_auto,
                explicit_plan=explicit_plan,
                verify_render=bool(args.get("verify_render", False)),
            )
            return _serialize_task(state)

        if name == "uda_approve_task":
            task_id = str(args.get("task_id", "")).strip()
            if not task_id:
                raise ValueError("task_id is required")
            return _serialize_task(ctx.orchestrator.approve_task(task_id))

        if name == "uda_cancel_task":
            task_id = str(args.get("task_id", "")).strip()
            if not task_id:
                raise ValueError("task_id is required")
            return _serialize_task(ctx.orchestrator.cancel_task(task_id))

        if name == "uda_list_snapshots":
            rows = ctx.store._conn.execute(
                "SELECT * FROM snapshots WHERE workspace_id = ? ORDER BY created_at_ms DESC",
                (ctx.workspace_id,),
            ).fetchall()
            return {"snapshots": [dict(r) for r in rows]}

        if name == "uda_rollback_snapshot":
            snap_id = str(args.get("snapshot_id", "")).strip()
            if not snap_id:
                raise ValueError("snapshot_id is required")
            res = ctx.broker.restore_snapshot(ctx.settings.workspace_root, snap_id)
            ctx.store.record_audit_log(
                action="mcp_snapshot_rollback",
                status="ok",
                workspace_id=ctx.workspace_id,
                target_path=res.get("target_path"),
                details_json=json.dumps(res),
            )
            return res

        if name == "uda_get_audit_log":
            limit = int(args.get("limit", 50))
            rows = ctx.store._conn.execute(
                "SELECT * FROM audit_logs ORDER BY created_at_ms DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return {"audit_logs": [dict(r) for r in rows]}

        raise KeyError(f"unknown tool: {name}")


def _rpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _rpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def serve_stdio(
    dispatcher: UdaMcpDispatcher,
    *,
    in_stream: TextIO | None = None,
    out_stream: TextIO | None = None,
) -> None:
    inp = in_stream or sys.stdin
    out = out_stream or sys.stdout

    while True:
        line = inp.readline()
        if not line:
            break
        raw = line.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError as exc:
            resp = _rpc_error(None, -32700, f"parse error: {exc}")
            out.write(json.dumps(resp) + "\n")
            out.flush()
            continue

        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            resp = _rpc_error(
                msg.get("id") if isinstance(msg, dict) else None,
                -32600,
                "invalid JSON-RPC 2.0 request",
            )
            out.write(json.dumps(resp) + "\n")
            out.flush()
            continue

        resp = dispatcher.handle_request(msg)
        if resp is not None:
            out.write(json.dumps(resp) + "\n")
            out.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="UDA MCP Server (JSON-RPC 2.0 over stdio)")
    parser.add_argument(
        "--workspace",
        default=os.environ.get("UDA_WORKSPACE_ROOT", "."),
        help="Authorized workspace directory",
    )
    parser.add_argument(
        "--ollama-url",
        default=os.environ.get("UDA_OLLAMA_URL", "http://127.0.0.1:11434"),
        help="Local Ollama or External Agentic server URL",
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("UDA_LOCAL_MODEL", "qwen2.5:7b"),
    )
    parser.add_argument(
        "--autonomy-level",
        choices=[lvl.value for lvl in AutonomyLevel],
        default=os.environ.get("UDA_AUTONOMY_LEVEL", AutonomyLevel.L1_PROPOSE.value),
    )
    args = parser.parse_args(argv)

    base_settings = Settings.from_env(Path(args.workspace).resolve())
    settings = Settings(
        workspace_root=base_settings.workspace_root,
        ollama_url=args.ollama_url,
        default_local_model=args.model,
        privacy_mode=base_settings.privacy_mode,
        autonomy_level=AutonomyLevel(args.autonomy_level),
        allow_cloud_upload=base_settings.allow_cloud_upload,
    )
    ctx = BackendContext(settings, session_token=secrets.token_urlsafe(24))
    try:
        serve_stdio(UdaMcpDispatcher(ctx))
    finally:
        ctx.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
