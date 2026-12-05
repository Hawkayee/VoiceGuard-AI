"""Verify an isolated Compose project, including its own disposable volume."""
import json
import os
import secrets
import socket
import subprocess
import time
from pathlib import Path

from examples.assessment_demo import request


def main():
    project = "voiceguard-smoke-" + secrets.token_hex(8)
    token = secrets.token_urlsafe(32)
    env = os.environ.copy()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env["VOICEGUARD_PORT"] = str(port)
    env["VOICEGUARD_API_CREDENTIALS"] = json.dumps([{"token": token, "tenant": "tenant_demo", "principal": "smoke", "role": "admin"}])
    compose = ["docker", "compose", "-p", project]
    try:
        subprocess.run(compose + ["up", "-d", "--build", "app"], env=env, check=True)
        base = f"http://127.0.0.1:{port}"
        for attempt in range(100):
            try:
                if request(base, "/health/ready")[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(.2)
        else:
            raise RuntimeError("container readiness timed out")
        assert request(base, "/")[0] == 200 and request(base, "/v1/session")[0] == 401
        assert request(base, "/v1/session", token)[0] == 200
        if env.get("VOICEGUARD_BROWSER_SMOKE") == "1":
            env["VOICEGUARD_SMOKE_URL"] = base
            env["VOICEGUARD_SMOKE_TOKEN"] = token
            frontend = Path(__file__).resolve().parents[1] / "frontend"
            subprocess.run(["node", str(frontend / "tests" / "container-browser.mjs")], cwd=frontend, env=env, check=True)
        uid = subprocess.check_output(compose + ["exec", "-T", "app", "id", "-u"], env=env, text=True).strip()
        assert uid == "10001", uid
        status, body = request(base, "/v1/demo/run", token, {"count": 1, "seed": 99, "scenario": "baseline"})
        result = json.loads(body)
        assert status == 200 and result["accepted"] == 1
        for attempt in range(100):
            _, body = request(base, "/v1/jobs/" + result["job_ids"][0], token)
            job = json.loads(body)
            if job["state"] == "COMPLETED":
                break
            assert job["state"] != "FAILED", job
            time.sleep(.2)
        else:
            raise RuntimeError("container audit timed out")
        subprocess.run(compose + ["restart", "app"], env=env, check=True)
        for attempt in range(100):
            try:
                if request(base, "/health/ready")[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(.2)
        else:
            raise RuntimeError("container restart timed out")
        status, body = request(base, "/v1/audits/" + job["audit_id"], token)
        assert status == 200 and json.loads(body)["status"] == "COMPLIANT"
        print(json.dumps({"dashboard": "served", "auth": "enforced", "uid": uid, "volume_report_survived_restart": True}))
    finally:
        # The random project name scopes deletion to this run's own disposable volume.
        subprocess.run(compose + ["down", "--volumes", "--remove-orphans"], env=env, check=True)


if __name__ == "__main__":
    main()
