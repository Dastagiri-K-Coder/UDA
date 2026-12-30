import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.server import create_server
from app.config.settings import AutonomyLevel, Settings
from app.core.rust_broker import RustBrokerClient
from app.documents.docx_ooxml import create_minimal_docx, file_sha256, inspect_docx
from app.orchestration.task_orchestrator import effective_autonomy


def _http_json(
    url: str,
    *,
    method: str = "GET",
    token: str | None = None,
    body: dict | None = None,
    extra_headers: dict[str, str] | None = None,
) -> tuple[int, dict]:
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["X-UDA-Token"] = token
    if extra_headers:
        headers.update(extra_headers)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=5.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


class ApiAndFaultInjectionTests(unittest.TestCase):
    def test_autonomy_override_cannot_raise_level(self) -> None:
        self.assertEqual(
            effective_autonomy(AutonomyLevel.L1_PROPOSE, AutonomyLevel.L3_AUTONOMOUS_FILE_OPS),
            AutonomyLevel.L1_PROPOSE,
        )
        self.assertEqual(
            effective_autonomy(AutonomyLevel.L2_AUTONOMOUS_EDIT, AutonomyLevel.L0_READ_ONLY),
            AutonomyLevel.L0_READ_ONLY,
        )

    def test_authenticated_api_l1_approval_rollback_and_concurrency_conflict(self) -> None:
        broker = RustBrokerClient()
        if not broker.broker_bin.is_file():
            self.skipTest("uda-broker binary not built")

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            doc_path = ws / "report.docx"
            create_minimal_docx(
                doc_path,
                "Report",
                [("1. Intro", ["Initial paragraph."])],
            )
            orig_bytes = doc_path.read_bytes()
            orig_hash = file_sha256(doc_path)

            settings = Settings(workspace_root=ws, autonomy_level=AutonomyLevel.L1_PROPOSE)
            httpd, ctx = create_server(settings, session_token="secret_tok_123")
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()

            try:
                base = f"http://127.0.0.1:{port}"

                # 1. Auth & DNS-rebinding/Origin guards (S-07)
                st, _ = _http_json(f"{base}/health", token=None)
                self.assertEqual(st, 401)
                st, _ = _http_json(f"{base}/health", token="wrong")
                self.assertEqual(st, 401)
                st, _ = _http_json(
                    f"{base}/health",
                    token="secret_tok_123",
                    extra_headers={"Origin": "https://evil.example.com"},
                )
                self.assertEqual(st, 403)

                st, health = _http_json(f"{base}/health", token="secret_tok_123")
                self.assertEqual(st, 200)
                self.assertEqual(health["status"], "ok")

                # 2. Index & search over HTTP
                st, idx_res = _http_json(
                    f"{base}/api/v1/documents/index", method="POST", token="secret_tok_123", body={}
                )
                self.assertEqual(st, 200)
                self.assertEqual(idx_res["indexed_files"], 1)

                st, search_res = _http_json(
                    f"{base}/api/v1/documents/search",
                    method="POST",
                    token="secret_tok_123",
                    body={"query": "Initial paragraph"},
                )
                self.assertEqual(st, 200)
                self.assertEqual(len(search_res["hits"]), 1)

                # 3. Submit L1 task -> pauses in awaiting_approval with diff_preview (original untouched!)
                st, task = _http_json(
                    f"{base}/api/v1/tasks",
                    method="POST",
                    token="secret_tok_123",
                    body={
                        "instruction": "Add risks section",
                        "target_relative_path": "report.docx",
                        "plan": {
                            "task_id": "t_ui_1",
                            "target": {"relative_path": "report.docx", "base_hash": orig_hash},
                            "ops": [
                                {
                                    "op": "append_section",
                                    "heading": "2. Risks",
                                    "level": 2,
                                    "blocks": [{"type": "paragraph", "text": "No hidden writes."}],
                                }
                            ],
                        },
                    },
                )
                self.assertEqual(st, 200)
                self.assertEqual(task["status"], "awaiting_approval")
                self.assertTrue(any("+2. Risks" in line for line in task["diff_preview"]))
                self.assertEqual(doc_path.read_bytes(), orig_bytes)

                # 4. Approve -> commits via Rust broker & records snapshot
                st, approved = _http_json(
                    f"{base}/api/v1/tasks/{task['task_id']}/approve",
                    method="POST",
                    token="secret_tok_123",
                    body={},
                )
                self.assertEqual(st, 200)
                self.assertEqual(approved["status"], "committed")
                self.assertIsNotNone(approved["snapshot_id"])
                self.assertIn("2. Risks", [p.text for p in inspect_docx(doc_path).paragraphs])

                # 5. Concurrency conflict drill (S-15): modify file externally before approving second task
                hash_v2 = file_sha256(doc_path)
                st, task2 = _http_json(
                    f"{base}/api/v1/tasks",
                    method="POST",
                    token="secret_tok_123",
                    body={
                        "instruction": "Add budget section",
                        "target_relative_path": "report.docx",
                        "plan": {
                            "task_id": "t_ui_2",
                            "target": {"relative_path": "report.docx", "base_hash": hash_v2},
                            "ops": [
                                {
                                    "op": "append_section",
                                    "heading": "3. Budget",
                                    "level": 2,
                                    "blocks": [{"type": "paragraph", "text": "Under 16 GB."}],
                                }
                            ],
                        },
                    },
                )
                self.assertEqual(task2["status"], "awaiting_approval")

                # Simulate user editing the document in LibreOffice in the meantime
                create_minimal_docx(doc_path, "User Modified Title", [("1. Intro", ["User edit"])])
                user_modified_bytes = doc_path.read_bytes()

                st, conflict_res = _http_json(
                    f"{base}/api/v1/tasks/{task2['task_id']}/approve",
                    method="POST",
                    token="secret_tok_123",
                    body={},
                )
                self.assertEqual(st, 200)
                self.assertEqual(conflict_res["status"], "conflict_saved")
                self.assertIsNotNone(conflict_res["conflict_relative_path"])
                # User's modified original was NEVER overwritten!
                self.assertEqual(doc_path.read_bytes(), user_modified_bytes)
                self.assertTrue((ws / conflict_res["conflict_relative_path"]).is_file())

                # 6. Rollback first snapshot restores byte-exact v1 original
                st, rb = _http_json(
                    f"{base}/api/v1/snapshots/rollback",
                    method="POST",
                    token="secret_tok_123",
                    body={"snapshot_id": approved["snapshot_id"]},
                )
                self.assertEqual(st, 200)
                self.assertEqual(doc_path.read_bytes(), orig_bytes)

                # 7. L0 Read-Only denies writes
                _http_json(
                    f"{base}/api/v1/workspaces/settings",
                    method="POST",
                    token="secret_tok_123",
                    body={"autonomy_level": "l0_read_only"},
                )
                st, denied = _http_json(
                    f"{base}/api/v1/tasks",
                    method="POST",
                    token="secret_tok_123",
                    body={"instruction": "Edit", "target_relative_path": "report.docx"},
                )
                self.assertEqual(st, 403)
            finally:
                httpd.shutdown()
                httpd.server_close()
                ctx.close()


if __name__ == "__main__":
    unittest.main()
