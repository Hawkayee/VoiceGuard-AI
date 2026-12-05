"""Fail-closed orchestration; trusted dependencies are supplied by application wiring."""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from threading import Lock
from typing import Mapping

from src.decisions.aggregate import Decision, Disposition, Finding, aggregate
from src.errors import ConfigurationError, ValidationError
from src.invariants.authentication import Attestation, HmacEvidenceVerifier
from src.invariants.engine import Evaluation, PolicyFinding, SignedEvent, evaluate
from src.invariants.replay import ReplayStore
from src.models.contracts import (MAX_JSON_BYTES, ConsentAssertionPayload, ConsentEvent,
    FinancialAuthorizationEvent, IdentityVerificationEvent, PolicyEvidenceEvent, StructuredPayload,
    _unique_object, parse_submission)
from src.policies.registry import PolicyRegistry
from src.semantic.hybrid import evaluate_hybrid


@dataclass(frozen=True, slots=True)
class Coverage:
    policy_id: str
    outcome: str
    event_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class EngineError:
    code: str
    engine: str
    retryable: bool = False


@dataclass(frozen=True, slots=True)
class AuditReport:
    schema_version: str
    audit_id: str
    tenant_id: str
    call_id: str
    status: str
    policy_id: str
    policy_version: str
    policy_fingerprint: str
    complete: bool
    is_terminal: bool
    findings: tuple[dict, ...]
    deterministic_findings: tuple[dict, ...]
    semantic_findings: tuple[dict, ...]
    detector_versions: tuple[str, ...]
    audit_trail_ref: str | None
    policy_coverage: tuple[Coverage, ...]
    engine_errors: tuple[EngineError, ...]
    started_at: str
    finished_at: str
    stage_duration_ms: dict[str, float]
    history_policy_id: str | None = None
    history_policy_version: str | None = None
    history_policy_fingerprint: str | None = None
    speech_coverage: str = "UNVERIFIED"

    def to_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, separators=(",", ":"), allow_nan=False)


class AuditMetrics:
    def __init__(self) -> None:
        self._lock = Lock()
        self._total = 0
        self._completed = 0
        self._reports = 0
        self._rejected = 0
        self._verdicts: dict[str, int] = {}
        self._failures = 0
        self._coverage: dict[str, int] = {}
        self._stage_ms: dict[str, float] = {}

    def attempt(self) -> None:
        with self._lock:
            self._total += 1

    def reject(self) -> None:
        with self._lock:
            self._rejected += 1

    def record(self, report: AuditReport) -> None:
        with self._lock:
            self._reports += 1
            self._completed += int(report.complete and not report.engine_errors)
            self._verdicts[report.status] = self._verdicts.get(report.status, 0) + 1
            self._failures += len(report.engine_errors)
            for check in report.policy_coverage:
                self._coverage[check.outcome] = self._coverage.get(check.outcome, 0) + 1
            for name, value in report.stage_duration_ms.items():
                self._stage_ms[name] = self._stage_ms.get(name, 0.0) + value

    def snapshot(self) -> dict:
        with self._lock:
            return {"total": self._total, "reports": self._reports, "completed": self._completed, "rejected": self._rejected, "verdicts": dict(self._verdicts),
                    "engine_failures": self._failures, "coverage": dict(self._coverage),
                    "stage_ms_total": dict(self._stage_ms), "review_rate": self._verdicts.get("REVIEW_REQUIRED", 0) / self._reports if self._reports else None}


def _signed_input(raw: str | bytes) -> tuple[SignedEvent, ...]:
    try:
        data = raw.encode("utf-8") if isinstance(raw, str) else raw
        if not isinstance(data, bytes) or len(data) > MAX_JSON_BYTES:
            raise ValueError("invalid envelope")
        obj = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object,
                         parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid number")))
        if not isinstance(obj, dict) or set(obj) != {"submission", "attestations"} or not isinstance(obj["attestations"], list):
            raise ValueError("invalid envelope")
        submission = parse_submission(json.dumps(obj["submission"], ensure_ascii=True))
        if len(obj["attestations"]) > len(submission.events):
            raise ValueError("too many attestations")
        if len({e.call_id for e in submission.events}) != 1 or len({e.event_id for e in submission.events}) != len(submission.events):
            raise ValueError("one call with unique event IDs required")
        attestations = [Attestation.model_validate(a) for a in obj["attestations"]]
        by_event = {a.event_id: a for a in attestations}
        if len(by_event) != len(attestations) or not set(by_event) <= {e.event_id for e in submission.events}:
            raise ValueError("invalid attestation references")
        return tuple(SignedEvent(event, by_event.get(event.event_id)) for event in submission.events)
    except (ValueError, TypeError, UnicodeError, RecursionError, ValidationError):
        raise ValidationError("Invalid signed audit submission") from None


