import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.workspace_guard import WorkspaceBoundaryError, resolve_safe_path


class WorkspaceGuardTests(unittest.TestCase):
    def test_shared_vectors(self) -> None:
        vectors_path = (
            Path(__file__).resolve().parents[3]
            / "packages"
            / "contracts"
            / "schemas"
            / "workspace-guard-vectors.json"
        )
        cases = json.loads(vectors_path.read_text(encoding="utf-8"))["cases"]

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / ".uda").mkdir()
            (ws / "notes").mkdir()

            for case in cases:
                if case["expected"] == "allow":
                    resolved = resolve_safe_path(ws, case["path"])
                    self.assertTrue(str(resolved).startswith(str(ws.resolve())), case["name"])
                else:
                    with self.assertRaises(WorkspaceBoundaryError, msg=case["name"]):
                        resolve_safe_path(ws, case["path"])

    def test_symlink_escapes_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as ws_td, tempfile.TemporaryDirectory() as out_td:
            ws = Path(ws_td)
            outside = Path(out_td)
            secret = outside / "secret.txt"
            secret.write_text("secret", encoding="utf-8")

            os.symlink(secret, ws / "escape.txt")
            with self.assertRaises(WorkspaceBoundaryError):
                resolve_safe_path(ws, "escape.txt")

            os.symlink(outside, ws / "escape_dir")
            with self.assertRaises(WorkspaceBoundaryError):
                resolve_safe_path(ws, "escape_dir/new.docx")

            os.symlink(outside / "missing.txt", ws / "dangling.txt")
            with self.assertRaises(WorkspaceBoundaryError):
                resolve_safe_path(ws, "dangling.txt")


if __name__ == "__main__":
    unittest.main()
