from __future__ import annotations

import argparse
from dataclasses import asdict
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
from typing import Any
from urllib.parse import parse_qs, urlparse
import urllib.error
import urllib.request
import uuid

from app.config.settings import AutonomyLevel, PrivacyMode, Settings
from app.core.rust_broker import RustBrokerClient
from app.core.workspace_guard import WorkspaceBoundaryError, resolve_safe_path
from app.database.sqlite_store import SQLiteStore
from app.documents.docx_ooxml import inspect_docx
from app.documents.indexer import index_workspace
from app.intelligence.chat_client import OllamaHttpClient
from app.intelligence.model_router import ModelRouter
from app.intelligence.planner import Planner
from app.orchestration.task_orchestrator import AutonomyDeniedError, TaskOrchestrator
from app.schemas.edit_ops import EditPlan, EditSchemaError


def _probe_ollama_endpoint(ollama_url: str, timeout_sec: float = 0.5) -> dict[str, Any]:
    url = f"{ollama_url.rstrip('/')}/api/version"
    req = urllib.request.Request(url, method="GET")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout_sec) as resp:
            if resp.status == 200:
                payload = json.loads(resp.read().decode("utf-8"))
                return {
                    "ok": True,
                    "reachable": True,
                    "url": ollama_url,
                    "version": payload.get("version"),
                    "mode": payload.get("mode", "ollama"),
                }
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        pass
    return {"ok": False, "reachable": False, "url": ollama_url, "version": None, "mode": None}


def check_prerequisites(settings: Settings | None = None) -> dict[str, Any]:
    """First-run external prerequisite status (S-22)."""
    broker = RustBrokerClient()
    ollama_bin = shutil.which("ollama")
    ollama_url = settings.ollama_url if settings is not None else os.environ.get("UDA_OLLAMA_URL", "http://127.0.0.1:11434")
    endpoint = _probe_ollama_endpoint(ollama_url)
    return {
        "python": {"ok": True, "version": f"{os.sys.version_info.major}.{os.sys.version_info.minor}.{os.sys.version_info.micro}"},
        "libreoffice": {"ok": shutil.which("soffice") is not None, "path": shutil.which("soffice")},
        "ollama": {
            "ok": (ollama_bin is not None) or bool(endpoint["reachable"]),
            "path": ollama_bin,
            "endpoint": endpoint,
        },
        "rust_broker": {"ok": broker.broker_bin.is_file(), "path": str(broker.broker_bin)},
    }


class BackendContext:
    def __init__(self, settings: Settings, session_token: str) -> None:
        self.settings = settings
        self.session_token = session_token
        self.broker = RustBrokerClient()
        self.broker.init_workspace(settings.workspace_root, settings.workspace_root.name)
        self.store = SQLiteStore(settings.db_path)
        self.store.apply_migrations()
        self.workspace_id = self._ensure_workspace_row()
        self.local_client = OllamaHttpClient(base_url=settings.ollama_url)
        self.router = ModelRouter(settings, local_client=self.local_client)
        self.planner = Planner(self.router)
        self.orchestrator = TaskOrchestrator(
            settings=settings,
            store=self.store,
            planner=self.planner,
            broker=self.broker,
        )

    def _ensure_workspace_row(self) -> str:
        root_str = str(self.settings.workspace_root.resolve())
        row = self.store._conn.execute(
            "SELECT id FROM workspaces WHERE root_path = ?", (root_str,)
        ).fetchone()
        if row:
            return row["id"]
        ws_id = f"ws_{uuid.uuid4().hex[:10]}"
        self.store.upsert_workspace(
            ws_id,
            self.settings.workspace_root.name,
            root_str,
            self.settings.autonomy_level.value,
            self.settings.privacy_mode.value,
        )
        return ws_id

    def close(self) -> None:
        self.store.close()


def _serialize_task(t: Any) -> dict[str, Any]:
    return {
        "task_id": t.task_id,
        "workspace_id": t.workspace_id,
        "instruction": t.instruction,
        "target_relative_path": t.target_relative_path,
        "autonomy_level": t.autonomy_level.value,
        "status": t.status,
        "plan": (
            {
                "task_id": t.plan.task_id,
                "target": asdict(t.plan.target),
                "ops": t.plan.ops,
            }
            if t.plan
            else None
        ),
        "diff_preview": t.diff_preview,
        "verification": asdict(t.verification) if t.verification else None,
        "snapshot_id": t.snapshot_id,
        "audit_id": t.audit_id,
        "conflict_relative_path": t.conflict_relative_path,
        "error": t.error,
    }


