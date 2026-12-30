use crate::util::next_unique_id;
use serde::Deserialize;
use std::fs;
use std::io::{Read, Write};
use std::net::TcpStream;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};
use thiserror::Error;

#[derive(Debug, Error)]
pub enum SupervisorError {
    #[error("failed to spawn backend process: {0}")]
    SpawnFailed(#[from] std::io::Error),

    #[error("backend exited prematurely with status {0}")]
    ExitedEarly(String),

    #[error("timed out waiting for backend health check")]
    HealthTimeout,

    #[error("invalid port metadata: {0}")]
    InvalidPortFile(String),
}

#[derive(Debug, Deserialize)]
struct PortInfo {
    host: String,
    port: u16,
}

/// Manages the lifecycle of a single local Python backend process (Phase 4, S-07).
pub struct BackendSupervisor {
    child: Child,
    pub host: String,
    pub port: u16,
    pub session_token: String,
    port_file: PathBuf,
}

impl BackendSupervisor {
    pub fn start(
        python_bin: &Path,
        backend_dir: &Path,
        workspace_root: &Path,
        startup_timeout: Duration,
    ) -> Result<Self, SupervisorError> {
        let token = next_unique_id("tok");
        let uda_dir = workspace_root.join(".uda");
        fs::create_dir_all(&uda_dir)?;
        let port_file = uda_dir.join(format!("backend_{}.json", std::process::id()));
        let _ = fs::remove_file(&port_file);

        let mut child = Command::new(python_bin)
            .arg("-m")
            .arg("app.api.server")
            .arg("--host")
            .arg("127.0.0.1")
            .arg("--port")
            .arg("0")
            .current_dir(backend_dir)
            .env("PYTHONPATH", backend_dir)
            .env("UDA_SESSION_TOKEN", &token)
            .env("UDA_WORKSPACE_ROOT", workspace_root)
            .env("UDA_PORT_FILE", &port_file)
            .stdout(Stdio::null())
            .stderr(Stdio::piped())
            .spawn()?;

        let deadline = Instant::now() + startup_timeout;
        let mut port_info: Option<PortInfo> = None;

        while Instant::now() < deadline {
            if let Some(status) = child.try_wait()? {
                return Err(SupervisorError::ExitedEarly(status.to_string()));
            }
            if port_file.is_file() {
                let raw = fs::read_to_string(&port_file)?;
                let parsed: PortInfo = serde_json::from_str(&raw)
                    .map_err(|e| SupervisorError::InvalidPortFile(e.to_string()))?;
                port_info = Some(parsed);
                break;
            }
            std::thread::sleep(Duration::from_millis(40));
        }

        let info = port_info.ok_or(SupervisorError::HealthTimeout)?;
        let mut sup = Self {
            child,
            host: info.host,
            port: info.port,
            session_token: token,
            port_file,
        };

        // Wait for /health using authenticated HTTP request.
        while Instant::now() < deadline {
            if sup.health_ok() {
                return Ok(sup);
            }
            if let Some(status) = sup.child.try_wait()? {
                return Err(SupervisorError::ExitedEarly(status.to_string()));
            }
            std::thread::sleep(Duration::from_millis(40));
        }

        sup.shutdown();
        Err(SupervisorError::HealthTimeout)
    }

    pub fn health_ok(&self) -> bool {
        let addr = format!("{}:{}", self.host, self.port);
        let Ok(mut stream) = TcpStream::connect_timeout(
            &addr.parse().unwrap_or_else(|_| "127.0.0.1:0".parse().unwrap()),
            Duration::from_secs(2),
        ) else {
            return false;
        };
        let req = format!(
            "GET /health HTTP/1.1\r\nHost: {}\r\nX-UDA-Token: {}\r\nConnection: close\r\n\r\n",
            addr, self.session_token
        );
        if stream.write_all(req.as_bytes()).is_err() {
            return false;
        }
        let mut buf = String::new();
        if stream.read_to_string(&mut buf).is_err() {
            return false;
        }
        buf.starts_with("HTTP/1.1 200")
    }

    pub fn is_running(&mut self) -> bool {
        matches!(self.child.try_wait(), Ok(None))
    }

    pub fn shutdown(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
        let _ = fs::remove_file(&self.port_file);
    }
}

impl Drop for BackendSupervisor {
    fn drop(&mut self) {
        self.shutdown();
    }
}
