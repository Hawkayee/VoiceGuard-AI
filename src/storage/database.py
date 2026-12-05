"""SQLite connection, transaction, and schema foundation for local storage.

This module deliberately owns only database mechanics.  Audit orchestration,
job leasing, replay verification, and report persistence remain in their
respective storage services.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from src.errors import ProcessingError


SCHEMA_VERSION = 2


class StorageError(ProcessingError):
    """Raised when SQLite cannot safely complete a storage operation."""

    code = "STORAGE_ERROR"


# A migration is a sequence rather than a script so every statement is explicit
# and a failed initialization is rolled back as one SQLite transaction.
SCHEMA_STATEMENTS: tuple[str, ...] = (
    "CREATE TABLE calls (tenant_id TEXT NOT NULL, call_id TEXT NOT NULL, input_hash TEXT NOT NULL, PRIMARY KEY(tenant_id,call_id))",
    "CREATE TABLE policies (tenant_id TEXT NOT NULL, policy_id TEXT NOT NULL, version TEXT NOT NULL, fingerprint TEXT NOT NULL, canonical_json TEXT NOT NULL, PRIMARY KEY(tenant_id,policy_id,version), UNIQUE(tenant_id,fingerprint))",
    "CREATE TABLE jobs (job_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, call_id TEXT NOT NULL, fingerprint TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('PENDING','PROCESSING','COMPLETED','FAILED','RETRY_PENDING')), attempt INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL, lease_token INTEGER NOT NULL DEFAULT 0, lease_until REAL, owner TEXT, last_error_code TEXT, UNIQUE(tenant_id,call_id,fingerprint), UNIQUE(job_id,tenant_id,call_id,fingerprint), FOREIGN KEY(tenant_id,call_id) REFERENCES calls(tenant_id,call_id), FOREIGN KEY(tenant_id,fingerprint) REFERENCES policies(tenant_id,fingerprint))",
    "CREATE TABLE reports (audit_id TEXT PRIMARY KEY, job_id TEXT NOT NULL UNIQUE, tenant_id TEXT NOT NULL, call_id TEXT NOT NULL, fingerprint TEXT NOT NULL, verdict TEXT NOT NULL CHECK(verdict IN ('COMPLIANT','VIOLATION','REVIEW_REQUIRED')), report_json TEXT NOT NULL, UNIQUE(tenant_id,call_id,fingerprint), UNIQUE(tenant_id,audit_id), UNIQUE(audit_id,tenant_id,call_id), FOREIGN KEY(job_id,tenant_id,call_id,fingerprint) REFERENCES jobs(job_id,tenant_id,call_id,fingerprint), FOREIGN KEY(tenant_id,call_id) REFERENCES calls(tenant_id,call_id), FOREIGN KEY(tenant_id,fingerprint) REFERENCES policies(tenant_id,fingerprint))",
    "CREATE TABLE event_refs (tenant_id TEXT NOT NULL, source_id TEXT NOT NULL, event_id TEXT NOT NULL, call_id TEXT NOT NULL, sequence INTEGER NOT NULL, fingerprint TEXT NOT NULL, PRIMARY KEY(tenant_id,source_id,event_id), UNIQUE(tenant_id,call_id,sequence), UNIQUE(tenant_id,call_id,event_id), FOREIGN KEY(tenant_id,call_id) REFERENCES calls(tenant_id,call_id))",
    "CREATE TABLE replay (tenant_id TEXT NOT NULL, issuer TEXT NOT NULL, key_id TEXT NOT NULL, nonce TEXT NOT NULL, digest TEXT NOT NULL, call_id TEXT NOT NULL, event_id TEXT NOT NULL, subject TEXT NOT NULL, PRIMARY KEY(tenant_id,issuer,key_id,nonce), FOREIGN KEY(tenant_id,call_id,event_id) REFERENCES event_refs(tenant_id,call_id,event_id))",
    "CREATE TABLE findings (audit_id TEXT NOT NULL, ordinal INTEGER NOT NULL, tenant_id TEXT NOT NULL, call_id TEXT NOT NULL, rule_id TEXT NOT NULL, event_id TEXT NOT NULL, disposition TEXT NOT NULL, data_json TEXT NOT NULL, PRIMARY KEY(audit_id,ordinal), UNIQUE(audit_id,ordinal,tenant_id,call_id), FOREIGN KEY(audit_id,tenant_id,call_id) REFERENCES reports(audit_id,tenant_id,call_id), FOREIGN KEY(tenant_id,call_id,event_id) REFERENCES event_refs(tenant_id,call_id,event_id))",
    "CREATE TABLE evidence_refs (audit_id TEXT NOT NULL, finding_ordinal INTEGER NOT NULL, tenant_id TEXT NOT NULL, call_id TEXT NOT NULL, event_id TEXT NOT NULL, PRIMARY KEY(audit_id,finding_ordinal,event_id), FOREIGN KEY(audit_id,finding_ordinal,tenant_id,call_id) REFERENCES findings(audit_id,ordinal,tenant_id,call_id), FOREIGN KEY(tenant_id,call_id,event_id) REFERENCES event_refs(tenant_id,call_id,event_id))",
    "CREATE TABLE reviews (review_id TEXT PRIMARY KEY, audit_id TEXT NOT NULL, tenant_id TEXT NOT NULL, reviewer TEXT NOT NULL, decision TEXT NOT NULL, created_at TEXT NOT NULL, FOREIGN KEY(tenant_id,audit_id) REFERENCES reports(tenant_id,audit_id))",
    "CREATE TABLE audit_entries (entry_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, call_id TEXT NOT NULL, sequence INTEGER NOT NULL, kind TEXT NOT NULL, reference TEXT NOT NULL, created_at TEXT NOT NULL, previous_hash TEXT NOT NULL, entry_hash TEXT NOT NULL, UNIQUE(tenant_id,call_id,sequence), FOREIGN KEY(tenant_id,call_id) REFERENCES calls(tenant_id,call_id))",
    "CREATE INDEX idx_jobs_state ON jobs(state,lease_until)",
    "CREATE INDEX idx_reports_tenant ON reports(tenant_id,call_id)",
    "CREATE INDEX idx_findings_rule ON findings(rule_id,disposition)",
    "CREATE TRIGGER audit_entries_no_update BEFORE UPDATE ON audit_entries BEGIN SELECT RAISE(ABORT, 'append only'); END",
    "CREATE TRIGGER audit_entries_no_delete BEFORE DELETE ON audit_entries BEGIN SELECT RAISE(ABORT, 'append only'); END",
    "CREATE TRIGGER policy_no_update BEFORE UPDATE ON policies BEGIN SELECT RAISE(ABORT, 'immutable policy'); END",
    "CREATE TRIGGER policy_no_delete BEFORE DELETE ON policies BEGIN SELECT RAISE(ABORT, 'immutable policy'); END",
    "CREATE TRIGGER report_no_update BEFORE UPDATE ON reports BEGIN SELECT RAISE(ABORT, 'immutable report'); END",
    "CREATE TRIGGER report_no_delete BEFORE DELETE ON reports BEGIN SELECT RAISE(ABORT, 'immutable report'); END",
    "CREATE TRIGGER finding_no_update BEFORE UPDATE ON findings BEGIN SELECT RAISE(ABORT, 'immutable finding'); END",
    "CREATE TRIGGER finding_no_delete BEFORE DELETE ON findings BEGIN SELECT RAISE(ABORT, 'immutable finding'); END",
    "CREATE TRIGGER evidence_no_update BEFORE UPDATE ON evidence_refs BEGIN SELECT RAISE(ABORT, 'immutable evidence'); END",
    "CREATE TRIGGER evidence_no_delete BEFORE DELETE ON evidence_refs BEGIN SELECT RAISE(ABORT, 'immutable evidence'); END",
    "CREATE TRIGGER review_no_update BEFORE UPDATE ON reviews BEGIN SELECT RAISE(ABORT, 'immutable review'); END",
    "CREATE TRIGGER review_no_delete BEFORE DELETE ON reviews BEGIN SELECT RAISE(ABORT, 'immutable review'); END",
    "CREATE TRIGGER replay_no_update BEFORE UPDATE ON replay BEGIN SELECT RAISE(ABORT, 'immutable replay'); END",
    "CREATE TRIGGER replay_no_delete BEFORE DELETE ON replay BEGIN SELECT RAISE(ABORT, 'immutable replay'); END",
    "CREATE TRIGGER event_no_update BEFORE UPDATE ON event_refs BEGIN SELECT RAISE(ABORT, 'immutable event'); END",
    "CREATE TRIGGER event_no_delete BEFORE DELETE ON event_refs BEGIN SELECT RAISE(ABORT, 'immutable event'); END",
    "CREATE TRIGGER call_no_update BEFORE UPDATE ON calls BEGIN SELECT RAISE(ABORT, 'immutable call'); END",
    "CREATE TRIGGER call_no_delete BEFORE DELETE ON calls BEGIN SELECT RAISE(ABORT, 'immutable call'); END",
)


class SQLiteDatabase:
    """Own a short-lived file-backed SQLite connection per operation.

    SQLite foreign-key enforcement is connection-local, so it is configured on
    every new connection.  WAL is configured at initialization and persists in
    the database file.  Write operations use ``BEGIN IMMEDIATE`` to either
    reserve the sole writer promptly or fail after the bounded busy timeout.
    """

    def __init__(self, path: str | Path, *, busy_timeout_ms: int = 3000):
        if type(busy_timeout_ms) is not int or not 0 <= busy_timeout_ms <= 30000:
            raise ValueError("busy timeout out of range")
        if str(path) == ":memory:":
            raise ValueError("persistent file-backed SQLite database required")
        self.path = str(path)
        self.timeout = busy_timeout_ms
        self.initialize()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Yield a configured connection and always close it afterwards."""
        connection: sqlite3.Connection | None = None
        try:
            connection = sqlite3.connect(self.path, timeout=self.timeout / 1000, isolation_level=None)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute(f"PRAGMA busy_timeout={self.timeout}")
            yield connection
        except sqlite3.Error as exc:
            raise StorageError("SQLite operation failed") from exc
        finally:
            if connection is not None:
                connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Execute a short all-or-nothing write transaction."""
        with self.connection() as database:
            database.execute("BEGIN IMMEDIATE")
            try:
                yield database
                database.execute("COMMIT")
            except BaseException:
                if database.in_transaction:
                    database.execute("ROLLBACK")
                raise

    def initialize(self) -> None:
        """Enable WAL and atomically create schema version one when needed."""
        with self.connection() as database:
            journal_mode = database.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if str(journal_mode).lower() != "wal":
                raise StorageError("SQLite WAL mode is unavailable")

        with self.transaction() as database:
            version = database.execute("PRAGMA user_version").fetchone()[0]
            if version not in {0, 1, SCHEMA_VERSION}:
                raise StorageError("Unsupported database schema version")
            if version == 0:
                for statement in SCHEMA_STATEMENTS:
                    database.execute(statement)
                database.execute("PRAGMA user_version=1")
                version = 1
            if version == 1:
                database.execute("CREATE TABLE job_inputs (job_id TEXT NOT NULL PRIMARY KEY REFERENCES jobs(job_id), envelope TEXT NOT NULL, evaluation_clock TEXT, accepted_at REAL NOT NULL, available_at REAL NOT NULL, finished_at REAL, processing_seconds REAL NOT NULL DEFAULT 0)")
                database.execute("CREATE INDEX idx_job_inputs_available ON job_inputs(available_at,job_id)")
                database.execute("PRAGMA user_version=2")
