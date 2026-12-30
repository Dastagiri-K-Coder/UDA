from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "services" / "backend"))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "development"))

from app.core.rust_broker import RustBrokerClient
from app.documents.docx_ooxml import create_minimal_docx, inspect_docx
from external_agentic_server import create_external_agentic_server


class McpServerTests(unittest.TestCase):
    def _send(self, proc: subprocess.Popen[str], msg: dict) -> dict | None:
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()
        if "id" not in msg:
            return None
        line = proc.stdout.readline()
        if not line:
            stderr_text = proc.stderr.read() if proc.stderr else ""
            self.fail(f"MCP server closed stdout unexpectedly; stderr={stderr_text}")
        return json.loads(line)

    def test_mcp_stdio_full_workflow_and_security_boundaries(self) -> None:
        broker = RustBrokerClient()
        if not broker.broker_bin.is_file():
            self.skipTest("uda-broker binary not built")

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            doc_path = ws / "report.docx"
            create_minimal_docx(
                doc_path,
                "MCP Test Report",
                [
                    ("1. Summary", ["MCP integrates safely with UDA."]),
                    ("2. Findings", ["Rust broker protects every workspace write."]),
                ],
            )
            orig_bytes = doc_path.read_bytes()

            ext_srv, _ = create_external_agentic_server(
                host="127.0.0.1", port=0, mode="auto", model="qwen2.5:7b"
            )
            ext_port = ext_srv.server_address[1]
            ext_url = f"http://127.0.0.1:{ext_port}"
            t_ext = threading.Thread(target=ext_srv.serve_forever, daemon=True)
            t_ext.start()

            env = os.environ.copy()
            env["PYTHONPATH"] = str(REPO_ROOT / "services" / "backend")
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "app.mcp.server",
                    "--workspace",
                    str(ws),
                    "--ollama-url",
                    ext_url,
                    "--autonomy-level",
                    "l1_propose",
                ],
                cwd=str(REPO_ROOT / "services" / "backend"),
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )

            try:
                # 1. MCP handshake
                init = self._send(
                    proc,
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "initialize",
                        "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}},
                    },
                )
                assert init is not None
                self.assertEqual(init["result"]["serverInfo"]["name"], "uda-mcp")
                self._send(proc, {"jsonrpc": "2.0", "method": "notifications/initialized"})

                # 2. Tool discovery
                listed = self._send(proc, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
                assert listed is not None
                tool_names = {t["name"] for t in listed["result"]["tools"]}
                self.assertIn("uda_stage_edit", tool_names)
                self.assertIn("uda_approve_task", tool_names)
                self.assertIn("uda_rollback_snapshot", tool_names)
                self.assertEqual(len(tool_names), 11)

                # 3. Prerequisites detects External Agentic endpoint
                prereqs = self._send(
                    proc,
                    {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "uda_get_prerequisites", "arguments": {}}},
                )
                assert prereqs is not None
                self.assertFalse(prereqs["result"]["isError"])
                self.assertTrue(prereqs["result"]["structuredContent"]["ollama"]["endpoint"]["reachable"])

                # 4. Index, list & search
                idx = self._send(
                    proc,
                    {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "uda_index_workspace", "arguments": {}}},
                )
                assert idx is not None
                self.assertEqual(idx["result"]["structuredContent"]["indexed_files"], 1)

                docs = self._send(
                    proc,
                    {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "uda_list_documents", "arguments": {}}},
                )
                assert docs is not None
                self.assertEqual(docs["result"]["structuredContent"]["documents"][0]["relative_path"], "report.docx")

                hits = self._send(
                    proc,
                    {
                        "jsonrpc": "2.0",
                        "id": 6,
                        "method": "tools/call",
                        "params": {"name": "uda_search_documents", "arguments": {"query": "Rust broker"}},
                    },
                )
                assert hits is not None
                self.assertEqual(len(hits["result"]["structuredContent"]["hits"]), 1)

                # 5. Security boundary: reject traversal & .uda access
                bad_path = self._send(
                    proc,
                    {
                        "jsonrpc": "2.0",
                        "id": 7,
                        "method": "tools/call",
                        "params": {"name": "uda_inspect_docx", "arguments": {"relative_path": "../etc/passwd"}},
                    },
                )
                assert bad_path is not None
                self.assertTrue(bad_path["result"]["isError"])

                bad_uda = self._send(
                    proc,
                    {
                        "jsonrpc": "2.0",
                        "id": 8,
                        "method": "tools/call",
                        "params": {"name": "uda_inspect_docx", "arguments": {"relative_path": ".uda/uda.db"}},
                    },
                )
                assert bad_uda is not None
                self.assertTrue(bad_uda["result"]["isError"])

                # 6. Explicit plan target mismatch rejected
                bad_plan = self._send(
                    proc,
                    {
                        "jsonrpc": "2.0",
                        "id": 9,
                        "method": "tools/call",
                        "params": {
                            "name": "uda_stage_edit",
                            "arguments": {
                                "instruction": "Edit",
                                "target_relative_path": "report.docx",
                                "plan": {
                                    "task_id": "t_bad_target",
                                    "target": {"relative_path": "../etc/passwd", "base_hash": "12345678"},
                                    "ops": [{"op": "append_section", "heading": "Bad", "level": 2, "blocks": []}],
                                },
                            },
                        },
                    },
                )
                assert bad_plan is not None
                self.assertTrue(bad_plan["result"]["isError"])

                # 7. Stage edit requesting l3_autonomous_file_ops CANNOT raise workspace l1_propose!
                staged = self._send(
                    proc,
                    {
                        "jsonrpc": "2.0",
                        "id": 10,
                        "method": "tools/call",
                        "params": {
                            "name": "uda_stage_edit",
                            "arguments": {
                                "instruction": "Add an Implementation Risks section after Findings",
                                "target_relative_path": "report.docx",
                                "autonomy_level": "l3_autonomous_file_ops",
                                "verify_render": bool(shutil.which("soffice")),
                            },
                        },
                    },
                )
                assert staged is not None
                self.assertFalse(staged["result"]["isError"])
                task_data = staged["result"]["structuredContent"]
                self.assertEqual(task_data["status"], "awaiting_approval")
                self.assertEqual(task_data["autonomy_level"], "l1_propose")
                self.assertEqual(doc_path.read_bytes(), orig_bytes)

                # 8. Approve via separate MCP call -> Rust broker commits & creates snapshot
                approved = self._send(
                    proc,
                    {
                        "jsonrpc": "2.0",
                        "id": 11,
                        "method": "tools/call",
                        "params": {"name": "uda_approve_task", "arguments": {"task_id": task_data["task_id"]}},
                    },
                )
                assert approved is not None
                self.assertFalse(approved["result"]["isError"])
                committed = approved["result"]["structuredContent"]
                self.assertEqual(committed["status"], "committed")
                snap_id = committed["snapshot_id"]
                self.assertIn("Implementation Risks", [p.text for p in inspect_docx(doc_path).paragraphs])

                # 9. List snapshots, rollback byte-exact, check audit log
                snaps = self._send(
                    proc,
                    {"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": {"name": "uda_list_snapshots", "arguments": {}}},
                )
                assert snaps is not None
                self.assertGreaterEqual(len(snaps["result"]["structuredContent"]["snapshots"]), 1)

                rb = self._send(
                    proc,
                    {
                        "jsonrpc": "2.0",
                        "id": 13,
                        "method": "tools/call",
                        "params": {"name": "uda_rollback_snapshot", "arguments": {"snapshot_id": snap_id}},
                    },
                )
                assert rb is not None
                self.assertFalse(rb["result"]["isError"])
                self.assertEqual(doc_path.read_bytes(), orig_bytes)

                audit = self._send(
                    proc,
                    {"jsonrpc": "2.0", "id": 14, "method": "tools/call", "params": {"name": "uda_get_audit_log", "arguments": {"limit": 10}}},
                )
                assert audit is not None
                self.assertGreaterEqual(len(audit["result"]["structuredContent"]["audit_logs"]), 1)
            finally:
                if proc.stdin:
                    proc.stdin.close()
                proc.terminate()
                try:
                    proc.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                ext_srv.shutdown()
                ext_srv.server_close()


if __name__ == "__main__":
    unittest.main()
