from __future__ import annotations

from dataclasses import dataclass, field
import difflib
import json
from pathlib import Path
import threading
import time
import uuid

from app.config.settings import AutonomyLevel, ChangeBudget, Settings
from app.core.rust_broker import RustBrokerClient, RustBrokerError
from app.core.workspace_guard import resolve_safe_path
from app.database.sqlite_store import SQLiteStore
from app.documents.docx_ooxml import apply_ops_to_staging, inspect_docx
from app.documents.verifier import VerificationReport, verify_staged_docx
from app.intelligence.planner import Planner
from app.schemas.edit_ops import EditPlan


class AutonomyDeniedError(PermissionError):
    """Raised when an operation exceeds the workspace's effective autonomy level."""


_AUTONOMY_RANK = {
    AutonomyLevel.L0_READ_ONLY: 0,
    AutonomyLevel.L1_PROPOSE: 1,
    AutonomyLevel.L2_AUTONOMOUS_EDIT: 2,
    AutonomyLevel.L3_AUTONOMOUS_FILE_OPS: 3,
}


def effective_autonomy(
    workspace_level: AutonomyLevel, requested_override: AutonomyLevel | None
) -> AutonomyLevel:
    """Task overrides may only lower autonomy, never raise it (S-08)."""
    if requested_override is None:
        return workspace_level
    if _AUTONOMY_RANK[requested_override] < _AUTONOMY_RANK[workspace_level]:
        return requested_override
    return workspace_level


@dataclass
class TaskState:
    task_id: str
    workspace_id: str
    instruction: str
    target_relative_path: str
    autonomy_level: AutonomyLevel
    status: str  # queued | planning | staged | verifying | awaiting_approval | committed | conflict_saved | cancelled | failed
    plan: EditPlan | None = None
    staging_relative_path: str | None = None
    diff_preview: list[str] = field(default_factory=list)
    verification: VerificationReport | None = None
    snapshot_id: str | None = None
    audit_id: str | None = None
    conflict_relative_path: str | None = None
    error: str | None = None
    cancelled: bool = False


