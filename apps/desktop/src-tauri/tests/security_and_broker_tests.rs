use std::fs;
use std::os::unix::fs::symlink;
use std::path::{Path, PathBuf};
use uda_core::broker::{commit_staged_file, BrokerError, CommitRequest};
use uda_core::filesystem::{
    calculate_file_hash, create_workspace, delete_to_trash, list_workspace_files,
};
use uda_core::security::{resolve_safe_path, WorkspaceBoundaryError};
use uda_core::snapshots::{create_snapshot, restore_snapshot, SnapshotError};
use uda_core::util::next_unique_id;

struct TestDir {
    path: PathBuf,
}

impl TestDir {
    fn new(label: &str) -> Self {
        let path = std::env::temp_dir().join(next_unique_id(label));
        fs::create_dir_all(&path).unwrap();
        Self { path }
    }

    fn path(&self) -> &Path {
        &self.path
    }
}

impl Drop for TestDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.path);
    }
}

#[derive(serde::Deserialize)]
struct VectorFile {
    cases: Vec<VectorCase>,
}

#[derive(serde::Deserialize)]
struct VectorCase {
    name: String,
    path: String,
    expected: String,
}

#[test]
fn shared_workspace_guard_vectors() {
    let ws = TestDir::new("uda_vec");
    create_workspace(ws.path(), Some("vec")).unwrap();
    fs::create_dir_all(ws.path().join("notes")).unwrap();

    let vectors_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../../packages/contracts/schemas/workspace-guard-vectors.json");
    let raw = fs::read_to_string(vectors_path).unwrap();
    let parsed: VectorFile = serde_json::from_str(&raw).unwrap();

    for case in parsed.cases {
        let res = resolve_safe_path(ws.path(), Path::new(&case.path), false);
        match case.expected.as_str() {
            "allow" => assert!(res.is_ok(), "case {} should allow, got {:?}", case.name, res),
            "reject" => assert!(res.is_err(), "case {} should reject, got {:?}", case.name, res),
            other => panic!("unexpected expected value: {other}"),
        }
    }
}

#[test]
fn rejects_external_symlink_intermediate_symlink_and_dangling_symlink() {
    let ws = TestDir::new("uda_ws");
    let outside = TestDir::new("uda_out");
    create_workspace(ws.path(), None).unwrap();

    let secret = outside.path().join("secret.txt");
    fs::write(&secret, b"top-secret").unwrap();

    let direct_link = ws.path().join("escape_file.txt");
    symlink(&secret, &direct_link).unwrap();
    assert!(matches!(
        resolve_safe_path(ws.path(), Path::new("escape_file.txt"), false),
        Err(WorkspaceBoundaryError::SymlinkEscape(_))
    ));

    let dir_link = ws.path().join("escape_dir");
    symlink(outside.path(), &dir_link).unwrap();
    assert!(matches!(
        resolve_safe_path(ws.path(), Path::new("escape_dir/new_file.docx"), false),
        Err(WorkspaceBoundaryError::SymlinkEscape(_))
    ));

    let dangling = ws.path().join("dangling.txt");
    symlink(outside.path().join("nonexistent.txt"), &dangling).unwrap();
    assert!(matches!(
        resolve_safe_path(ws.path(), Path::new("dangling.txt"), false),
        Err(WorkspaceBoundaryError::SymlinkEscape(_))
    ));

    fs::write(ws.path().join("real.txt"), b"ok").unwrap();
    symlink(ws.path().join("real.txt"), ws.path().join("alias.txt")).unwrap();
    assert!(resolve_safe_path(ws.path(), Path::new("alias.txt"), false).is_ok());
}

