"""Local replay tracking interface; durable implementations belong to storage."""

from enum import StrEnum
from threading import RLock
from typing import Protocol


class ReplayDecision(StrEnum):
    NEW = "NEW"
    IDENTICAL = "IDENTICAL"
    CONFLICT = "CONFLICT"


class ReplayStore(Protocol):
    def record(self, tenant: str, issuer: str, key_id: str, nonce: str, digest: str) -> ReplayDecision: ...


class InMemoryReplayStore:
    """Atomic process-local replay ledger; never use as durable protection."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._entries: dict[tuple[str, str, str, str], str] = {}

    def record(self, tenant: str, issuer: str, key_id: str, nonce: str, digest: str) -> ReplayDecision:
        key = (tenant, issuer, key_id, nonce)
        with self._lock:
            previous = self._entries.get(key)
            if previous is None:
                self._entries[key] = digest
                return ReplayDecision.NEW
            return ReplayDecision.IDENTICAL if previous == digest else ReplayDecision.CONFLICT
