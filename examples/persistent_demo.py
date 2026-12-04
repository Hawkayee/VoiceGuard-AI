"""Synthetic persistence demonstration; no real call data or credentials."""

from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.audit_demo import BASE, demo_service, make_envelope
from src.storage.persistent_audit import PersistentAuditService
from src.storage.sqlite_store import ConflictError, SQLiteStore


def main():
    with TemporaryDirectory(prefix="voiceguard-demo-") as directory:
        path = Path(directory) / "audit.sqlite3"
        first = PersistentAuditService(demo_service(), SQLiteStore(path))
        report = first.run(make_envelope("passing"), clock=BASE + timedelta(hours=1))
        reopened = PersistentAuditService(demo_service(), SQLiteStore(path))
        stored = reopened.store.get_report_json("tenant_demo", report.audit_id)
        duplicate = reopened.run(make_envelope("passing"), clock=BASE + timedelta(hours=1))
        print(f"persisted verdict: {report.status}; trail reference present: {report.audit_trail_ref is not None}")
        print(f"reopened report matches: {stored == report.to_json()}; duplicate audit ID matches: {duplicate.audit_id == report.audit_id}")
        try:
            reopened.run(make_envelope("suspicious"), clock=BASE + timedelta(hours=1))
        except ConflictError:
            print("reused event identity or nonce rejected after reopen: True")
        else:
            print("reused event identity or nonce rejected after reopen: False")


if __name__ == "__main__":
    main()
