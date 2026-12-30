use crate::security::{
    canonicalize_workspace_root, detect_office_lock, resolve_safe_path, WorkspaceBoundaryError,
};
use crate::util::{next_unique_id, now_epoch_ms, to_hex};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::fs::{self, File};
use std::io::{BufReader, Read};
use std::path::{Path, PathBuf};
use thiserror::Error;

#[derive(Debug, Error)]
pub enum FsError {
    #[error(transparent)]
    Boundary(#[from] WorkspaceBoundaryError),

    #[error("target is not a regular file: {0}")]
    NotAFile(String),

    #[error("file already exists: {0}")]
    AlreadyExists(String),

    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct WorkspaceInfo {
    pub root_path: String,
    pub metadata_dir: String,
    pub name: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FileMetadata {
    pub path: String,
    pub relative_path: String,
    pub size_bytes: u64,
    pub sha256: Option<String>,
    pub modified_epoch_ms: i64,
    pub is_dir: bool,
    pub locked_by: Option<String>,
}

pub fn create_workspace(root_path: &Path, name: Option<&str>) -> Result<WorkspaceInfo, FsError> {
    if !root_path.exists() {
        fs::create_dir_all(root_path)?;
    }
    let canon_root = canonicalize_workspace_root(root_path)?;
    let uda_dir = canon_root.join(".uda");
    for sub in ["snapshots", "staging", "logs", "trash"] {
        fs::create_dir_all(uda_dir.join(sub))?;
    }

    let ws_name = name
        .map(str::to_string)
        .or_else(|| {
            canon_root
                .file_name()
                .and_then(|n| n.to_str())
                .map(str::to_string)
        })
        .unwrap_or_else(|| "workspace".to_string());

    Ok(WorkspaceInfo {
        root_path: canon_root.display().to_string(),
        metadata_dir: uda_dir.display().to_string(),
        name: ws_name,
    })
}

pub fn calculate_file_hash_raw(path: &Path) -> Result<String, FsError> {
    let meta = fs::symlink_metadata(path)?;
    if !meta.is_file() {
        return Err(FsError::NotAFile(path.display().to_string()));
    }
    let file = File::open(path)?;
    let mut reader = BufReader::new(file);
    let mut hasher = Sha256::new();
    let mut buf = [0u8; 65536];
    loop {
        let n = reader.read(&mut buf)?;
        if n == 0 {
            break;
        }
        hasher.update(&buf[..n]);
    }
    Ok(to_hex(&hasher.finalize()))
}

pub fn calculate_file_hash(
    workspace_root: &Path,
    target_path: &Path,
) -> Result<String, FsError> {
    let resolved = resolve_safe_path(workspace_root, target_path, false)?;
    calculate_file_hash_raw(&resolved)
}

pub fn read_file_metadata(
    workspace_root: &Path,
    target_path: &Path,
) -> Result<FileMetadata, FsError> {
    let canon_root = canonicalize_workspace_root(workspace_root)?;
    let resolved = resolve_safe_path(&canon_root, target_path, false)?;
    let meta = fs::metadata(&resolved)?;
    let rel = resolved
        .strip_prefix(&canon_root)
        .map(|p| p.display().to_string())
        .unwrap_or_else(|_| resolved.display().to_string());

    let modified_epoch_ms = meta
        .modified()
        .ok()
        .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
        .map(|d| d.as_millis() as i64)
        .unwrap_or(0);

    let sha256 = if meta.is_file() {
        Some(calculate_file_hash_raw(&resolved)?)
    } else {
        None
    };

    let locked_by = if meta.is_file() {
        detect_office_lock(&resolved).map(|p| p.display().to_string())
    } else {
        None
    };

    Ok(FileMetadata {
        path: resolved.display().to_string(),
        relative_path: rel,
        size_bytes: meta.len(),
        sha256,
        modified_epoch_ms,
        is_dir: meta.is_dir(),
        locked_by,
    })
}

fn collect_entries_recursive(
    canon_root: &Path,
    dir: &Path,
    out: &mut Vec<FileMetadata>,
) -> Result<(), FsError> {
    let read_dir = match fs::read_dir(dir) {
        Ok(rd) => rd,
        Err(_) => return Ok(()),
    };
    for entry_res in read_dir {
        let entry = match entry_res {
            Ok(e) => e,
            Err(_) => continue,
        };
        let fname = entry.file_name();
        let fname_str = fname.to_string_lossy();
        if fname_str == ".uda" || fname_str.starts_with(".~lock.") || fname_str.starts_with("~$") {
            continue;
        }
        let path = entry.path();
        let ftype = match entry.file_type() {
            Ok(t) => t,
            Err(_) => continue,
        };
        if ftype.is_symlink() && resolve_safe_path(canon_root, &path, false).is_err() {
            continue;
        }
        if let Ok(meta) = read_file_metadata(canon_root, &path) {
            let is_dir = meta.is_dir;
            out.push(meta);
            if is_dir && !ftype.is_symlink() {
                collect_entries_recursive(canon_root, &path, out)?;
            }
        }
    }
    Ok(())
}

pub fn list_workspace_files(workspace_root: &Path) -> Result<Vec<FileMetadata>, FsError> {
    let canon_root = canonicalize_workspace_root(workspace_root)?;
    let mut entries = Vec::new();
    collect_entries_recursive(&canon_root, &canon_root, &mut entries)?;
    entries.sort_by(|a, b| a.relative_path.cmp(&b.relative_path));
    Ok(entries)
}

pub fn copy_file(
    workspace_root: &Path,
    src_path: &Path,
    dst_path: &Path,
    overwrite: bool,
) -> Result<PathBuf, FsError> {
    let src = resolve_safe_path(workspace_root, src_path, false)?;
    let dst = resolve_safe_path(workspace_root, dst_path, false)?;
    if !src.is_file() {
        return Err(FsError::NotAFile(src.display().to_string()));
    }
    if dst.exists() && !overwrite {
        return Err(FsError::AlreadyExists(dst.display().to_string()));
    }
    if let Some(parent) = dst.parent() {
        fs::create_dir_all(parent)?;
    }
    fs::copy(&src, &dst)?;
    Ok(dst)
}

pub fn move_file(
    workspace_root: &Path,
    src_path: &Path,
    dst_path: &Path,
    overwrite: bool,
) -> Result<PathBuf, FsError> {
    let src = resolve_safe_path(workspace_root, src_path, false)?;
    let dst = resolve_safe_path(workspace_root, dst_path, false)?;
    if !src.exists() {
        return Err(FsError::NotAFile(src.display().to_string()));
    }
    if dst.exists() && !overwrite {
        return Err(FsError::AlreadyExists(dst.display().to_string()));
    }
    if let Some(parent) = dst.parent() {
        fs::create_dir_all(parent)?;
    }
    fs::rename(&src, &dst)?;
    Ok(dst)
}

pub fn rename_file(
    workspace_root: &Path,
    src_path: &Path,
    new_name: &str,
) -> Result<PathBuf, FsError> {
    if new_name.contains('/')
        || new_name.contains('\\')
        || new_name.is_empty()
        || new_name == "."
        || new_name == ".."
    {
        return Err(FsError::Boundary(WorkspaceBoundaryError::InvalidPath(
            new_name.to_string(),
        )));
    }
    let src = resolve_safe_path(workspace_root, src_path, false)?;
    let parent = src.parent().ok_or_else(|| {
        FsError::Boundary(WorkspaceBoundaryError::InvalidPath(src.display().to_string()))
    })?;
    let dst = parent.join(new_name);
    move_file(workspace_root, &src, &dst, false)
}

pub fn delete_to_trash(
    workspace_root: &Path,
    target_path: &Path,
) -> Result<PathBuf, FsError> {
    let canon_root = canonicalize_workspace_root(workspace_root)?;
    let target = resolve_safe_path(&canon_root, target_path, false)?;
    if !target.exists() {
        return Err(FsError::NotAFile(target.display().to_string()));
    }
    let trash_dir = canon_root.join(".uda").join("trash");
    fs::create_dir_all(&trash_dir)?;
    let fname = target
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or("item");
    let trash_name = format!("{}_{}_{}", now_epoch_ms(), next_unique_id("trash"), fname);
    let trash_dst = trash_dir.join(trash_name);
    fs::rename(&target, &trash_dst)?;
    Ok(trash_dst)
}
