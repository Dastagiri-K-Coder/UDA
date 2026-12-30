from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import os
from pathlib import Path


class PrivacyMode(str, Enum):
    LOCAL_FIRST = "local_first"
    HYBRID = "hybrid"
    OFFLINE_ONLY = "offline_only"


class AutonomyLevel(str, Enum):
    L0_READ_ONLY = "l0_read_only"
    L1_PROPOSE = "l1_propose"
    L2_AUTONOMOUS_EDIT = "l2_autonomous_edit"
    L3_AUTONOMOUS_FILE_OPS = "l3_autonomous_file_ops"


@dataclass(frozen=True)
class ChangeBudget:
    max_files_touched: int = 1
    max_blocks_modified_ratio: float = 0.20
    max_blocks_deleted: int = 0
    max_retries: int = 2


@dataclass(frozen=True)
class Settings:
    workspace_root: Path
    ollama_url: str = "http://127.0.0.1:11434"
    default_local_model: str = "qwen2.5:7b"
    privacy_mode: PrivacyMode = PrivacyMode.LOCAL_FIRST
    autonomy_level: AutonomyLevel = AutonomyLevel.L1_PROPOSE
    allow_cloud_upload: bool = False
    libreoffice_bin: str = "soffice"
    libreoffice_timeout_sec: int = 45
    change_budget: ChangeBudget = field(default_factory=ChangeBudget)

    @property
    def uda_dir(self) -> Path:
        return self.workspace_root / ".uda"

    @property
    def db_path(self) -> Path:
        return self.uda_dir / "uda.db"

    @property
    def staging_dir(self) -> Path:
        return self.uda_dir / "staging"

    @property
    def snapshots_dir(self) -> Path:
        return self.uda_dir / "snapshots"

    @classmethod
    def from_env(cls, workspace_root: Path | None = None) -> Settings:
        root = workspace_root or Path(os.environ.get("UDA_WORKSPACE_ROOT", ".")).resolve()
        return cls(
            workspace_root=root,
            ollama_url=os.environ.get("UDA_OLLAMA_URL", "http://127.0.0.1:11434"),
            default_local_model=os.environ.get("UDA_LOCAL_MODEL", "qwen2.5:7b"),
            privacy_mode=PrivacyMode(os.environ.get("UDA_PRIVACY_MODE", "local_first")),
            autonomy_level=AutonomyLevel(os.environ.get("UDA_AUTONOMY_LEVEL", "l1_propose")),
            allow_cloud_upload=os.environ.get("UDA_ALLOW_CLOUD_UPLOAD", "false").lower() == "true",
        )
