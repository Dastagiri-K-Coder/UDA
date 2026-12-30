use std::path::{Component, Path, PathBuf};
use thiserror::Error;

#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize, serde::Deserialize, Default)]
#[serde(rename_all = "snake_case")]
pub enum AutonomyLevel {
    L0ReadOnly,
    #[default]
    L1Propose,
    L2AutonomousEdit,
    L3AutonomousFileOps,
}

#[derive(Debug, Error)]
pub enum WorkspaceBoundaryError {
    #[error("workspace root does not exist or is not a directory: {0}")]
    InvalidWorkspaceRoot(String),

    #[error("invalid path: {0}")]
    InvalidPath(String),

    #[error("path escapes workspace boundary: {0}")]
    PathTraversal(String),

    #[error("symlink escapes workspace boundary: {0}")]
    SymlinkEscape(String),

    #[error("access to internal .uda directory is restricted for this operation: {0}")]
    InternalMetadataAccessDenied(String),

    #[error("I/O error while validating path: {0}")]
    Io(#[from] std::io::Error),
}

/// Canonicalize `workspace_root` and confirm it is a directory.
pub fn canonicalize_workspace_root(workspace_root: &Path) -> Result<PathBuf, WorkspaceBoundaryError> {
    let meta = std::fs::symlink_metadata(workspace_root).map_err(|_| {
        WorkspaceBoundaryError::InvalidWorkspaceRoot(workspace_root.display().to_string())
    })?;
    if meta.file_type().is_symlink() {
        // Resolve root symlink only if it points to a real directory.
        let canon = workspace_root.canonicalize().map_err(|_| {
            WorkspaceBoundaryError::InvalidWorkspaceRoot(workspace_root.display().to_string())
        })?;
        if !canon.is_dir() {
            return Err(WorkspaceBoundaryError::InvalidWorkspaceRoot(
                workspace_root.display().to_string(),
            ));
        }
        return Ok(canon);
    }
    if !meta.is_dir() {
        return Err(WorkspaceBoundaryError::InvalidWorkspaceRoot(
            workspace_root.display().to_string(),
        ));
    }
    Ok(workspace_root.canonicalize()?)
}

/// Resolve `target_path` safely within `workspace_root`.
///
/// Rejects:
/// - NUL bytes or empty paths
/// - `..` traversal escaping `workspace_root`
/// - absolute paths outside `workspace_root`
/// - symlinks (including intermediate directory symlinks and dangling symlinks) whose target lies outside `workspace_root`
/// - paths inside `.uda/` unless `allow_internal_uda` is true
pub fn resolve_safe_path(
    workspace_root: &Path,
    target_path: &Path,
    allow_internal_uda: bool,
) -> Result<PathBuf, WorkspaceBoundaryError> {
    let canon_root = canonicalize_workspace_root(workspace_root)?;

    let raw_str = target_path.to_str().ok_or_else(|| {
        WorkspaceBoundaryError::InvalidPath("non-UTF-8 path is not supported".to_string())
    })?;
    if raw_str.is_empty() || raw_str.contains('\0') {
        return Err(WorkspaceBoundaryError::InvalidPath(
            "empty or NUL-containing path".to_string(),
        ));
    }

    let candidate = if target_path.is_absolute() {
        target_path.to_path_buf()
    } else {
        canon_root.join(target_path)
    };

    // Normalize lexical components and reject escaping above canon_root before touching disk.
    let normalized = lexical_normalize_within(&canon_root, &candidate)?;

    // Walk component-by-component from canon_root to check every existing segment for symlinks.
    let rel = normalized.strip_prefix(&canon_root).map_err(|_| {
        WorkspaceBoundaryError::PathTraversal(target_path.display().to_string())
    })?;

    if !allow_internal_uda {
        if let Some(Component::Normal(first)) = rel.components().next() {
            if first == ".uda" {
                return Err(WorkspaceBoundaryError::InternalMetadataAccessDenied(
                    target_path.display().to_string(),
                ));
            }
        }
    }

    let mut current = canon_root.clone();
    for comp in rel.components() {
        match comp {
            Component::Normal(seg) => {
                current.push(seg);
                match std::fs::symlink_metadata(&current) {
                    Ok(meta) => {
                        if meta.file_type().is_symlink() {
                            // Even if dangling, inspect read_link and canonicalize if possible.
                            let link_target = std::fs::read_link(&current)?;
                            let resolved_link = if link_target.is_absolute() {
                                link_target
                            } else {
                                current
                                    .parent()
                                    .unwrap_or(&canon_root)
                                    .join(&link_target)
                            };
                            match resolved_link.canonicalize() {
                                Ok(canon_target) => {
                                    if !canon_target.starts_with(&canon_root) {
                                        return Err(WorkspaceBoundaryError::SymlinkEscape(
                                            current.display().to_string(),
                                        ));
                                    }
                                    current = canon_target;
                                }
                                Err(_) => {
                                    // Dangling symlink: reject if lexical target escapes or is unresolvable outside root.
                                    let lex = lexical_normalize_raw(&resolved_link);
                                    if !lex.starts_with(&canon_root) {
                                        return Err(WorkspaceBoundaryError::SymlinkEscape(
                                            current.display().to_string(),
                                        ));
                                    }
                                    return Err(WorkspaceBoundaryError::SymlinkEscape(format!(
                                        "dangling symlink rejected: {}",
                                        current.display()
                                    )));
                                }
                            }
                        }
                    }
                    Err(e) if e.kind() == std::io::ErrorKind::NotFound => {
                        // Remaining components do not exist yet; current parent chain was already verified.
                        continue;
                    }
                    Err(e) => return Err(WorkspaceBoundaryError::Io(e)),
                }
            }
            Component::CurDir => {}
            Component::ParentDir | Component::RootDir | Component::Prefix(_) => {
                return Err(WorkspaceBoundaryError::PathTraversal(
                    target_path.display().to_string(),
                ));
            }
        }
    }

    // Final canonical check on the deepest existing ancestor.
    let mut existing = current.clone();
    while !existing.exists() {
        if !existing.pop() {
            return Err(WorkspaceBoundaryError::PathTraversal(
                target_path.display().to_string(),
            ));
        }
    }
    let canon_existing = existing.canonicalize()?;
    if !canon_existing.starts_with(&canon_root) {
        return Err(WorkspaceBoundaryError::SymlinkEscape(
            target_path.display().to_string(),
        ));
    }

    if !allow_internal_uda {
        if let Ok(final_rel) = current.strip_prefix(&canon_root) {
            if let Some(Component::Normal(first)) = final_rel.components().next() {
                if first == ".uda" {
                    return Err(WorkspaceBoundaryError::InternalMetadataAccessDenied(
                        target_path.display().to_string(),
                    ));
                }
            }
        }
    }

    Ok(current)
}

fn lexical_normalize_raw(path: &Path) -> PathBuf {
    let mut stack: Vec<Component<'_>> = Vec::new();
    for comp in path.components() {
        match comp {
            Component::CurDir => {}
            Component::ParentDir => {
                if matches!(stack.last(), Some(Component::Normal(_))) {
                    stack.pop();
                } else if !matches!(stack.last(), Some(Component::RootDir)) {
                    stack.push(comp);
                }
            }
            c => stack.push(c),
        }
    }
    stack.iter().collect()
}

fn lexical_normalize_within(
    canon_root: &Path,
    candidate: &Path,
) -> Result<PathBuf, WorkspaceBoundaryError> {
    let normalized = lexical_normalize_raw(candidate);
    if !normalized.starts_with(canon_root) {
        return Err(WorkspaceBoundaryError::PathTraversal(
            candidate.display().to_string(),
        ));
    }
    Ok(normalized)
}

/// Detect LibreOffice (`.~lock.<name>#`) or Microsoft Office (`~$<name>`) lock files in the target directory.
pub fn detect_office_lock(target_path: &Path) -> Option<PathBuf> {
    let parent = target_path.parent()?;
    let file_name = target_path.file_name()?.to_str()?;

    let lo_lock = parent.join(format!(".~lock.{file_name}#"));
    if lo_lock.exists() {
        return Some(lo_lock);
    }

    let ms_lock = parent.join(format!("~${file_name}"));
    if ms_lock.exists() {
        return Some(ms_lock);
    }

    None
}
