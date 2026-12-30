use crate::filesystem::{calculate_file_hash_raw, FsError};
use crate::security::{
    canonicalize_workspace_root, detect_office_lock, resolve_safe_path, WorkspaceBoundaryError,
};
use crate::snapshots::{create_snapshot, SnapshotError};
use crate::util::{atomic_replace_from_file, next_unique_id, now_epoch_ms};
use serde::{Deserialize, Serialize};
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use thiserror::Error;

#[derive(Debug, Error)]
pub enum BrokerError {
    #[error(transparent)]
    Boundary(#[from] WorkspaceBoundaryError),

    #[error(transparent)]
    Fs(#[from] FsError),

    #[error(transparent)]
    Snapshot(#[from] SnapshotError),

    #[error("invalid staging path: {0}")]
    InvalidStagingPath(String),

    #[error("target file is locked by an editor ({0})")]
    FileLocked(String),

    #[error("optimistic concurrency conflict: expected base hash {expected}, found {actual}")]
    HashConflict { expected: String, actual: String },

    #[error("target file already exists and expected_base_hash is missing")]
    MissingBaseHash,

    #[error("target file does not exist and allow_create is false: {0}")]
    CreateNotAllowed(String),

    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),

    #[error("serialization error: {0}")]
    Serde(#[from] serde_json::Error),
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CommitRequest {
    pub task_id: String,
    pub workspace_root: PathBuf,
    pub target_relative_path: PathBuf,
    pub staging_relative_path: PathBuf,
    pub expected_base_hash: Option<String>,
    pub allow_create: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CommitResult {
    pub task_id: String,
    pub target_relative_path: String,
    pub previous_hash: Option<String>,
    pub new_hash: String,
    pub snapshot_id: Option<String>,
    pub audit_id: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
struct AuditEntry {
    audit_id: String,
    timestamp_ms: i64,
    action: String,
    task_id: String,
    target_relative_path: String,
    previous_hash: Option<String>,
    new_hash: String,
    snapshot_id: Option<String>,
}

fn resolve_staging_file(
    canon_root: &Path,
    task_id: &str,
    staging_relative_path: &Path,
) -> Result<PathBuf, BrokerError> {
    if task_id.is_empty()
        || task_id.contains('/')
        || task_id.contains('\\')
        || task_id.contains("..")
    {
        return Err(BrokerError::InvalidStagingPath(task_id.to_string()));
    }

    let staging_task_root = canon_root.join(".uda").join("staging").join(task_id);
    if !staging_task_root.is_dir() {
        return Err(BrokerError::InvalidStagingPath(
            staging_task_root.display().to_string(),
        ));
    }

    let resolved = resolve_safe_path(&staging_task_root, staging_relative_path, true)
        .map_err(|e| BrokerError::InvalidStagingPath(e.to_string()))?;

    if !resolved.is_file() {
        return Err(BrokerError::InvalidStagingPath(format!(
            "staging output file does not exist: {}",
            resolved.display()
        )));
    }
    Ok(resolved)
}

pub fn commit_staged_file(req: &CommitRequest) -> Result<CommitResult, BrokerError> {
    let canon_root = canonicalize_workspace_root(&req.workspace_root)?;
    let target = resolve_safe_path(&canon_root, &req.target_relative_path, false)?;
    let staging_file = resolve_staging_file(&canon_root, &req.task_id, &req.staging_relative_path)?;

    if let Some(lock_path) = detect_office_lock(&target) {
        return Err(BrokerError::FileLocked(lock_path.display().to_string()));
    }

    let (previous_hash, snapshot_id) = if target.exists() {
        let current_hash = calculate_file_hash_raw(&target)?;
        let expected = req
            .expected_base_hash
            .as_deref()
            .ok_or(BrokerError::MissingBaseHash)?;
        if current_hash != expected {
            return Err(BrokerError::HashConflict {
                expected: expected.to_string(),
                actual: current_hash,
            });
        }
        let snap = create_snapshot(&canon_root, &target, Some(&req.task_id))?;
        (Some(current_hash), Some(snap.id))
    } else {
        if !req.allow_create {
            return Err(BrokerError::CreateNotAllowed(target.display().to_string()));
        }
        if let Some(expected) = &req.expected_base_hash {
            return Err(BrokerError::HashConflict {
                expected: expected.clone(),
                actual: "<missing>".to_string(),
            });
        }
        (None, None)
    };

    atomic_replace_from_file(&staging_file, &target)?;

    let new_hash = calculate_file_hash_raw(&target)?;
    let target_rel = target
        .strip_prefix(&canon_root)
        .map_err(|_| WorkspaceBoundaryError::PathTraversal(target.display().to_string()))?
        .display()
        .to_string();

    let audit_id = next_unique_id("aud");
    let audit_entry = AuditEntry {
        audit_id: audit_id.clone(),
        timestamp_ms: now_epoch_ms(),
        action: "commit_staged_file".to_string(),
        task_id: req.task_id.clone(),
        target_relative_path: target_rel.clone(),
        previous_hash: previous_hash.clone(),
        new_hash: new_hash.clone(),
        snapshot_id: snapshot_id.clone(),
    };

    let logs_dir = canon_root.join(".uda").join("logs");
    fs::create_dir_all(&logs_dir)?;
    let mut log_file = OpenOptions::new()
        .create(true)
        .append(true)
        .open(logs_dir.join("audit.jsonl"))?;
    writeln!(log_file, "{}", serde_json::to_string(&audit_entry)?)?;

    Ok(CommitResult {
        task_id: req.task_id.clone(),
        target_relative_path: target_rel,
        previous_hash,
        new_hash,
        snapshot_id,
        audit_id,
    })
}
