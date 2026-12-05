"""Start an actual loopback server and exercise it with synthetic signed calls."""
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from examples.audit_demo import _sign, attach_speech_capture, make_envelope
from src.invariants.engine import completion_digest
from src.models.contracts import CallAuditEvent


def synthetic(scenario, suffix):
    data = json.loads(make_envelope(scenario, call_id=f"api_{suffix}"))
    items = []
    for event in data["submission"]["events"]:
        event["event_id"] = f"api_{suffix}_{event['sequence']}"
        if event["event_type"] == "call_ended":
            event["payload"]["completion"]["events_sha256"] = completion_digest(tuple(items))
        signed = _sign(CallAuditEvent.model_validate(event))
        items.append(attach_speech_capture(signed, tuple(items)) if event["event_type"] == "call_ended" else signed)
    data["submission"]["events"] = [item.event.model_dump(mode="json") for item in items]
    data["attestations"] = [item.attestation.model_dump(mode="json") for item in items]
    return json.dumps(data)


def main():
    token = secrets.token_urlsafe(32)
    credential = {"token": token, "tenant": "tenant_demo", "principal": "demo_admin", "role": "admin"}
    with TemporaryDirectory(prefix="voiceguard-api-demo-") as directory:
        config = os.environ.copy()
        config.update({"VOICEGUARD_ENVIRONMENT": "development", "VOICEGUARD_API_CREDENTIALS": json.dumps([credential]), "VOICEGUARD_DB_PATH": str(Path(directory) / "demo.sqlite3")})
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        process = subprocess.Popen([sys.executable, "-m", "uvicorn", "examples.api_server:create_local_app", "--factory", "--host", "127.0.0.1", "--port", str(port), "--no-access-log"], env=config, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=3, trust_env=False, headers={"Authorization": "Bearer " + token}) as client:
                deadline = time.monotonic() + 20
                while True:
                    try:
                        health = client.get("/health/ready")
                        if health.status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    if process.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError("API did not start")
                    time.sleep(.1)
                print("health:", health.status_code, health.json()["status"])
                print("swagger:", client.get("/docs").status_code)
                for scenario in ("passing", "violation", "suspicious"):
                    raw = synthetic(scenario, scenario)
                    response = client.post("/v1/calls", content=raw, headers={"Content-Type": "application/json"})
                    response.raise_for_status()
                    job = response.json()["job_id"]
                    while time.monotonic() < deadline:
                        result = client.get(f"/v1/jobs/{job}").json()
                        if result["state"] in ("COMPLETED", "FAILED"):
                            break
                        time.sleep(.05)
                    if result["state"] != "COMPLETED":
                        raise RuntimeError("Demo audit did not complete")
                    report = client.get("/v1/audits/" + result["audit_id"])
                    report.raise_for_status()
                    print(f"{scenario}: submit={response.status_code} job={result['state']} verdict={report.json()['status']}")
                    if scenario == "passing":
                        duplicate = client.post("/v1/calls", content=raw, headers={"Content-Type": "application/json"})
                        print("duplicate:", duplicate.status_code, "same_job=", duplicate.json()["job_id"] == job)
                print("violations:", len(client.get("/v1/violations").json()["items"]))
                print("review_queue:", len(client.get("/v1/review-queue").json()["items"]))
                print("unauthorized:", httpx.get(f"http://127.0.0.1:{port}/metrics", timeout=3, trust_env=False).status_code)
                print("metrics:", json.dumps(client.get("/metrics").json()["persistent"], sort_keys=True))
        finally:
            process.terminate()
            process.wait(timeout=15)


if __name__ == "__main__":
    main()