class AuditService:
    def __init__(self, registry: PolicyRegistry, verifier: HmacEvidenceVerifier, replay_store: ReplayStore,
                 required_sources: frozenset[str], detectors: Mapping[str, object], metrics: AuditMetrics | None = None, *, history_policy=None):
        if not isinstance(registry, PolicyRegistry) or type(verifier) is not HmacEvidenceVerifier or not verifier.has_scoped_authorization:
            raise ConfigurationError("Scoped audit configuration required")
        if not isinstance(required_sources, frozenset) or not required_sources or any(not isinstance(s, str) or not s for s in required_sources):
            raise ConfigurationError("Trusted expected sources required")
        if replay_store is None or not callable(getattr(replay_store, "record", None)) or not isinstance(detectors, Mapping):
            raise ConfigurationError("Replay store and detector registry required")
        self._registry, self._verifier, self._replay_store = registry, verifier, replay_store
        self._required_sources, self._detectors = required_sources, dict(detectors)
        self._history_policy = history_policy
        self.metrics = metrics or AuditMetrics()

    def run(self, raw: str | bytes, *, clock: datetime | None = None) -> AuditReport:
        started = datetime.now(timezone.utc)
        total_start = time.perf_counter()
        now = clock if clock is not None else started
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise ConfigurationError("Timezone-aware evaluation clock required")
        durations: dict[str, float] = {}
        t = time.perf_counter()
        self.metrics.attempt()
        try:
            history = _signed_input(raw)
        except ValidationError:
            self.metrics.reject()
            raise
        durations["intake"] = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        snapshot = self._registry.snapshot()
        if history[0].event.tenant_id != snapshot.bundle.tenant_id:
            self.metrics.reject()
            raise ValidationError("Invalid signed audit submission")
        durations["policy_snapshot"] = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        errors: list[str] = []
        base: Evaluation | None = None
        result: Evaluation | None = None
        try:
            base = evaluate(snapshot, history, self._verifier, clock=now, replay_store=self._replay_store, required_sources=self._required_sources, history_policy=self._history_policy)
        except Exception:
            errors.append("DETERMINISTIC_ENGINE_FAILURE")
        durations["deterministic"] = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        if base is not None:
            semantic_needed = any(e.event.event_type == "transcript_final" for e in history) and any(r.definition.kind == "semantic_candidate" and r.definition.enabled for r in snapshot.rules)
            if semantic_needed and base.complete:
                try:
                    result = evaluate_hybrid(snapshot, history, self._verifier, clock=now, replay_store=self._replay_store,
                                             required_sources=self._required_sources, detectors=self._detectors, history_policy=self._history_policy)
                    if result.policy_fingerprint != base.policy_fingerprint:
                        raise ValueError("inconsistent snapshot")
                except Exception:
                    errors.append("SEMANTIC_ENGINE_FAILURE")
            else:
                result = base
        durations["semantic"] = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        # Never discard a confirmed deterministic BLOCK if the second stage fails.
        all_findings = list((result or base).findings) if (result or base) else []
        if base is not None and result is not None:
            for finding in base.findings:
                if finding.disposition == Disposition.BLOCK and finding not in all_findings:
                    all_findings.append(finding)
        speech_required = any(rule.definition.kind == "semantic_candidate" and
                              "transcript_final" in rule.definition.event_triggers for rule in snapshot.rules)
        speech_coverage = "NOT_REQUIRED"
        if speech_required:
            speech_coverage = "UNVERIFIED"
            if base is not None and base.complete and history[-1].event.event_type == "call_ended":
                try:
                    speech_coverage = self._verifier.verify_speech_capture(
                        history[-1].event, history[-1].attestation, history[-1].event.payload.completion,
                        transcript_count=sum(item.event.event_type == "transcript_final" for item in history), clock=now)
                except Exception:
                    speech_coverage = "UNVERIFIED"
            if speech_coverage not in {"VERIFIED_NO_SPEECH", "VERIFIED_TRANSCRIPT"}:
                all_findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version,
                    "SYSTEM-SPEECH-COVERAGE", history[-1].event.event_id, (), "SPEECH_COVERAGE_UNVERIFIED",
                    Disposition.REVIEW, "high", "Speech capture completeness is not independently established.",
                    error_code="SPEECH_COVERAGE_UNVERIFIED"))
        relevant = {"identity_verification", "consent_granted", "consent_revoked", "financial_authorization", "policy_evidence"}
        coverage = []
        ranks = {"NOT_APPLICABLE": 0, "PASS": 1, "UNKNOWN": 2, "REVIEW": 3, "ERROR": 4, "BLOCK": 5}
        for rule in snapshot.rules:
            d = rule.definition
            applicable_events = []
            for item in history:
                event = item.event
                payload = event.payload.action if isinstance(event.payload, (StructuredPayload, ConsentAssertionPayload)) else None
                if event.event_type in d.event_triggers and (d.kind == "semantic_candidate" or getattr(payload, "kind", None) not in relevant):
                    applicable_events.append(event.event_id)
            rule_findings = [f for f in all_findings if f.rule_id == d.id]
            if base is None or not base.complete:
                outcome = "UNKNOWN"
            elif not d.enabled:
                outcome = "UNKNOWN"
            elif not applicable_events:
                outcome = ("UNKNOWN" if d.kind == "semantic_candidate" and
                           "transcript_final" in d.event_triggers and
                           speech_coverage not in {"VERIFIED_NO_SPEECH", "VERIFIED_TRANSCRIPT"}
                           else "NOT_APPLICABLE")
            elif d.kind == "semantic_candidate":
                if "SEMANTIC_ENGINE_FAILURE" in errors or any(f.disposition == Disposition.ERROR for f in rule_findings):
                    outcome = "ERROR"
                elif any(f.finding_type == "SEMANTIC_CANDIDATE" for f in rule_findings):
                    outcome = "REVIEW"
                else:
                    outcome = "UNKNOWN"
            else:
                entries = [c for c in base.checks if c.rule_id == d.id]
                known = {c.event_id: c.outcome for c in entries}
                values = [known.get(event_id, "UNKNOWN") for event_id in applicable_events]
                if len(entries) != len(known):
                    errors.append("POLICY_COVERAGE_DUPLICATE")
                    values.append("ERROR")
                values.extend("BLOCK" if f.disposition == Disposition.BLOCK else "ERROR" if f.disposition == Disposition.ERROR else "REVIEW" for f in rule_findings)
                outcome = max(values, key=lambda x: ranks[x])
            # A BLOCK is preserved even when a different stage lacks coverage.
            if any(f.disposition == Disposition.BLOCK for f in rule_findings):
                outcome = "BLOCK"
            coverage.append(Coverage(d.id, outcome, tuple(applicable_events)))
        # The deterministic engine conservatively marks all semantic rules unavailable;
        # remove only those proven not applicable to an authenticated complete history.
        inactive = {c.policy_id for c in coverage if c.outcome == "NOT_APPLICABLE"}
        all_findings = [f for f in all_findings if not (f.finding_type == "SEMANTIC_UNAVAILABLE" and f.rule_id in inactive)]
        dispositions = [Finding(f.rule_id, f.disposition, f.evidence_event_ids) for f in all_findings]
        for c in coverage:
            mapping = {"BLOCK": Disposition.BLOCK, "ERROR": Disposition.ERROR, "REVIEW": Disposition.REVIEW, "UNKNOWN": Disposition.REVIEW}
            if c.outcome in mapping:
                dispositions.append(Finding(c.policy_id, mapping[c.outcome]))
        if errors:
            dispositions.append(Finding("SYSTEM-ERROR", Disposition.ERROR))
        status = aggregate(dispositions, checks_complete=bool(base and base.complete), evidence_complete=bool(base and base.complete))
        durations["aggregation"] = (time.perf_counter() - t) * 1000
        safe_findings = tuple({"policy_id": f.policy_id, "policy_version": f.policy_version, "rule_id": f.rule_id,
            "event_id": f.event_id, "evidence_event_ids": f.evidence_event_ids, "finding_type": f.finding_type,
            "disposition": f.disposition.value, "severity": f.severity, "explanation": f.explanation,
            "detector_id": f.detector_id, "error_code": f.error_code, "start_offset": f.start_offset,
            "end_offset": f.end_offset, "detector_score": f.detector_score, "detector_artifact_hash": f.detector_artifact_hash,
            "detector_threshold": f.detector_threshold, "semantic_context": f.semantic_context} for f in all_findings)
        errors.extend(sorted({f.error_code for f in all_findings if f.disposition == Disposition.ERROR and f.error_code}))
        error_metadata = tuple(EngineError(code, "semantic" if code.startswith("SEMANTIC") else "deterministic") for code in dict.fromkeys(errors))
        durations["total"] = (time.perf_counter() - total_start) * 1000
        semantic_findings = tuple(f for f in safe_findings if f["finding_type"].startswith("SEMANTIC_"))
        deterministic_findings = tuple(f for f in safe_findings if not f["finding_type"].startswith("SEMANTIC_"))
        detector_versions = tuple(sorted({f["detector_id"] for f in semantic_findings if f["finding_type"] in {"SEMANTIC_CANDIDATE", "SEMANTIC_COVERAGE_UNKNOWN"}}))
        report = AuditReport("UnifiedAuditReport.v1", uuid.uuid4().hex, history[0].event.tenant_id, history[0].event.call_id,
            status.value, snapshot.bundle.policy_id, snapshot.bundle.version, snapshot.fingerprint, bool(base and base.complete),
            bool(base and base.complete), safe_findings, deterministic_findings, semantic_findings, detector_versions, None,
            tuple(coverage), error_metadata, started.isoformat(), datetime.now(timezone.utc).isoformat(), durations,
            self._history_policy.bundle.policy_id if self._history_policy else snapshot.bundle.policy_id,
            self._history_policy.bundle.version if self._history_policy else snapshot.bundle.version,
            self._history_policy.fingerprint if self._history_policy else snapshot.fingerprint, speech_coverage)
        self.metrics.record(report)
        return report
