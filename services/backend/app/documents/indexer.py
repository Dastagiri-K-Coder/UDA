from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import uuid

from app.core.workspace_guard import WorkspaceBoundaryError, resolve_safe_path
from app.database.sqlite_store import SQLiteStore
from app.documents.docx_ooxml import file_sha256
from app.documents.parsers import SUPPORTED_READ_EXTENSIONS, parse_document


@dataclass
class IndexSummary:
    indexed_files: int = 0
    skipped_unchanged: int = 0
    skipped_unsupported: int = 0
    errors: list[dict[str, str]] = field(default_factory=list)


def _iter_safe_workspace_files(workspace_root: Path) -> list[Path]:
    canon_root = workspace_root.resolve(strict=True)
    discovered: list[Path] = []
    for root, dirs, files in os.walk(canon_root, followlinks=False):
        dirs[:] = [d for d in sorted(dirs) if d != ".uda" and not (Path(root) / d).is_symlink()]
        for fname in sorted(files):
            if fname.startswith(".~lock.") or fname.startswith("~$"):
                continue
            full = Path(root) / fname
            try:
                resolved = resolve_safe_path(canon_root, full)
            except WorkspaceBoundaryError:
                continue
            if resolved.is_file():
                discovered.append(resolved)
    return discovered


def index_workspace(workspace_root: Path, workspace_id: str, store: SQLiteStore) -> IndexSummary:
    canon_root = workspace_root.resolve(strict=True)
    summary = IndexSummary()
    existing_hashes = {
        row["relative_path"]: (row["id"], row["sha256"], row["parser_version"])
        for row in store._conn.execute(
            "SELECT id, relative_path, sha256, parser_version FROM documents WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchall()
    }

    for fpath in _iter_safe_workspace_files(canon_root):
        rel = fpath.relative_to(canon_root).as_posix()
        ext = fpath.suffix.lower()
        if ext not in SUPPORTED_READ_EXTENSIONS:
            summary.skipped_unsupported += 1
            continue

        sha = file_sha256(fpath)
        prev = existing_hashes.get(rel)
        if prev and prev[1] == sha and prev[2] == "0.1.0":
            summary.skipped_unchanged += 1
            continue

        try:
            doc = parse_document(fpath, relative_path=rel)
        except Exception as exc:
            summary.errors.append({"relative_path": rel, "error": str(exc)})
            store.record_audit_log(
                action="index_document",
                status="error",
                workspace_id=workspace_id,
                target_path=rel,
                details_json=json.dumps({"error": str(exc)}),
            )
            continue

        doc_id = prev[0] if prev else f"doc_{uuid.uuid4().hex[:12]}"
        stat = fpath.stat()
        store.index_document_chunks(
            document_id=doc_id,
            workspace_id=workspace_id,
            relative_path=rel,
            file_name=fpath.name,
            extension=ext,
            sha256=doc.sha256,
            size_bytes=stat.st_size,
            modified_at_ms=int(stat.st_mtime * 1000),
            parser_name=doc.parser_name,
            parser_version=doc.parser_version,
            chunks=[c.to_dict() for c in doc.chunks],
        )
        summary.indexed_files += 1

    return summary
