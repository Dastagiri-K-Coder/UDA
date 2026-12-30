use std::collections::HashMap;
use std::process::{Command, Stdio};
use std::sync::Mutex;

/// OS keyring wrapper (S-23): delegates to Linux `secret-tool` when available,
/// falling back to an in-memory session map so secrets are never written to SQLite,
/// plain config files, or logs.
pub struct KeyringSecretStore {
    service: String,
    memory_fallback: Mutex<HashMap<String, String>>,
}

impl KeyringSecretStore {
    pub fn new(service: impl Into<String>) -> Self {
        Self {
            service: service.into(),
            memory_fallback: Mutex::new(HashMap::new()),
        }
    }

    pub fn set_secret(&self, account: &str, value: &str) -> Result<(), String> {
        if let Ok(mut child) = Command::new("secret-tool")
            .args([
                "store",
                "--label",
                &format!("UDA ({account})"),
                "service",
                &self.service,
                "account",
                account,
            ])
            .stdin(Stdio::piped())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
        {
            if let Some(mut stdin) = child.stdin.take() {
                use std::io::Write;
                let _ = stdin.write_all(value.as_bytes());
            }
            if let Ok(status) = child.wait() {
                if status.success() {
                    return Ok(());
                }
            }
        }
        let mut guard = self.memory_fallback.lock().map_err(|e| e.to_string())?;
        guard.insert(account.to_string(), value.to_string());
        Ok(())
    }

    pub fn get_secret(&self, account: &str) -> Option<String> {
        if let Ok(out) = Command::new("secret-tool")
            .args(["lookup", "service", &self.service, "account", account])
            .output()
        {
            if out.status.success() {
                let s = String::from_utf8_lossy(&out.stdout).trim().to_string();
                if !s.is_empty() {
                    return Some(s);
                }
            }
        }
        let guard = self.memory_fallback.lock().ok()?;
        guard.get(account).cloned()
    }
}
