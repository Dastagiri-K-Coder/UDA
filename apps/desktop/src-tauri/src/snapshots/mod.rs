use crate::filesystem::{calculate_file_hash_raw, FsError};
use crate::security::{canonicalize_workspace_root, resolve_safe_path, WorkspaceBoundaryError};
use crate::util::{atomic_replace_from_file, next_unique_id, now_epoch_ms};
use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};
use thiserror::Error;

#[derive(Debug, Error)]
pub enum SnapshotError {
    #[error(transparent)]
    Boundary(#[from] WorkspaceBoundaryError),

    #[error(transparent)]
    Fs(#[from] FsError),

    #[error("snapshot not found: {0}")]
    NotFound(String),

    #[error("snapshot integrity check failed for {snapshot_id}: expected {expected}, got {actual}")]
    IntegrityMismatch {
        snapshot_id: String,
        expected: String,
        actual: String,
    },

    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),

    #[error("serialization error: {0}")]
    Serde(#[from] serde_json::Error),
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SnapshotRecord {
    pub id: String,
    pub target_relative_path: String,
    pub sha256: String,
    pub snapshot_file_name: String,
    pub size_bytes: u64,
    pub created_at_ms: i64,
    pub task_id: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RestoreResult {
    pub snapshot_id: String,
    pub target_path: String,
    pub restored_sha256: String,
}

fn snapshots_dir(canon_root: &Path) -> Result<PathBuf, SnapshotError> {
    let dir = canon_root.join(".uda").join("snapshots");
    fs::create_dir_all(&dir)?;
    Ok(dir)
}

pub fn create_snapshot(
    workspace_root: &Path,
    target_path: &Path,
    task_id: Option<&str>,
) -> Result<SnapshotRecord, SnapshotError> {
    let canon_root = canonicalize_workspace_root(workspace_root)?;
    let resolved = resolve_safe_path(&canon_root, target_path, false)?;
    let meta = fs::metadata(&resolved)?;
    if !meta.is_file() {
        return Err(SnapshotError::Fs(FsError::NotAFile(
            resolved.display().to_string(),
        )));
    }

    let sha256 = calculate_file_hash_raw(&resolved)?;
    let rel = resolved
        .strip_prefix(&canon_root)
        .map_err(|_| WorkspaceBoundaryError::PathTraversal(target_path.display().to_string()))?
        .display()
        .to_string();

    let id = next_unique_id("snap");
    let snap_file_name = format!("{id}.bin");
    let snap_dir = snapshots_dir(&canon_root)?;
    let snap_bin_path = snap_dir.join(&snap_file_name);
    let snap_meta_path = snap_dir.join(format!("{id}.json"));

    fs::copy(&resolved, &snap_bin_path)?;

    let record = SnapshotRecord {
        id,
        target_relative_path: rel,
        sha256,
        snapshot_file_name: snap_file_name,
        size_bytes: meta.len(),
        created_at_ms: now_epoch_ms(),
        task_id: task_id.map(str::to_string),
    };

    let json = serde_json::to_string_pretty(&record)?;
    fs::write(snap_meta_path, json)?;

    Ok(record)
}

pub fn restore_snapshot(
    workspace_root: &Path,
    snapshot_id: &str,
) -> Result<RestoreResult, SnapshotError> {
    if snapshot_id.is_empty()
        || snapshot_id.contains('/')
        || snapshot_id.contains('\\')
        || snapshot_id.contains("..")
    {
        return Err(SnapshotError::NotFound(snapshot_id.to_string()));
    }

    let canon_root = canonicalize_workspace_root(workspace_root)?;
    let snap_dir = snapshots_dir(&canon_root)?;
    let snap_meta_path = snap_dir.join(format!("{snapshot_id}.json"));
    if !snap_meta_path.exists() {
        return Err(SnapshotError::NotFound(snapshot_id.to_string()));
    }

    let record: SnapshotRecord = serde_json::from_str(&fs::read_to_string(&snap_meta_path)?)?;
    let snap_bin_path = snap_dir.join(&record.snapshot_file_name);
    if !snap_bin_path.exists() {
        return Err(SnapshotError::NotFound(snapshot_id.to_string()));
    }

    let actual_snap_hash = calculate_file_hash_raw(&snap_bin_path)?;
    if actual_snap_hash != record.sha256 {
        return Err(SnapshotError::IntegrityMismatch {
            snapshot_id: snapshot_id.to_string(),
            expected: record.sha256,
            actual: actual_snap_hash,
        });
    }

    let target = resolve_safe_path(&canon_root, Path::new(&record.target_relative_path), false)?;
    atomic_replace_from_file(&snap_bin_path, &target)?;

    let restored_hash = calculate_file_hash_raw(&target)?;
    Ok(RestoreResult {
        snapshot_id: record.id,
        target_path: target.display().to_string(),
        restored_sha256: restored_hash,
    })
}