def make_handler(ctx: BackendContext, bound_port_getter: Any):
    class UDAHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            # Keep structured/clean stdout; never log headers or tokens.
            return

        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _authorize(self) -> bool:
            port = bound_port_getter()
            host = self.headers.get("Host", "")
            allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
            if host and host not in allowed_hosts:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "invalid_host_header"})
                return False

            origin = self.headers.get("Origin")
            if origin is not None:
                allowed_origins = {
                    f"http://127.0.0.1:{port}",
                    f"http://localhost:{port}",
                    "http://127.0.0.1:5173",
                    "http://localhost:5173",
                    "tauri://localhost",
                    "http://tauri.localhost",
                }
                if origin not in allowed_origins:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "invalid_origin_header"})
                    return False

            token = self.headers.get("X-UDA-Token", "")
            if not token or not hmac.compare_digest(token, ctx.session_token):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
                return False
            return True

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1:5173")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-UDA-Token")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            if not self._authorize():
                return
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/health":
                self._send_json(HTTPStatus.OK, {"status": "ok", "workspace_id": ctx.workspace_id})
                return

            if path == "/api/v1/system/prerequisites":
                self._send_json(HTTPStatus.OK, check_prerequisites(ctx.settings))
                return

            if path == "/api/v1/workspaces":
                rows = ctx.store._conn.execute("SELECT * FROM workspaces").fetchall()
                self._send_json(HTTPStatus.OK, {"workspaces": [dict(r) for r in rows]})
                return

            if path == "/api/v1/documents":
                rows = ctx.store._conn.execute(
                    "SELECT id, relative_path, file_name, extension, sha256, size_bytes, indexed_at_ms "
                    "FROM documents WHERE workspace_id = ? ORDER BY relative_path",
                    (ctx.workspace_id,),
                ).fetchall()
                self._send_json(HTTPStatus.OK, {"documents": [dict(r) for r in rows]})
                return

            if path == "/api/v1/tasks":
                tasks = [_serialize_task(t) for t in ctx.orchestrator.list_tasks()]
                self._send_json(HTTPStatus.OK, {"tasks": tasks})
                return

            if path.startswith("/api/v1/tasks/"):
                task_id = path.removeprefix("/api/v1/tasks/").strip("/")
                t = ctx.orchestrator.get_task(task_id)
                if t is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "task_not_found"})
                    return
                self._send_json(HTTPStatus.OK, _serialize_task(t))
                return

            if path == "/api/v1/snapshots":
                rows = ctx.store._conn.execute(
                    "SELECT * FROM snapshots WHERE workspace_id = ? ORDER BY created_at_ms DESC",
                    (ctx.workspace_id,),
                ).fetchall()
                self._send_json(HTTPStatus.OK, {"snapshots": [dict(r) for r in rows]})
                return

            if path == "/api/v1/audit":
                qs = parse_qs(parsed.query)
                limit = int(qs.get("limit", ["50"])[0])
                rows = ctx.store._conn.execute(
                    "SELECT * FROM audit_logs ORDER BY created_at_ms DESC LIMIT ?",
                    (limit,),
                ).fetchall()
                self._send_json(HTTPStatus.OK, {"audit_logs": [dict(r) for r in rows]})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

        def do_POST(self) -> None:  # noqa: N802
            if not self._authorize():
                return
            path = urlparse(self.path).path
            try:
                body = self._read_json_body()
            except Exception:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_json"})
                return

            if path == "/api/v1/workspaces/settings":
                autonomy = body.get("autonomy_level")
                privacy = body.get("privacy_mode")
                try:
                    new_autonomy = (
                        AutonomyLevel(autonomy) if autonomy else ctx.settings.autonomy_level
                    )
                    new_privacy = (
                        PrivacyMode(privacy) if privacy else ctx.settings.privacy_mode
                    )
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                ctx.settings = Settings(
                    workspace_root=ctx.settings.workspace_root,
                    ollama_url=ctx.settings.ollama_url,
                    default_local_model=ctx.settings.default_local_model,
                    privacy_mode=new_privacy,
                    autonomy_level=new_autonomy,
                    allow_cloud_upload=bool(
                        body.get("allow_cloud_upload", ctx.settings.allow_cloud_upload)
                    ),
                )
                ctx.router.settings = ctx.settings
                ctx.orchestrator.settings = ctx.settings
                ctx.store.upsert_workspace(
                    ctx.workspace_id,
                    ctx.settings.workspace_root.name,
                    str(ctx.settings.workspace_root.resolve()),
                    new_autonomy.value,
                    new_privacy.value,
                )
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "autonomy_level": new_autonomy.value,
                        "privacy_mode": new_privacy.value,
                    },
                )
                return

            if path == "/api/v1/documents/index":
                summary = index_workspace(
                    ctx.settings.workspace_root, ctx.workspace_id, ctx.store
                )
                self._send_json(HTTPStatus.OK, asdict(summary))
                return

            if path == "/api/v1/documents/search":
                q = str(body.get("query", "")).strip()
                if not q:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "query_required"})
                    return
                hits = ctx.store.search_fts(q, limit=int(body.get("limit", 20)))
                self._send_json(HTTPStatus.OK, {"hits": [asdict(h) for h in hits]})
                return

            if path == "/api/v1/documents/inspect":
                rel = str(body.get("relative_path", ""))
                try:
                    target = resolve_safe_path(ctx.settings.workspace_root, rel)
                    inspected = inspect_docx(target, relative_path=rel)
                    self._send_json(HTTPStatus.OK, asdict(inspected))
                except (WorkspaceBoundaryError, Exception) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            if path == "/api/v1/tasks":
                instruction = str(body.get("instruction", "")).strip()
                target_rel = str(body.get("target_relative_path", "")).strip()
                if not instruction or not target_rel:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "instruction and target_relative_path are required"},
                    )
                    return
                raw_plan = body.get("plan")
                explicit_plan = None
                if raw_plan is not None:
                    try:
                        explicit_plan = EditPlan.from_dict(raw_plan)
                    except EditSchemaError as exc:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                        return
                req_auto = (
                    AutonomyLevel(body["autonomy_level"])
                    if "autonomy_level" in body and body["autonomy_level"]
                    else None
                )
                try:
                    state = ctx.orchestrator.run_edit_task(
                        workspace_id=ctx.workspace_id,
                        instruction=instruction,
                        target_relative_path=target_rel,
                        requested_autonomy=req_auto,
                        explicit_plan=explicit_plan,
                        verify_render=bool(body.get("verify_render", False)),
                    )
                    self._send_json(HTTPStatus.OK, _serialize_task(state))
                except AutonomyDeniedError as exc:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": str(exc)})
                return

            if path.startswith("/api/v1/tasks/") and path.endswith("/approve"):
                task_id = path.removeprefix("/api/v1/tasks/").removesuffix("/approve").strip("/")
                try:
                    state = ctx.orchestrator.approve_task(task_id)
                    self._send_json(HTTPStatus.OK, _serialize_task(state))
                except KeyError:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "task_not_found"})
                except Exception as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            if path.startswith("/api/v1/tasks/") and path.endswith("/cancel"):
                task_id = path.removeprefix("/api/v1/tasks/").removesuffix("/cancel").strip("/")
                try:
                    state = ctx.orchestrator.cancel_task(task_id)
                    self._send_json(HTTPStatus.OK, _serialize_task(state))
                except KeyError:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "task_not_found"})
                return

            if path == "/api/v1/snapshots/rollback":
                snap_id = str(body.get("snapshot_id", "")).strip()
                if not snap_id:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "snapshot_id_required"})
                    return
                try:
                    res = ctx.broker.restore_snapshot(ctx.settings.workspace_root, snap_id)
                    ctx.store.record_audit_log(
                        action="snapshot_rollback",
                        status="ok",
                        workspace_id=ctx.workspace_id,
                        target_path=res.get("target_path"),
                        details_json=json.dumps(res),
                    )
                    self._send_json(HTTPStatus.OK, res)
                except Exception as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    return UDAHandler


def create_server(
    settings: Settings,
    *,
    session_token: str | None = None,
    host: str = "127.0.0.1",
    port: int = 0,
) -> tuple[ThreadingHTTPServer, BackendContext]:
    token = session_token or os.environ.get("UDA_SESSION_TOKEN") or secrets.token_urlsafe(24)
    ctx = BackendContext(settings, token)
    server_port = [0]
    handler_cls = make_handler(ctx, lambda: server_port[0])
    httpd = ThreadingHTTPServer((host, port), handler_cls)
    server_port[0] = httpd.server_address[1]
    return httpd, ctx


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="UDA Authenticated Local Backend Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    httpd, ctx = create_server(settings, host=args.host, port=args.port)
    bound_port = httpd.server_address[1]

    port_file = os.environ.get("UDA_PORT_FILE")
    if port_file:
        pf = Path(port_file)
        pf.parent.mkdir(parents=True, exist_ok=True)
        pf.write_text(json.dumps({"host": args.host, "port": bound_port}), encoding="utf-8")

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        ctx.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