#[test]
fn snapshot_and_restore_are_byte_exact_and_detect_tampering() {
    let ws = TestDir::new("uda_snap");
    create_workspace(ws.path(), None).unwrap();

    let target = ws.path().join("report.docx");
    let original_bytes = b"PK\x03\x04original-content-v1\x00\xff";
    fs::write(&target, original_bytes).unwrap();

    let snap = create_snapshot(ws.path(), &target, Some("t_001")).unwrap();
    let orig_hash = calculate_file_hash(ws.path(), Path::new("report.docx")).unwrap();
    assert_eq!(snap.sha256, orig_hash);

    fs::write(&target, b"corrupted-or-modified").unwrap();
    assert_ne!(fs::read(&target).unwrap(), original_bytes);

    let restored = restore_snapshot(ws.path(), &snap.id).unwrap();
    assert_eq!(restored.restored_sha256, orig_hash);
    assert_eq!(fs::read(&target).unwrap(), original_bytes);

    let snap_bin = ws.path().join(".uda/snapshots").join(&snap.snapshot_file_name);
    fs::write(&snap_bin, b"tampered").unwrap();
    assert!(matches!(
        restore_snapshot(ws.path(), &snap.id),
        Err(SnapshotError::IntegrityMismatch { .. })
    ));
}

#[test]
fn commit_broker_enforces_concurrency_locks_and_atomicity() {
    let ws = TestDir::new("uda_broker");
    create_workspace(ws.path(), None).unwrap();

    let target_rel = PathBuf::from("project_report.docx");
    let target_abs = ws.path().join(&target_rel);
    fs::write(&target_abs, b"v1-bytes").unwrap();
    let v1_hash = calculate_file_hash(ws.path(), &target_rel).unwrap();

    let task_id = "t_commit_01";
    let staging_dir = ws.path().join(".uda/staging").join(task_id);
    fs::create_dir_all(&staging_dir).unwrap();
    fs::write(staging_dir.join("output.docx"), b"v2-bytes").unwrap();

    let lock_path = ws.path().join(".~lock.project_report.docx#");
    fs::write(&lock_path, b"lock").unwrap();
    let req = CommitRequest {
        task_id: task_id.to_string(),
        workspace_root: ws.path().to_path_buf(),
        target_relative_path: target_rel.clone(),
        staging_relative_path: PathBuf::from("output.docx"),
        expected_base_hash: Some(v1_hash.clone()),
        allow_create: false,
    };
    assert!(matches!(commit_staged_file(&req), Err(BrokerError::FileLocked(_))));
    fs::remove_file(&lock_path).unwrap();

    let stale_req = CommitRequest {
        expected_base_hash: Some("deadbeef".to_string()),
        ..req.clone()
    };
    assert!(matches!(
        commit_staged_file(&stale_req),
        Err(BrokerError::HashConflict { .. })
    ));
    assert_eq!(fs::read(&target_abs).unwrap(), b"v1-bytes");

    let res = commit_staged_file(&req).unwrap();
    assert_eq!(fs::read(&target_abs).unwrap(), b"v2-bytes");
    assert_eq!(res.previous_hash.as_deref(), Some(v1_hash.as_str()));
    assert!(res.snapshot_id.is_some());

    let audit_log = fs::read_to_string(ws.path().join(".uda/logs/audit.jsonl")).unwrap();
    assert!(audit_log.contains(&res.audit_id));
    assert!(audit_log.contains(task_id));

    restore_snapshot(ws.path(), res.snapshot_id.as_deref().unwrap()).unwrap();
    assert_eq!(fs::read(&target_abs).unwrap(), b"v1-bytes");
}

#[test]
fn list_files_ignores_uda_and_lock_files_and_delete_to_trash_is_recoverable() {
    let ws = TestDir::new("uda_list");
    create_workspace(ws.path(), None).unwrap();
    fs::write(ws.path().join("notes.md"), b"hello").unwrap();
    fs::write(ws.path().join(".~lock.notes.md#"), b"lock").unwrap();

    let files = list_workspace_files(ws.path()).unwrap();
    assert_eq!(files.len(), 1);
    assert_eq!(files[0].relative_path, "notes.md");

    let trashed = delete_to_trash(ws.path(), Path::new("notes.md")).unwrap();
    assert!(!ws.path().join("notes.md").exists());
    assert!(trashed.exists());
}
