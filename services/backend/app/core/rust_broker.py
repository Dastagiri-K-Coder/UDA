from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
import tempfile
from typing import Any


class RustBrokerError(RuntimeError):
    """Raised when the Rust commit broker rejects or fails an operation."""


@dataclass(frozen=True)
class BrokerCommitResult:
    task_id: str
    target_relative_path: str
    previous_hash: str | None
    new_hash: str
    snapshot_id: str | None
    audit_id: str


def default_broker_binary() -> Path:
    # Default relative location in monorepo during development
    repo_root = Path(__file__).resolve().parents[4]
    candidate = repo_root / "apps" / "desktop" / "src-tauri" / "target" / "debug" / "uda-broker"
    return candidate


class RustBrokerClient:
    """Python bridge to the Rust `uda-broker` binary (ADR-001)."""

    def __init__(self, broker_bin: Path | None = None) -> None:
        self.broker_bin = broker_bin or default_broker_binary()

    def _run(self, args: list[str]) -> dict[str, Any]:
        if not self.broker_bin.is_file():
            raise RustBrokerError(f"uda-broker binary not built at {self.broker_bin}")
        proc = subprocess.run(
            [str(self.broker_bin), *args],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RustBrokerError(proc.stderr.strip() or f"uda-broker exited with {proc.returncode}")
        return json.loads(proc.stdout)

    def init_workspace(self, workspace_root: Path, name: str | None = None) -> dict[str, Any]:
        args = ["init-workspace", str(workspace_root)]
        if name:
            args.append(name)
        return self._run(args)

    def commit_staged_file(
        self,
        *,
        task_id: str,
        workspace_root: Path,
        target_relative_path: str,
        staging_relative_path: str,
        expected_base_hash: str | None,
        allow_create: bool = False,
    ) -> BrokerCommitResult:
        payload = {
            "task_id": task_id,
            "workspace_root": str(workspace_root),
            "target_relative_path": target_relative_path,
            "staging_relative_path": staging_relative_path,
            "expected_base_hash": expected_base_hash,
            "allow_create": allow_create,
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump(payload, tf)
            req_path = Path(tf.name)
        try:
            data = self._run(["commit", str(req_path)])
        finally:
            req_path.unlink(missing_ok=True)

        return BrokerCommitResult(
            task_id=data["task_id"],
            target_relative_path=data["target_relative_path"],
            previous_hash=data.get("previous_hash"),
            new_hash=data["new_hash"],
            snapshot_id=data.get("snapshot_id"),
            audit_id=data["audit_id"],
        )

    def restore_snapshot(self, workspace_root: Path, snapshot_id: str) -> dict[str, Any]:
        return self._run(["restore", str(workspace_root), snapshot_id])
