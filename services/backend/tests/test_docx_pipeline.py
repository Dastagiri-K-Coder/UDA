import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cli import main as cli_main
from app.config.settings import ChangeBudget
from app.core.rust_broker import RustBrokerClient
from app.documents.docx_ooxml import (
    AnchorMismatchError,
    apply_ops_to_staging,
    check_noop_roundtrip_fidelity,
    create_minimal_docx,
    file_sha256,
    inspect_docx,
)
from app.documents.verifier import verify_staged_docx
from app.schemas.edit_ops import EditPlan, EditSchemaError


class DocxPipelineTests(unittest.TestCase):
    def test_noop_fidelity_preserves_extra_parts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "with_comments.docx"
            create_minimal_docx(src, "Report", [("1. Intro", ["Hello world."])])
            # Inject an extra OOXML part (comments.xml) to verify non-destructive preservation
            with zipfile.ZipFile(src, "a") as zf:
                zf.writestr("word/comments.xml", b"<w:comments/>")

            tmp = Path(td) / "roundtrip.docx"
            check_noop_roundtrip_fidelity(src, tmp)

            inspected = inspect_docx(tmp)
            self.assertTrue(inspected.has_comments)

    def test_schema_rejects_unknown_ops_and_anchor_mismatch(self) -> None:
        with self.assertRaises(EditSchemaError):
            EditPlan.from_dict(
                {
                    "task_id": "t_bad",
                    "target": {"relative_path": "report.docx", "base_hash": "12345678"},
                    "ops": [{"op": "run_shell", "cmd": "rm -rf /"}],
                }
            )

        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "report.docx"
            create_minimal_docx(src, "Report", [("1. Intro", ["Original paragraph."])])
            staging = Path(td) / "staging.docx"
            with self.assertRaises(AnchorMismatchError):
                apply_ops_to_staging(
                    src,
                    staging,
                    [
                        {
                            "op": "replace_text",
                            "anchor": {"para_id": "p_0003", "text_hash": "wronghash"},
                            "find": "Original",
                            "replace": "Updated",
                        }
                    ],
                )

    def test_change_budget_blocks_excessive_deletion_or_modification(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "report.docx"
            create_minimal_docx(src, "Report", [("1. Intro", ["Line A", "Line B"])])
            doc = inspect_docx(src)
            p_target = doc.paragraphs[2]  # Line A

            staging = Path(td) / "staging.docx"
            ops = [
                {
                    "op": "delete_block",
                    "anchor": {"para_id": p_target.para_id, "text_hash": p_target.text_hash},
                }
            ]
            stats = apply_ops_to_staging(src, staging, ops)
            report = verify_staged_docx(
                original_doc=doc,
                staged_docx=staging,
                ops=ops,
                apply_stats=stats,
                budget=ChangeBudget(max_blocks_deleted=0),
            )
            self.assertFalse(report.passed)
            self.assertTrue(any("change_budget_deleted" in f for f in report.failures))

    def test_end_to_end_edit_libreoffice_verify_commit_and_rollback(self) -> None:
        broker = RustBrokerClient()
        if not broker.broker_bin.is_file():
            self.skipTest("uda-broker binary not built")

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            broker.init_workspace(ws, "e2e")
            doc_path = ws / "project_report.docx"
            create_minimal_docx(
                doc_path,
                "Q4 Project Report",
                [
                    ("1. Summary", ["The project is on track for Q4 2026 delivery."]),
                    ("2. Findings", ["Core deterministic tools are passing all unit tests."]),
                ],
            )
            orig_bytes = doc_path.read_bytes()
            orig_hash = file_sha256(doc_path)
            inspected = inspect_docx(doc_path, relative_path="project_report.docx")
            summary_p = inspected.paragraphs[2]

            ops_file = ws / "plan.json"
            ops_file.write_text(
                json.dumps(
                    {
                        "task_id": "t_e2e_01",
                        "target": {
                            "relative_path": "project_report.docx",
                            "base_hash": orig_hash,
                        },
                        "ops": [
                            {
                                "op": "insert_section_after",
                                "anchor": {"heading": "2. Findings", "occurrence": 1},
                                "heading": "3. Implementation Risks",
                                "level": 2,
                                "blocks": [
                                    {
                                        "type": "paragraph",
                                        "text": "Local 7B models require constrained JSON decoding.",
                                    },
                                    {
                                        "type": "bullets",
                                        "items": [
                                            "Mitigate with S-10 schema validation.",
                                            "Mitigate with Rust atomic commit broker.",
                                        ],
                                    },
                                ],
                            },
                            {
                                "op": "replace_text",
                                "anchor": {
                                    "para_id": summary_p.para_id,
                                    "text_hash": summary_p.text_hash,
                                },
                                "find": "on track",
                                "replace": "verified on track",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            render_flag = ["--render-pdf"] if shutil.which("soffice") else []
            rc = cli_main(["apply", "--workspace", str(ws), "--ops-file", str(ops_file), *render_flag])
            self.assertEqual(rc, 0)

            updated = inspect_docx(doc_path)
            texts = [p.text for p in updated.paragraphs]
            self.assertIn("3. Implementation Risks", texts)
            self.assertIn("The project is verified on track for Q4 2026 delivery.", texts)
            self.assertIn("Core deterministic tools are passing all unit tests.", texts)

            # Roll back via snapshot from audit log and confirm byte-for-byte restoration
            audit_lines = (ws / ".uda" / "logs" / "audit.jsonl").read_text(encoding="utf-8").splitlines()
            snap_id = json.loads(audit_lines[-1])["snapshot_id"]
            broker.restore_snapshot(ws, snap_id)
            self.assertEqual(doc_path.read_bytes(), orig_bytes)


if __name__ == "__main__":
    unittest.main()
