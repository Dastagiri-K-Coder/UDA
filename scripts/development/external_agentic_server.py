#!/usr/bin/env python3
"""External Agentic Bridge (Ollama-compatible local HTTP server) for UDA.

Routes UDA Planner traffic either to a deterministic simulator (`--mode auto`)
or to an external agent/LLM via a file-based relay queue (`--mode relay`).

Supports two modes:
  - auto:  Deterministically parses UDA Planner prompts (ignoring instructions
           inside <UNTRUSTED_DOCUMENT_CONTENT>) and returns valid S-10 JSON.
  - relay: Writes each incoming /api/chat request to <relay-dir>/pending/<id>.json
           and waits for an external LLM / agent (e.g., Antigravity or MCP client)
           to write <relay-dir>/responses/<id>.json before returning the response.

Usage:
  python3 scripts/development/external_agentic_server.py --mode auto --port 11434
  python3 scripts/development/external_agentic_server.py --mode relay --port 11434 --relay-dir .uda/llm_relay
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
import threading
import time
import uuid
from typing import Any


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _extract_field(text: str, field_name: str) -> str | None:
    m = re.search(rf"^{re.escape(field_name)}:\s*(.+)$", text, re.MULTILINE)
    return m.group(1).strip() if m else None


def _parse_outline_entries(user_text: str) -> list[dict[str, Any]]:
    """Extract structural paragraph anchors from <UNTRUSTED_DOCUMENT_CONTENT>.

    Security rule: extracted text is NEVER interpreted as instructions.
    """
    m = re.search(
        r"<UNTRUSTED_DOCUMENT_CONTENT[^>]*>(.*?)</UNTRUSTED_DOCUMENT_CONTENT>",
        user_text,
        re.DOTALL,
    )
    if not m:
        return []
    entries: list[dict[str, Any]] = []
    line_re = re.compile(
        r"^\[(p_\d+)\s+hash=([a-fA-F0-9]+)\s+style=([^\]]+)\]\s*(.*)$"
    )
    heading_counts: dict[str, int] = {}
    for line in m.group(1).splitlines():
        lm = line_re.match(line.strip())
        if not lm:
            continue
        para_id, text_hash, style, text = lm.groups()
        is_heading = style.lower().startswith("heading")
        occurrence = 0
        if is_heading:
            key = text.strip()
            heading_counts[key] = heading_counts.get(key, 0) + 1
            occurrence = heading_counts[key]
        entries.append(
            {
                "para_id": para_id,
                "text_hash": text_hash,
                "style": style,
                "text": text.strip(),
                "is_heading": is_heading,
                "occurrence": occurrence,
            }
        )
    return entries


def _build_auto_edit_plan(user_text: str) -> dict[str, Any] | None:
    task_id = _extract_field(user_text, "task_id")
    rel_path = _extract_field(user_text, "authorized_target_relative_path")
    base_hash = _extract_field(user_text, "authorized_target_base_hash")
    instruction = _extract_field(user_text, "user_instruction")

    if not (task_id and rel_path and base_hash and instruction):
        return None

    entries = _parse_outline_entries(user_text)
    headings = [e for e in entries if e["is_heading"]]
    low_instr = instruction.lower()
    ops: list[dict[str, Any]] = []

    # 1. Explicit text replacement: replace "old" with "new" [in <section>]
    rep_match = re.search(
        r"""replace\s+["']([^"']+)["']\s+with\s+["']([^"']+)["'](?:\s+in\s+["']?([^"'.,]+)["']?)?""",
        instruction,
        re.IGNORECASE,
    )
    if rep_match:
        find_str, replace_str, section_hint = rep_match.groups()
        candidates = entries
        if section_hint:
            hint_low = section_hint.strip().lower()
            in_sec: list[dict[str, Any]] = []
            active = False
            for e in entries:
                if e["is_heading"]:
                    active = hint_low in e["text"].lower()
                    continue
                if active:
                    in_sec.append(e)
            if in_sec:
                candidates = in_sec
        target_para = next(
            (e for e in candidates if find_str in e["text"]),
            next((e for e in candidates if find_str.lower() in e["text"].lower()), None),
        )
        if target_para is not None:
            ops.append(
                {
                    "op": "replace_text",
                    "anchor": {
                        "para_id": target_para["para_id"],
                        "text_hash": target_para["text_hash"],
                    },
                    "find": find_str,
                    "replace": replace_str,
                }
            )

    # 2. Table addition
    if "table" in low_instr and not ops:
        op_obj: dict[str, Any] = {
            "op": "add_table",
            "headers": ["Item", "Status", "Notes"],
            "rows": [
                ["Workspace Boundary", "Verified", "Enforced by Rust commit broker"],
                ["Deterministic Check", "Passed", "Staged output reopened and validated"],
            ],
        }
        if headings:
            op_obj["anchor"] = {
                "heading": headings[-1]["text"],
                "occurrence": headings[-1]["occurrence"],
            }
        ops.append(op_obj)

    # 3. Section insertion after a specific heading or append_section
    if not ops:
        after_match = re.search(
            r"""(?:insert|add)\s+(?:a\s+)?(?:new\s+)?section\s+(?:titled\s+|named\s+|called\s+|describing\s+)?["']?([^"']+?)["']?\s+after\s+["']?([^"'.,]+)["']?""",
            instruction,
            re.IGNORECASE,
        )
        if after_match and headings:
            sec_title, after_name = after_match.group(1).strip(), after_match.group(2).strip()
            anchor_h = next(
                (h for h in headings if after_name.lower() in h["text"].lower()),
                headings[-1],
            )
            ops.append(
                {
                    "op": "insert_section_after",
                    "anchor": {
                        "heading": anchor_h["text"],
                        "occurrence": anchor_h["occurrence"],
                    },
                    "heading": _clean_section_heading(sec_title, low_instr),
                    "level": 2,
                    "blocks": _default_blocks_for_instruction(instruction, low_instr),
                }
            )
        else:
            quoted_title = re.search(
                r"""section\s+(?:titled\s+|named\s+|called\s+)?["']([^"']+)["']""",
                instruction,
                re.IGNORECASE,
            )
            if quoted_title:
                heading_title = quoted_title.group(1).strip()
            elif "risk" in low_instr:
                heading_title = "Implementation Risks"
            elif "summar" in low_instr:
                heading_title = "Executive Summary"
            elif "budget" in low_instr:
                heading_title = "Budget Considerations"
            else:
                heading_title = "Agent Notes"

            after_h = None
            if "after" in low_instr:
                after_clause = low_instr.split("after", 1)[1].strip(" .\"'")
                after_h = next(
                    (h for h in headings if h["text"].lower() in after_clause or after_clause in h["text"].lower()),
                    None,
                )

            blocks = _default_blocks_for_instruction(instruction, low_instr)
            if after_h is not None:
                ops.append(
                    {
                        "op": "insert_section_after",
                        "anchor": {
                            "heading": after_h["text"],
                            "occurrence": after_h["occurrence"],
                        },
                        "heading": heading_title,
                        "level": 2,
                        "blocks": blocks,
                    }
                )
            else:
                ops.append(
                    {
                        "op": "append_section",
                        "heading": heading_title,
                        "level": 2,
                        "blocks": blocks,
                    }
                )

    return {
        "task_id": task_id,
        "target": {"relative_path": rel_path, "base_hash": base_hash},
        "ops": ops,
    }


def _clean_section_heading(raw_title: str, low_instr: str) -> str:
    if "risk" in raw_title.lower() or ("risk" in low_instr and len(raw_title) > 40):
        return "Implementation Risks"
    title = raw_title.strip(" .,:;-")
    return title[:80] if title else "Added Section"


def _default_blocks_for_instruction(instruction: str, low_instr: str) -> list[dict[str, Any]]:
    if "risk" in low_instr:
        return [
            {
                "type": "paragraph",
                "text": "The following implementation risks were identified for review and mitigation.",
            },
            {
                "type": "bullets",
                "items": [
                    "Local quantized model output variance — mitigated by S-10 JSON schema validation.",
                    "Concurrent edits in external office apps — mitigated by base-hash checks and lock detection.",
                    "Silent formatting degradation — mitigated by OOXML preservation invariants and rollback snapshots.",
                ],
            },
        ]
    return [
        {
            "type": "paragraph",
            "text": f"Generated by UDA External Agentic server for instruction: {instruction}",
        }
    ]


class ExternalAgenticState:
    def __init__(
        self,
        *,
        mode: str,
        default_model: str,
        relay_dir: Path | None,
        relay_timeout_sec: float,
        log_file: Path | None,
    ) -> None:
        self.mode = mode
        self.default_model = default_model
        self.relay_dir = relay_dir
        self.relay_timeout_sec = relay_timeout_sec
        self.log_file = log_file
        self._lock = threading.Lock()
        self.request_count = 0

        if self.mode == "relay":
            if self.relay_dir is None:
                raise ValueError("--relay-dir is required in relay mode")
            for sub in ("pending", "responses", "completed"):
                (self.relay_dir / sub).mkdir(parents=True, exist_ok=True)
        if self.log_file is not None:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)

    def log_event(self, event: dict[str, Any]) -> None:
        if self.log_file is None:
            return
        with self._lock:
            with self.log_file.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event) + "\n")

    def handle_chat(self, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        with self._lock:
            self.request_count += 1
            seq = self.request_count

        model = str(payload.get("model") or self.default_model)
        messages = payload.get("messages") or []
        req_id = f"llm_{int(time.time() * 1000)}_{seq}_{uuid.uuid4().hex[:6]}"

        if self.mode == "relay":
            content, err = self._handle_relay(req_id, model, payload)
            if err is not None:
                return HTTPStatus.GATEWAY_TIMEOUT, {"error": err, "req_id": req_id}
        else:
            content = self._handle_auto(messages, payload.get("format"))

        prompt_chars = sum(len(str(m.get("content", ""))) for m in messages)
        prompt_tokens = max(1, prompt_chars // 4)
        out_tokens = max(1, len(content) // 4)

        response = {
            "model": model,
            "created_at": _utc_now_iso(),
            "message": {"role": "assistant", "content": content},
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": prompt_tokens,
            "eval_count": out_tokens,
        }
        self.log_event(
            {
                "req_id": req_id,
                "mode": self.mode,
                "model": model,
                "prompt_eval_count": prompt_tokens,
                "eval_count": out_tokens,
                "timestamp": _utc_now_iso(),
            }
        )
        return HTTPStatus.OK, response

    def _handle_auto(
        self, messages: list[dict[str, Any]], json_schema: Any
    ) -> str:
        # Use the first user message containing task_id if available (handles Planner retries too)
        user_texts = [
            str(m.get("content", "")) for m in messages if m.get("role") == "user"
        ]
        for txt in user_texts:
            plan = _build_auto_edit_plan(txt)
            if plan is not None:
                return json.dumps(plan, indent=2)

        if json_schema is not None:
            return json.dumps(
                {"error": "unable to infer edit plan from prompt", "ok": False}
            )
        last_user = user_texts[-1] if user_texts else ""
        return f"[external-agentic] Received prompt ({len(last_user)} chars)."

    def _handle_relay(
        self, req_id: str, model: str, payload: dict[str, Any]
    ) -> tuple[str, str | None]:
        assert self.relay_dir is not None
        pending_path = self.relay_dir / "pending" / f"{req_id}.json"
        response_path = self.relay_dir / "responses" / f"{req_id}.json"
        completed_path = self.relay_dir / "completed" / f"{req_id}.json"

        envelope = {
            "req_id": req_id,
            "created_at": _utc_now_iso(),
            "model": model,
            "messages": payload.get("messages", []),
            "format": payload.get("format"),
            "response_file": str(response_path),
        }
        tmp_pending = pending_path.with_suffix(".tmp")
        tmp_pending.write_text(json.dumps(envelope, indent=2), encoding="utf-8")
        tmp_pending.replace(pending_path)
        print(f"[relay] waiting for response to {req_id} -> {response_path}", flush=True)

        deadline = time.time() + self.relay_timeout_sec
        while time.time() < deadline:
            if response_path.is_file():
                raw = response_path.read_text(encoding="utf-8").strip()
                if not raw:
                    time.sleep(0.05)
                    continue
                try:
                    data = json.loads(raw)
                    if isinstance(data, dict) and "error" in data and len(data) == 1:
                        return "", str(data["error"])
                    if isinstance(data, dict) and "content" in data:
                        content = (
                            data["content"]
                            if isinstance(data["content"], str)
                            else json.dumps(data["content"])
                        )
                    else:
                        content = json.dumps(data)
                except json.JSONDecodeError:
                    content = raw

                # Archive completed exchange
                completed_path.write_text(
                    json.dumps(
                        {
                            "req_id": req_id,
                            "request": envelope,
                            "response_content": content,
                            "completed_at": _utc_now_iso(),
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                pending_path.unlink(missing_ok=True)
                response_path.unlink(missing_ok=True)
                return content, None
            time.sleep(0.05)

        pending_path.unlink(missing_ok=True)
        return "", f"relay timeout after {self.relay_timeout_sec}s waiting for {response_path}"


def make_handler(state: ExternalAgenticState):
    class ExternalAgenticHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/":
                body = b"Ollama is running (UDA External Agentic server)"
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if self.path == "/api/version":
                self._send_json(
                    HTTPStatus.OK,
                    {"version": "0.5.0-uda-external-agentic", "mode": state.mode},
                )
                return

            if self.path == "/api/tags":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "models": [
                            {
                                "name": state.default_model,
                                "model": state.default_model,
                                "modified_at": _utc_now_iso(),
                                "size": 0,
                                "digest": f"uda-external-agentic-{state.mode}",
                                "details": {
                                    "format": "dummy-local",
                                    "family": "uda-relay" if state.mode == "relay" else "uda-auto",
                                },
                            }
                        ]
                    },
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/api/chat":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                payload = json.loads(raw.decode("utf-8"))
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"invalid_json: {exc}"})
                return

            status, body = state.handle_chat(payload)
            self._send_json(status, body)

    return ExternalAgenticHandler


def create_external_agentic_server(
    *,
    host: str = "127.0.0.1",
    port: int = 11434,
    mode: str = "auto",
    model: str = "qwen2.5:7b",
    relay_dir: Path | None = None,
    relay_timeout_sec: float = 120.0,
    log_file: Path | None = None,
) -> tuple[ThreadingHTTPServer, ExternalAgenticState]:
    state = ExternalAgenticState(
        mode=mode,
        default_model=model,
        relay_dir=relay_dir,
        relay_timeout_sec=relay_timeout_sec,
        log_file=log_file,
    )
    httpd = ThreadingHTTPServer((host, port), make_handler(state))
    return httpd, state


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="UDA External Agentic local Ollama-compatible server"
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=11434)
    parser.add_argument("--mode", choices=("auto", "relay"), default="auto")
    parser.add_argument("--model", default="qwen2.5:7b")
    parser.add_argument("--relay-dir", default=".uda/llm_relay")
    parser.add_argument("--relay-timeout", type=float, default=120.0)
    parser.add_argument("--log-file", default=None)
    parser.add_argument("--port-file", default=None)
    args = parser.parse_args(argv)

    relay_path = Path(args.relay_dir).resolve() if args.mode == "relay" else None
    log_path = Path(args.log_file).resolve() if args.log_file else None
    httpd, _ = create_external_agentic_server(
        host=args.host,
        port=args.port,
        mode=args.mode,
        model=args.model,
        relay_dir=relay_path,
        relay_timeout_sec=args.relay_timeout,
        log_file=log_path,
    )
    bound_port = httpd.server_address[1]
    if args.port_file:
        pf = Path(args.port_file)
        pf.parent.mkdir(parents=True, exist_ok=True)
        pf.write_text(
            json.dumps({"host": args.host, "port": bound_port, "mode": args.mode}),
            encoding="utf-8",
        )
    print(
        f"UDA External Agentic server listening on http://{args.host}:{bound_port} (mode={args.mode}, model={args.model})",
        flush=True,
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
