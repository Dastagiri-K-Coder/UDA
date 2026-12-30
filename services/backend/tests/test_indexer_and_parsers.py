from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cli import main as cli_main
from app.database.sqlite_store import SQLiteStore
from app.documents.indexer import index_workspace

REPO_ROOT = Path(__file__).resolve().parents[3]


class IndexerAndParsersTests(unittest.TestCase):
    def test_indexes_golden_corpus_safely_and_searches_pdf_docx_xlsx_pptx(self) -> None:
        corpus_dir = REPO_ROOT / "tests" / "corpus" / "generated"
        if not corpus_dir.is_dir():
            self.skipTest("golden corpus not generated")

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            for item in corpus_dir.iterdir():
                if item.is_file() and item.name != "manifest.json":
                    shutil.copy2(item, ws / item.name)

            store = SQLiteStore(ws / ".uda" / "uda.db")
            try:
                store.apply_migrations()
                store.upsert_workspace("ws_corpus", "corpus", str(ws))
                summary = index_workspace(ws, "ws_corpus", store)

                # Corrupted & encrypted stubs fail gracefully without crashing indexer
                self.assertEqual(len(summary.errors), 2)
                self.assertGreaterEqual(summary.indexed_files, 14)

                # Second run skips unchanged files via SHA-256 cache
                second = index_workspace(ws, "ws_corpus", store)
                self.assertEqual(second.indexed_files, 0)
                self.assertEqual(second.skipped_unchanged, summary.indexed_files)

                # Search PDF with page location
                pdf_hits = store.search_fts("SQLite FTS5")
                self.assertTrue(any(h.relative_path == "10_architecture_brief.pdf" and h.page_number == 2 for h in pdf_hits))

                # Search DOCX with para_id + section
                docx_hits = store.search_fts("formatting loss")
                self.assertTrue(any(h.relative_path == "01_project_report.docx" and h.para_id is not None for h in docx_hits))

                # Search XLSX & PPTX
                xlsx_hits = store.search_fts("MaxMB")
                self.assertTrue(any(h.relative_path == "15_budget.xlsx" for h in xlsx_hits))
                pptx_hits = store.search_fts("Safe Edit Core")
                self.assertTrue(any(h.relative_path == "16_roadmap.pptx" and h.page_number == 2 for h in pptx_hits))
            finally:
                store.close()

            self.assertEqual(cli_main(["search", "--workspace", str(ws), "Rust Commit Broker"]), 0)


if __name__ == "__main__":
    unittest.main()
