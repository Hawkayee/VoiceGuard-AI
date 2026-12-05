"""Persistent audit orchestration; inference runs outside SQLite write transactions."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import replace
from datetime import datetime, timezone

from src.audit.service import AuditReport, AuditService, Coverage, EngineError, _signed_input
from src.audit.coverage import safe_stored_report
from src.errors import ValidationError
from src.invariants.authentication import EvidenceStatus
from src.invariants.engine import evaluate
from src.invariants.replay import InMemoryReplayStore
from src.policies.registry import PolicyRegistry
from src.storage.sqlite_store import SQLiteStore, StorageError


def _decode_report(text: str) -> AuditReport:
    data = json.loads(safe_stored_report(text))
    for key in ("findings", "deterministic_findings", "semantic_findings", "detector_versions"):
        data[key] = tuple(data[key])
    data["policy_coverage"] = tuple(Coverage(item["policy_id"], item["outcome"], tuple(item["event_ids"])) for item in data["policy_coverage"])
    data["engine_errors"] = tuple(EngineError(**item) for item in data["engine_errors"])
    return AuditReport(**data)


class PersistentAuditService:
    """Wrapper for a trusted configured AuditService and an SQLite store.

    The wrapped service's in-memory replay store is intentionally not used;
    authenticated input is staged per run and reconciled in the final commit.
    """

    def __init__(self, service: AuditService, store: SQLiteStore):
        if not isinstance(service, AuditService) or not isinstance(store, SQLiteStore):
            raise ValueError("configured audit service and SQLite store required")
        self.service, self.store = service, store

    def run(self, raw: str | bytes, *, clock: datetime | None = None) -> AuditReport:
        now = datetime.now(timezone.utc) if clock is None else clock
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("timezone-aware clock required")
        history = _signed_input(raw)
        snapshot = self.service._registry.snapshot()
        if history[0].event.tenant_id != snapshot.bundle.tenant_id:
            raise ValidationError("Invalid signed audit submission")
        # Reject unauthenticated inputs before creating jobs or reserving evidence.
        for item in history:
            try:
                verification = self.service._verifier.verify(item.event, item.attestation, clock=now)
            except Exception:
                raise ValidationError("Evidence authentication failed") from None
            if verification.status != EvidenceStatus.AUTHENTICATED or not verification.authorization_scoped:
                raise ValidationError("Evidence authentication failed")
        historical_policy = None
        selector = history[0].event.policy_selector
        if selector is not None and (selector.policy_id, selector.version, selector.content_hash) != (snapshot.bundle.policy_id, snapshot.bundle.version, snapshot.fingerprint):
            historical_policy = self.store.get_policy(history[0].event.tenant_id, selector.policy_id, selector.version)
            if (historical_policy is None or historical_policy.fingerprint != selector.content_hash or
                    historical_policy.bundle.policy_id != snapshot.bundle.policy_id):
                raise ValidationError("Historical policy cannot be verified")
        # A partial signed stream must not reserve a call ID and block its
        # eventual complete submission. Validate history before durable intake.
        staged = AuditService(PolicyRegistry(snapshot), self.service._verifier, InMemoryReplayStore(),
                              self.service._required_sources, self.service._detectors, self.service.metrics,
                              history_policy=historical_policy)
        try:
            preflight = evaluate(snapshot, history, self.service._verifier, clock=now,
                                 replay_store=InMemoryReplayStore(), required_sources=self.service._required_sources,
                                 history_policy=historical_policy)
        except Exception:
            raise StorageError("Audit preflight failed") from None
        if not preflight.complete:
            report = staged.run(raw, clock=now)
            if report.complete:
                raise StorageError("Inconsistent audit preflight")
            return report
        data = json.loads(raw)
        canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")
        input_hash = hashlib.sha256(canonical).hexdigest()
        tenant, call = history[0].event.tenant_id, history[0].event.call_id
        job_id, existing = self.store.begin(tenant, call, input_hash, snapshot)
        if existing is not None:
            return _decode_report(existing)
        owner = uuid.uuid4().hex
        token = self.store.claim(job_id, owner)
        if token == 0:
            raise StorageError("Job retry limit reached")
        try:
            # A private staging ledger has no durable side effects on failure.
            report = staged.run(raw, clock=now)
            if not report.complete:
                error_code = "DETERMINISTIC_ENGINE_FAILURE" if any(e.code == "DETERMINISTIC_ENGINE_FAILURE" for e in report.engine_errors) else "INCOMPLETE_HISTORY"
                self.store.fail(job_id, owner, token, error_code=error_code)
                return report
            report = replace(report, audit_trail_ref=uuid.uuid4().hex)
            self.store.finish(job_id, owner, token, report, history)
            return report
        except Exception as exc:
            try:
                error_code = exc.code if isinstance(exc, StorageError) and exc.code in {"STORAGE_ERROR", "STORAGE_CONFLICT"} else "PROCESSING_FAILED"
                self.store.fail(job_id, owner, token, error_code=error_code)
            except StorageError:
                pass  # Recovery can reclaim an expired lease.
            raise
