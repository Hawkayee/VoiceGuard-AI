"""Tests for the SQLite foundation, independent of audit orchestration."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from src.storage.database import SCHEMA_VERSION, SQLiteDatabase, StorageError


@pytest.fixture
def database_path() -> Path:
    with TemporaryDirectory(prefix="voiceguard-database-") as directory:
        yield Path(directory) / "voiceguard.sqlite3"


@pytest.fixture
def database(database_path: Path) -> SQLiteDatabase:
    return SQLiteDatabase(database_path)


def test_initialization_is_idempotent_and_configures_wal_and_foreign_keys(
    database: SQLiteDatabase, database_path: Path
) -> None:
    reopened = SQLiteDatabase(database_path)

    with reopened.connection() as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {"calls", "policies", "jobs", "reports", "replay"} <= tables
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_primary_unique_and_foreign_key_constraints_are_enforced(
    database: SQLiteDatabase,
) -> None:
    with database.transaction() as connection:
        connection.execute("INSERT INTO calls VALUES (?, ?, ?)", ("tenant-a", "call-a", "input-a"))
        connection.execute(
            "INSERT INTO policies VALUES (?, ?, ?, ?, ?)",
            ("tenant-a", "policy-a", "1", "fingerprint-a", "{}"),
        )

    with database.connection() as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO calls VALUES (?, ?, ?)", ("tenant-a", "call-a", "input-b"))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO policies VALUES (?, ?, ?, ?, ?)",
                ("tenant-a", "policy-b", "1", "fingerprint-a", "{}"),
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO jobs(job_id,tenant_id,call_id,fingerprint,state,max_attempts) VALUES(?,?,?,?,?,?)",
                ("missing-parent", "tenant-a", "unknown-call", "fingerprint-a", "PENDING", 1),
            )


def test_transaction_commits_only_after_its_block_exits(database: SQLiteDatabase) -> None:
    with database.transaction() as connection:
        connection.execute("INSERT INTO calls VALUES (?, ?, ?)", ("tenant-a", "committed", "input-a"))
        assert connection.execute("SELECT count(*) FROM calls").fetchone()[0] == 1

    with database.connection() as connection:
        assert connection.execute("SELECT input_hash FROM calls WHERE call_id='committed'").fetchone()[0] == "input-a"


def test_transaction_rolls_back_when_the_operation_fails(database: SQLiteDatabase) -> None:
    with pytest.raises(RuntimeError, match="injected failure"):
        with database.transaction() as connection:
            connection.execute("INSERT INTO calls VALUES (?, ?, ?)", ("tenant-a", "rolled-back", "input-a"))
            raise RuntimeError("injected failure")

    with database.connection() as connection:
        assert connection.execute("SELECT count(*) FROM calls WHERE call_id='rolled-back'").fetchone()[0] == 0


def test_unknown_schema_version_is_rejected(database_path: Path) -> None:
    connection = sqlite3.connect(database_path)
    try:
        connection.execute("PRAGMA user_version=3")
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(StorageError, match="Unsupported database schema version"):
        SQLiteDatabase(database_path)


def test_version_one_migration_preserves_existing_calls(database_path: Path) -> None:
    from src.storage.database import SCHEMA_STATEMENTS

    connection = sqlite3.connect(database_path)
    try:
        for statement in SCHEMA_STATEMENTS:
            connection.execute(statement)
        connection.execute("INSERT INTO calls VALUES ('tenant', 'call', 'hash')")
        connection.execute("PRAGMA user_version=1")
        connection.commit()
    finally:
        connection.close()
    migrated = SQLiteDatabase(database_path)
    with migrated.connection() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 2
        assert connection.execute("SELECT input_hash FROM calls").fetchone()[0] == "hash"
        assert connection.execute("SELECT count(*) FROM job_inputs").fetchone()[0] == 0
