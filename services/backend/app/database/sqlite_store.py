from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import sqlite3
import time
from typing import Iterator
import uuid


MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def _now_ms() -> int:
    return int(time.time() * 1000)


@dataclass(frozen=True)
class SearchHit:
    document_id: str
    chunk_id: str
    relative_path: str
    section: str | None
    page_number: int | None
    para_id: str | None
    snippet: str
    rank: float


class SQLiteStore:
    """SQLite + FTS5 local persistence store with versioned migrations."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._conn.execute("PRAGMA journal_mode = WAL;")

    def close(self) -> None:
        self._conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        try:
            self._conn.execute("BEGIN")
            yield self._conn
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    def apply_migrations(self, migrations_dir: Path | None = None) -> list[str]:
        m_dir = migrations_dir or MIGRATIONS_DIR
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at_ms INTEGER NOT NULL
            )
            """
        )
        self._conn.commit()

        applied = {
            row["version"]
            for row in self._conn.execute("SELECT version FROM schema_migrations").fetchall()
        }
        newly_applied: list[str] = []

        for sql_file in sorted(m_dir.glob("*.sql")):
            version = sql_file.stem
            if version in applied:
                continue
            sql = sql_file.read_text(encoding="utf-8")
            # executescript commits implicitly first, so we run statements via a transaction
            # or split safely after validating.
            with self.transaction() as conn:
                for stmt in _split_sql_statements(sql):
                    conn.execute(stmt)
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at_ms) VALUES (?, ?)",
                    (version, _now_ms()),
                )
            newly_applied.append(version)

        return newly_applied

    def upsert_workspace(
        self,
        workspace_id: str,
        name: str,
        root_path: str,
        autonomy_level: str = "l1_propose",
        privacy_mode: str = "local_first",
    ) -> None:
        now = _now_ms()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO workspaces (id, name, root_path, autonomy_level, privacy_mode, created_at_ms, updated_at_ms)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(root_path) DO UPDATE SET
                    name = excluded.name,
                    autonomy_level = excluded.autonomy_level,
                    privacy_mode = excluded.privacy_mode,
                    updated_at_ms = excluded.updated_at_ms
                """,
                (workspace_id, name, root_path, autonomy_level, privacy_mode, now, now),
            )

    def index_document_chunks(
        self,
        *,
        document_id: str,
        workspace_id: str,
        relative_path: str,
        file_name: str,
        extension: str,
        sha256: str,
        size_bytes: int,
        modified_at_ms: int,
        parser_name: str,
        parser_version: str,
        chunks: list[dict],
    ) -> None:
        now = _now_ms()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    id, workspace_id, relative_path, file_name, extension,
                    sha256, size_bytes, modified_at_ms, parser_name, parser_version, indexed_at_ms
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id, relative_path) DO UPDATE SET
                    sha256 = excluded.sha256,
                    size_bytes = excluded.size_bytes,
                    modified_at_ms = excluded.modified_at_ms,
                    parser_name = excluded.parser_name,
                    parser_version = excluded.parser_version,
                    indexed_at_ms = excluded.indexed_at_ms
                """,
                (
                    document_id,
                    workspace_id,
                    relative_path,
                    file_name,
                    extension,
                    sha256,
                    size_bytes,
                    modified_at_ms,
                    parser_name,
                    parser_version,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT id FROM documents WHERE workspace_id = ? AND relative_path = ?",
                (workspace_id, relative_path),
            ).fetchone()
            actual_doc_id = row["id"]

            conn.execute("DELETE FROM documents_fts WHERE document_id = ?", (actual_doc_id,))
            conn.execute("DELETE FROM document_chunks WHERE document_id = ?", (actual_doc_id,))

            for idx, chunk in enumerate(chunks):
                chunk_id = chunk.get("id") or f"chk_{uuid.uuid4().hex[:12]}"
                section = chunk.get("section")
                page_number = chunk.get("page_number")
                para_id = chunk.get("para_id")
                text_hash = chunk["text_hash"]
                content = chunk["content"]
                method = chunk.get("extraction_method", parser_name)
                confidence = chunk.get("confidence", 1.0)

                conn.execute(
                    """
                    INSERT INTO document_chunks (
                        id, document_id, chunk_index, section, page_number, para_id,
                        text_hash, content, extraction_method, confidence
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        chunk_id,
                        actual_doc_id,
                        idx,
                        section,
                        page_number,
                        para_id,
                        text_hash,
                        content,
                        method,
                        confidence,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO documents_fts (document_id, chunk_id, relative_path, section, content)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (actual_doc_id, chunk_id, relative_path, section or "", content),
                )

    def search_fts(self, query: str, limit: int = 20) -> list[SearchHit]:
        rows = self._conn.execute(
            """
            SELECT
                f.document_id,
                f.chunk_id,
                f.relative_path,
                c.section,
                c.page_number,
                c.para_id,
                snippet(documents_fts, 4, '[', ']', '...', 16) AS snippet,
                bm25(documents_fts) AS rank
            FROM documents_fts f
            JOIN document_chunks c ON c.id = f.chunk_id
            WHERE documents_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            """,
            (query, limit),
        ).fetchall()

        return [
            SearchHit(
                document_id=r["document_id"],
                chunk_id=r["chunk_id"],
                relative_path=r["relative_path"],
                section=r["section"],
                page_number=r["page_number"],
                para_id=r["para_id"],
                snippet=r["snippet"],
                rank=float(r["rank"]),
            )
            for r in rows
        ]

    def record_audit_log(
        self,
        *,
        action: str,
        status: str,
        workspace_id: str | None = None,
        task_id: str | None = None,
        target_path: str | None = None,
        details_json: str | None = None,
    ) -> str:
        audit_id = f"aud_{uuid.uuid4().hex[:16]}"
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (
                    id, workspace_id, task_id, action, target_path, status, details_json, created_at_ms
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (audit_id, workspace_id, task_id, action, target_path, status, details_json, _now_ms()),
            )
        return audit_id


def _split_sql_statements(sql: str) -> list[str]:
    statements: list[str] = []
    buf: list[str] = []
    for line in sql.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        buf.append(line)
        if stripped.endswith(";"):
            statements.append("\n".join(buf))
            buf.clear()
    if buf:
        statements.append("\n".join(buf))
    return statements
