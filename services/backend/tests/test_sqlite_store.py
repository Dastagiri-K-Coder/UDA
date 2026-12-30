from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.sqlite_store import SQLiteStore


class SQLiteStoreTests(unittest.TestCase):
    def test_migrations_fts5_search_and_transaction_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / ".uda" / "uda.db"
            store = SQLiteStore(db_path)
            try:
                applied = store.apply_migrations()
                self.assertEqual(applied, ["0001_initial"])
                # Idempotent second run
                self.assertEqual(store.apply_migrations(), [])

                store.upsert_workspace("ws_1", "sample", td)
                store.index_document_chunks(
                    document_id="doc_01",
                    workspace_id="ws_1",
                    relative_path="project_report.docx",
                    file_name="project_report.docx",
                    extension=".docx",
                    sha256="a" * 64,
                    size_bytes=1234,
                    modified_at_ms=1000,
                    parser_name="docx_ooxml",
                    parser_version="0.1.0",
                    chunks=[
                        {
                            "id": "chk_1",
                            "section": "3. Findings",
                            "page_number": 2,
                            "para_id": "p_0004",
                            "text_hash": "abc123",
                            "content": "Deterministic verification prevents silent document corruption.",
                        }
                    ],
                )

                hits = store.search_fts("silent corruption")
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0].relative_path, "project_report.docx")
                self.assertEqual(hits[0].section, "3. Findings")
                self.assertEqual(hits[0].para_id, "p_0004")

                # Transaction rollback test
                with self.assertRaises(RuntimeError):
                    with store.transaction() as conn:
                        conn.execute(
                            "INSERT INTO projects (id, workspace_id, name, created_at_ms) VALUES (?, ?, ?, ?)",
                            ("proj_fail", "ws_1", "Should Rollback", 1000),
                        )
                        raise RuntimeError("simulated crash")

                row = store._conn.execute(
                    "SELECT COUNT(*) AS cnt FROM projects WHERE id = 'proj_fail'"
                ).fetchone()
                self.assertEqual(row["cnt"], 0)
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
