"""End-to-end synthetic assessment over HTTP, including a persistent restart."""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request(base, path, token=None, data=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = Request(base + path, data=None if data is None else json.dumps(data).encode(), headers=headers)
    try:
        with urlopen(req, timeout=5) as response:
            raw = response.read()
            return response.status, raw
    except HTTPError as error:
        return error.code, error.read()


def start(env, port):
    process = subprocess.Popen([sys.executable, "-m", "uvicorn", "examples.container_server:create_container_app", "--factory", "--host", "127.0.0.1", "--port", str(port), "--no-access-log"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Assessment API exited before readiness")
        try:
            if request(f"http://127.0.0.1:{port}", "/health/ready")[0] == 200:
                return process
        except (OSError, URLError):
            pass
        time.sleep(.1)
    stop(process)
    raise RuntimeError("Assessment API readiness timed out")


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def main():
    overall = time.perf_counter()
    token = secrets.token_urlsafe(32)
    env = os.environ.copy()
    env.update({"VOICEGUARD_ENVIRONMENT": "development", "VOICEGUARD_DEMO_MODE": "1", "VOICEGUARD_API_CREDENTIALS": json.dumps([{"token": token, "tenant": "tenant_demo", "principal": "assessment", "role": "admin"}])})
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="voiceguard-assessment-") as directory:
        db_path = Path(directory) / "assessment.sqlite3"
        env["VOICEGUARD_DB_PATH"] = str(db_path)
        started = time.perf_counter()
        process = start(env, port)
        startup = time.perf_counter() - started
        reports = {}
        try:
            status, body = request(base, "/")
            assert status == 200 and b"<html" in body.lower(), "dashboard not served"
            assert request(base, "/v1/session")[0] == 401, "authentication not enforced"
            assert request(base, "/v1/session", token)[0] == 200, "authenticated session failed"
            for scenario, verdict, speech in (("baseline", "COMPLIANT", "VERIFIED_NO_SPEECH"), ("consent_revoked", "VIOLATION", "VERIFIED_NO_SPEECH"), ("threatening", "REVIEW_REQUIRED", "VERIFIED_TRANSCRIPT")):
                status, body = request(base, "/v1/demo/run", token, {"count": 1, "seed": 19, "scenario": scenario})
                result = json.loads(body)
                assert status == 200 and result["accepted"] == 1 and result["rejected"] == 0 and result["backpressure"] == 0, result
                job_id = result["job_ids"][0]
                deadline = time.monotonic() + 30
                while True:
                    status, body = request(base, "/v1/jobs/" + job_id, token)
                    job = json.loads(body)
                    assert status == 200 and job["state"] != "FAILED", job
                    if job["state"] == "COMPLETED":
                        break
                    if time.monotonic() >= deadline:
                        raise RuntimeError("Audit did not complete")
                    time.sleep(.05)
                status, body = request(base, "/v1/audits/" + job["audit_id"], token)
                report = json.loads(body)
                assert status == 200 and report["status"] == verdict and report["speech_coverage"] == speech, report
                if scenario == "consent_revoked":
                    assert any(f["rule_id"] == "CONSENT-002" and f["disposition"] == "BLOCK" for f in report["findings"]), report
                reports[scenario] = {"audit_id": job["audit_id"], "status": verdict, "speech_coverage": speech}
            status, body = request(base, "/v1/demo/run", token, {"count": 1, "seed": 19, "scenario": "replay"})
            assert status == 200 and json.loads(body)["rejected"] == 1, body
        finally:
            stop(process)
        process = start(env, port)
        try:
            for report in reports.values():
                status, body = request(base, "/v1/audits/" + report["audit_id"], token)
                assert status == 200 and json.loads(body)["status"] == report["status"], "report did not survive restart"
        finally:
            stop(process)
        with closing(sqlite3.connect(db_path)) as db:
            jobs = dict(db.execute("SELECT state, count(*) FROM jobs GROUP BY state"))
            count = db.execute("SELECT count(*) FROM reports").fetchone()[0]
            disagreements = db.execute("SELECT count(*) FROM jobs j LEFT JOIN reports r ON r.job_id=j.job_id WHERE (j.state='COMPLETED') != (r.job_id IS NOT NULL)").fetchone()[0]
            foreign_keys = db.execute("PRAGMA foreign_key_check").fetchall()
            replay_count = db.execute("SELECT count(*) FROM replay").fetchone()[0]
            assert jobs == {"COMPLETED": 3} and count == 3 and disagreements == 0 and not foreign_keys and replay_count > 0, "reconciliation failed"
    print(json.dumps({"startup_seconds": round(startup, 3), "total_seconds": round(time.perf_counter() - overall, 3), "scenarios": reports, "completed": 3, "failed": 0, "pending": 0, "replay_rejected": 1, "replay_records": replay_count, "restart_persistence": True, "reconciled": True}, sort_keys=True))


if __name__ == "__main__":
    main()
