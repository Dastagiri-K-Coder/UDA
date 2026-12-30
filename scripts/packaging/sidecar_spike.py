#!/usr/bin/env python3
"""Slice S0 Sidecar Packaging Spike (S-22): spawns backend on 127.0.0.1:0 with token auth and verifies /health & RSS."""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[2]


def read_rss_mb(pid: int) -> float:
    status = Path(f"/proc/{pid}/status").read_text(encoding="utf-8")
    for line in status.splitlines():
        if line.startswith("VmRSS:"):
            kb = int(line.split()[1])
            return kb / 1024.0
    return 0.0


def run_spike() -> dict:
    token = secrets.token_urlsafe(24)
    with tempfile.TemporaryDirectory(prefix="uda_sidecar_spike_") as ws:
        port_file = Path(ws) / ".uda" / "backend_port.json"
        port_file.parent.mkdir(parents=True, exist_ok=True)

        env = os.environ.copy()
        env["PYTHONPATH"] = str(REPO_ROOT / "services" / "backend")
        env["UDA_SESSION_TOKEN"] = token
        env["UDA_WORKSPACE_ROOT"] = ws
        env["UDA_PORT_FILE"] = str(port_file)

        proc = subprocess.Popen(
            [sys.executable, "-m", "app.api.server", "--host", "127.0.0.1", "--port", "0"],
            cwd=str(REPO_ROOT / "services" / "backend"),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            deadline = time.time() + 8.0
            port = None
            while time.time() < deadline:
                if port_file.is_file():
                    data = json.loads(port_file.read_text(encoding="utf-8"))
                    port = int(data["port"])
                    break
                if proc.poll() is not None:
                    raise RuntimeError(f"Sidecar exited early: {proc.stderr.read()}")
                time.sleep(0.05)

            if port is None:
                raise TimeoutError("Timed out waiting for sidecar port file")

            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/health",
                headers={"X-UDA-Token": token},
            )
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(req, timeout=3.0) as resp:
                health = json.loads(resp.read().decode("utf-8"))

            rss_mb = read_rss_mb(proc.pid)
            return {
                "ok": True,
                "port": port,
                "health": health,
                "rss_mb": round(rss_mb, 2),
                "within_budget_300mb": rss_mb < 300.0,
            }
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    print(json.dumps(run_spike(), indent=2))
