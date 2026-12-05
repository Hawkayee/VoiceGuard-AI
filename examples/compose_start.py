"""Start the local container with a fresh terminal-only session credential."""
import json
import os
import secrets
import subprocess


def main():
    token = secrets.token_urlsafe(32)
    env = os.environ.copy()
    env["VOICEGUARD_API_CREDENTIALS"] = json.dumps([{"token": token, "tenant": "tenant_demo", "principal": "local_admin", "role": "admin"}])
    print("Dashboard: http://127.0.0.1:" + env.get("VOICEGUARD_PORT", "8000") + "/", flush=True)
    print("Local session credential:", token, flush=True)
    print("Keep this terminal private; press Ctrl+C to stop.", flush=True)
    subprocess.run(["docker", "compose", "up", "--build"], env=env, check=True)


if __name__ == "__main__":
    main()