class TaskOrchestrator:
    """Plain Python state-machine orchestrator with LangGraph-shaped node boundaries (S-03, S-08, S-15)."""

    def __init__(
        self,
        *,
        settings: Settings,
        store: SQLiteStore,
        planner: Planner | None = None,
        broker: RustBrokerClient | None = None,
        verify_libreoffice_render: bool = False,
    ) -> None:
        self.settings = settings
        self.store = store
        self.planner = planner
        self.broker = broker or RustBrokerClient()
        self.verify_libreoffice_render = verify_libreoffice_render
        self._tasks: dict[str, TaskState] = {}
        self._lock = threading.Lock()

    def get_task(self, task_id: str) -> TaskState | None:
        with self._lock:
            return self._tasks.get(task_id)

    def list_tasks(self) -> list[TaskState]:
        with self._lock:
            return list(self._tasks.values())

    def cancel_task(self, task_id: str) -> TaskState:
        with self._lock:
            state = self._tasks.get(task_id)
            if state is None:
                raise KeyError(f"Task not found: {task_id}")
            state.cancelled = True
            if state.status not in ("committed", "conflict_saved", "failed"):
                state.status = "cancelled"
        self._persist_task(state)
        return state

    def run_edit_task(
        self,
        *,
        workspace_id: str,
        instruction: str,
        target_relative_path: str,
        requested_autonomy: AutonomyLevel | None = None,
        explicit_plan: EditPlan | None = None,
        verify_render: bool | None = None,
    ) -> TaskState:
        eff_level = effective_autonomy(self.settings.autonomy_level, requested_autonomy)
        task_id = f"t_{uuid.uuid4().hex[:10]}"

        if eff_level == AutonomyLevel.L0_READ_ONLY:
            raise AutonomyDeniedError("Workspace is in L0 read-only mode; edits are blocked")

        state = TaskState(
            task_id=task_id,
            workspace_id=workspace_id,
            instruction=instruction,
            target_relative_path=target_relative_path,
            autonomy_level=eff_level,
            status="planning",
        )
        with self._lock:
            self._tasks[task_id] = state
        self._persist_task(state)

        try:
            target_abs = resolve_safe_path(self.settings.workspace_root, target_relative_path)
            original_doc = inspect_docx(target_abs, relative_path=target_relative_path)

            if state.cancelled:
                state.status = "cancelled"
                self._persist_task(state)
                return state

            if explicit_plan is not None:
                plan = explicit_plan
            elif self.planner is not None:
                plan_res = self.planner.plan_edit(
                    task_id=task_id,
                    instruction=instruction,
                    document=original_doc,
                )
                plan = plan_res.plan
            else:
                raise RuntimeError("No Planner or explicit_plan supplied")

            state.plan = plan
            if state.cancelled:
                state.status = "cancelled"
                self._persist_task(state)
                return state

            # Node: Executor (staging only)
            state.status = "staged"
            staging_rel = "output.docx"
            staging_abs = self.settings.staging_dir / task_id / staging_rel
            stats = apply_ops_to_staging(target_abs, staging_abs, plan.ops)
            state.staging_relative_path = staging_rel

            # Node: Deterministic Verifier
            state.status = "verifying"
            should_render = (
                self.verify_libreoffice_render if verify_render is None else verify_render
            )
            report = verify_staged_docx(
                original_doc=original_doc,
                staged_docx=staging_abs,
                ops=plan.ops,
                apply_stats=stats,
                budget=self.settings.change_budget,
                verify_libreoffice_render=should_render,
                libreoffice_bin=self.settings.libreoffice_bin,
                libreoffice_timeout_sec=self.settings.libreoffice_timeout_sec,
            )
            state.verification = report
            if not report.passed:
                state.status = "failed"
                state.error = "; ".join(report.failures)
                self._persist_task(state)
                return state

            staged_doc = inspect_docx(staging_abs, relative_path=target_relative_path)
            before_lines = [p.text for p in original_doc.paragraphs]
            after_lines = [p.text for p in staged_doc.paragraphs]
            state.diff_preview = list(
                difflib.unified_diff(
                    before_lines,
                    after_lines,
                    fromfile=f"a/{target_relative_path}",
                    tofile=f"b/{target_relative_path}",
                    lineterm="",
                )
            )

            if state.cancelled:
                state.status = "cancelled"
                self._persist_task(state)
                return state

            if eff_level == AutonomyLevel.L1_PROPOSE:
                state.status = "awaiting_approval"
                self._persist_task(state)
                return state

            # L2 / L3 autonomous commit via Rust broker
            return self._commit_via_broker(state)
        except Exception as exc:
            state.status = "failed"
            state.error = str(exc)
            self._persist_task(state)
            return state

    def approve_task(self, task_id: str) -> TaskState:
        state = self.get_task(task_id)
        if state is None:
            raise KeyError(f"Task not found: {task_id}")
        if state.status != "awaiting_approval":
            raise RuntimeError(f"Task {task_id} is not awaiting approval (status={state.status})")
        if state.cancelled:
            state.status = "cancelled"
            self._persist_task(state)
            return state
        return self._commit_via_broker(state)

    def _commit_via_broker(self, state: TaskState) -> TaskState:
        assert state.plan is not None and state.staging_relative_path is not None
        try:
            res = self.broker.commit_staged_file(
                task_id=state.task_id,
                workspace_root=self.settings.workspace_root,
                target_relative_path=state.target_relative_path,
                staging_relative_path=state.staging_relative_path,
                expected_base_hash=state.plan.target.base_hash,
                allow_create=False,
            )
            state.snapshot_id = res.snapshot_id
            state.audit_id = res.audit_id
            state.status = "committed"
            if res.snapshot_id:
                self._record_snapshot(state, res.previous_hash or "")
        except RustBrokerError as exc:
            msg = str(exc)
            if "concurrency conflict" in msg or "locked" in msg:
                # S-15: Never overwrite on conflict; save staging output as sibling conflict file
                orig = Path(state.target_relative_path)
                conflict_rel = str(
                    orig.with_name(f"{orig.stem}.uda-conflict-{state.task_id}{orig.suffix}")
                )
                sib_res = self.broker.commit_staged_file(
                    task_id=state.task_id,
                    workspace_root=self.settings.workspace_root,
                    target_relative_path=conflict_rel,
                    staging_relative_path=state.staging_relative_path,
                    expected_base_hash=None,
                    allow_create=True,
                )
                state.conflict_relative_path = sib_res.target_relative_path
                state.audit_id = sib_res.audit_id
                state.status = "conflict_saved"
                state.error = msg
            else:
                state.status = "failed"
                state.error = msg
        self._persist_task(state)
        return state

    def _record_snapshot(self, state: TaskState, prev_hash: str) -> None:
        if not state.snapshot_id:
            return
        meta_file = self.settings.snapshots_dir / f"{state.snapshot_id}.json"
        if not meta_file.is_file():
            return
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        with self.store.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO snapshots (
                    id, workspace_id, target_relative_path, sha256, snapshot_file_name,
                    size_bytes, task_id, created_at_ms
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    meta["id"],
                    state.workspace_id,
                    meta["target_relative_path"],
                    meta["sha256"],
                    meta["snapshot_file_name"],
                    meta["size_bytes"],
                    state.task_id,
                    meta["created_at_ms"],
                ),
            )

    def _persist_task(self, state: TaskState) -> None:
        now = int(time.time() * 1000)
        with self.store.transaction() as conn:
            conn.execute(
                """
                INSERT INTO tasks (
                    id, workspace_id, instruction, status, autonomy_level, error_message,
                    created_at_ms, updated_at_ms
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status = excluded.status,
                    error_message = excluded.error_message,
                    updated_at_ms = excluded.updated_at_ms
                """,
                (
                    state.task_id,
                    state.workspace_id,
                    state.instruction,
                    state.status,
                    state.autonomy_level.value,
                    state.error,
                    now,
                    now,
                ),
            )
        self.store.record_audit_log(
            action=f"task:{state.status}",
            status="error" if state.status == "failed" else "ok",
            workspace_id=state.workspace_id,
            task_id=state.task_id,
            target_path=state.target_relative_path,
            details_json=json.dumps(
                {
                    "snapshot_id": state.snapshot_id,
                    "conflict_relative_path": state.conflict_relative_path,
                    "error": state.error,
                }
            ),
        )
