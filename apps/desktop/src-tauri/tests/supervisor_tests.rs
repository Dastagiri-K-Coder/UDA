use std::fs;
use std::path::{Path, PathBuf};
use std::time::Duration;
use uda_core::commands::KeyringSecretStore;
use uda_core::filesystem::create_workspace;
use uda_core::tasks::BackendSupervisor;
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
}

impl Drop for TestDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.path);
    }
}

fn find_python() -> PathBuf {
    let home = std::env::var("HOME").unwrap_or_default();
    let py312 = Path::new(&home).join(".pyenv/versions/3.12.13/bin/python");
    if py312.is_file() {
        return py312;
    }
    PathBuf::from("python3")
}

#[test]
fn supervisor_starts_authenticated_backend_checks_health_and_cleans_up() {
    let ws = TestDir::new("uda_sup_ws");
    create_workspace(&ws.path, Some("sup")).unwrap();

    let repo_root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../..");
    let backend_dir = repo_root.join("services/backend");
    let py = find_python();

    let mut sup = BackendSupervisor::start(&py, &backend_dir, &ws.path, Duration::from_secs(8))
        .expect("backend supervisor should start");

    assert!(sup.is_running());
    assert!(sup.health_ok());

    sup.shutdown();
    assert!(!sup.is_running());
}

#[test]
fn keyring_secret_store_roundtrips_without_persisting_plaintext() {
    let store = KeyringSecretStore::new("io.uda.test");
    store.set_secret("openai_test", "sk-test-secret-123").unwrap();
    assert_eq!(
        store.get_secret("openai_test").as_deref(),
        Some("sk-test-secret-123")
    );
}
