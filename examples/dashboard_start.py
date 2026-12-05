"""Run both local synthetic dashboard services with a fresh session credential."""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]


def wait_ready(url: str, processes: list[subprocess.Popen], *, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if any(process.poll() is not None for process in processes):
            raise RuntimeError("A dashboard service exited during startup")
        try:
            with urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, URLError):
            time.sleep(.1)
    raise RuntimeError("Dashboard services did not become ready")


def stop_process(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def main() -> None:
    node = shutil.which("node")
    vite = ROOT / "frontend" / "node_modules" / "vite" / "bin" / "vite.js"
    if node is None or not vite.exists():
        raise RuntimeError("Node and installed frontend dependencies are required; run npm install in frontend")
    for port in (8000, 5173):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                raise RuntimeError(f"Local port {port} is unavailable") from None
    token = secrets.token_urlsafe(32)
    credential = {"token": token, "tenant": "tenant_demo", "principal": "local_admin", "role": "admin"}
    environment = os.environ.copy()
    environment.update({"VOICEGUARD_ENVIRONMENT": "development", "VOICEGUARD_DEMO_MODE": "1",
                        "VOICEGUARD_API_CREDENTIALS": json.dumps([credential]),
                        "VOICEGUARD_DB_PATH": os.environ.get("VOICEGUARD_DB_PATH", str(ROOT / "voiceguard-dashboard.sqlite3"))})
    options = {"cwd": str(ROOT), "env": environment, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    processes: list[subprocess.Popen] = []
    try:
        processes.append(subprocess.Popen([sys.executable, "-m", "uvicorn", "examples.api_server:create_local_app", "--factory", "--host", "127.0.0.1", "--port", "8000", "--no-access-log"], **options))
        frontend_options = {**options, "cwd": str(ROOT / "frontend")}
        processes.append(subprocess.Popen([node, str(vite), "--host", "127.0.0.1", "--port", "5173", "--strictPort"], **frontend_options))
        wait_ready("http://127.0.0.1:8000/health/ready", processes)
        wait_ready("http://127.0.0.1:5173/", processes)
        print("Dashboard: http://127.0.0.1:5173/", flush=True)
        print("Backend: http://127.0.0.1:8000/", flush=True)
        print("Local session credential:", token, flush=True)
        print("Paste the credential into the dashboard. Press Enter to stop.", flush=True)
        input()
    finally:
        for process in reversed(processes):
            stop_process(process)


if __name__ == "__main__":
    main()
