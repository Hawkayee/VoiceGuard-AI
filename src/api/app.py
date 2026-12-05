"""Tenant-scoped local REST adapter for the existing durable audit service."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import math
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable
from pydantic import BaseModel, ConfigDict, Field

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.audit.service import AuditService, _signed_input
from src.audit.coverage import safe_stored_report
from src.errors import ValidationError
from src.logging_config import configure_logging
from src.models.contracts import MAX_JSON_BYTES, _unique_object
from src.settings import Settings
from src.storage.sqlite_store import BackpressureError, ConflictError, SQLiteStore, StorageError
from src.workers.pool import WorkerPool


@dataclass(frozen=True)
class Credential:
    token: str = field(repr=False)
    tenant: str
    principal: str
    role: str

    def __post_init__(self):
        if (not isinstance(self.token, str) or len(self.token) < 32 or len(self.token) > 512
                or not self.token.isascii() or not re.fullmatch(r"[A-Za-z0-9._~-]+", self.token)
                or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", self.tenant)
                or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", self.principal)
                or self.role not in {"ingest", "reviewer", "admin"}):
            raise ValueError("Invalid credential configuration")


class DemoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    count: int = Field(ge=1, le=20)
    seed: int = Field(ge=0, le=1_000_000_000)
    profile: str = Field(default="mixed-daily", max_length=40)
    scenario: str | None = Field(default=None, max_length=40)


def _safe_report(raw: str, reference) -> dict:
    report = json.loads(safe_stored_report(raw))
    keys = ("schema_version", "audit_id", "tenant_id", "call_id", "status", "policy_id", "policy_version",
            "policy_fingerprint", "complete", "is_terminal", "started_at", "finished_at", "audit_trail_ref", "speech_coverage")
    result = {key: report.get(key) for key in keys}
    tenant, call = report["tenant_id"], report["call_id"]
    result["call_id"] = reference("call", tenant, call)
    allowed = ("rule_id", "event_id", "evidence_event_ids", "finding_type", "disposition", "severity", "error_code")
    result["findings"] = [{key: f.get(key) for key in allowed} for f in report.get("findings", [])]
    for finding in result["findings"]:
        if finding["event_id"] is not None:
            finding["event_id"] = reference("event", tenant, call, finding["event_id"])
        if finding["evidence_event_ids"] is not None:
            finding["evidence_event_ids"] = [reference("event", tenant, call, event) for event in finding["evidence_event_ids"]]
    result["policy_coverage"] = [{**coverage, "event_ids": [reference("event", tenant, call, event) for event in coverage.get("event_ids", [])]} for coverage in report.get("policy_coverage", [])]
    result["engine_errors"] = report.get("engine_errors", [])
    return result


async def _bounded_body(request: Request, limit: int) -> bytes:
    length = request.headers.get("content-length")
    if length:
        try:
            size = int(length)
            if size < 0:
                raise ValueError
        except ValueError:
            raise HTTPException(400, "Invalid Content-Length") from None
        if size > limit:
            raise HTTPException(413, "Request too large")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise HTTPException(413, "Request too large")
        data.extend(chunk)
    return bytes(data)


def _parse_json(raw: bytes):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (UnicodeError, ValueError, RecursionError):
        raise HTTPException(400, "Invalid JSON") from None


def create_app(*, service: AuditService, store: SQLiteStore, credentials: tuple[Credential, ...],
               settings: Settings | None = None, workers: int = 2, capacity: int = 100,
               max_batch: int = 10, clock: Callable[[], datetime] | None = None,
               demo_mode: bool = False) -> FastAPI:
    """Build a local-only prototype. Clock injection is exclusively for synthetic tests."""
    settings = settings or Settings.from_env()
    if settings.environment == "production":
        raise ValueError("Production deployment is not supported")
    if not credentials or len(credentials) > 100 or any(not isinstance(c, Credential) for c in credentials):
        raise ValueError("Externally configured credentials required")
    if len({c.token for c in credentials}) != len(credentials):
        raise ValueError("Duplicate credential token")
    if type(max_batch) is not int or not 1 <= max_batch <= 100:
        raise ValueError("Invalid batch limit")
    if clock is not None and settings.environment != "test":
        raise ValueError("Injected clock is allowed only in tests")
    if type(demo_mode) is not bool:
        raise ValueError("Invalid demo mode")
    configure_logging(settings)
    logger = logging.getLogger("voiceguard.api")
    pool = WorkerPool(service, store, workers=workers, capacity=capacity)
    reference_key = secrets.token_bytes(32)

    def reference(kind: str, *components: str) -> str:
        data = json.dumps([kind, *components], ensure_ascii=True, separators=(",", ":")).encode("utf-8")
        return "ref_" + hmac.new(reference_key, data, hashlib.sha256).hexdigest()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        pool.start()
        app.state.ready = True
        logger.info("API started")
        try:
            yield
        finally:
            app.state.ready = False
            await run_in_threadpool(pool.shutdown)
            logger.info("API stopped")

    app = FastAPI(title="VoiceGuard Local API", version="0.1.0", lifespan=lifespan)
    app.state.pool, app.state.store, app.state.ready = pool, store, False

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        return JSONResponse(status_code=exc.status_code, content={"error": "REQUEST_REJECTED"}, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def request_error(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"error": "INVALID_REQUEST"})

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        logger.error("Unexpected API error")
        return JSONResponse(status_code=500, content={"error": "INTERNAL_ERROR"})

    @app.exception_handler(StorageError)
    async def storage_error(request: Request, exc: StorageError):
        status = 429 if isinstance(exc, BackpressureError) else 409 if isinstance(exc, ConflictError) else 503
        return JSONResponse(status_code=status, content={"error": exc.code}, headers={"Retry-After": "1"} if status in {429, 503} else None)

    @app.exception_handler(ValidationError)
    async def validation_error(request: Request, exc: ValidationError):
        return JSONResponse(status_code=422, content={"error": "INVALID_SUBMISSION"})

    bearer = HTTPBearer(auto_error=False)

    def principal(request: Request, _scheme=Depends(bearer)) -> Credential:
        header = request.headers.get("authorization", "")
        scheme, separator, supplied = header.partition(" ")
        if not separator or scheme.lower() != "bearer" or len(supplied) > 512 or not supplied.isascii():
            raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})
        candidate = hashlib.sha256(supplied.encode()).digest()
        match = None
        for credential in credentials:
            if hmac.compare_digest(candidate, hashlib.sha256(credential.token.encode()).digest()):
                match = credential
        if match is None:
            raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})
        return match

    def require(*roles):
        def dependency(user: Credential = Depends(principal)) -> Credential:
            if user.role not in roles:
                raise HTTPException(403, "Insufficient role")
            return user
        return dependency

    ingest = require("ingest", "admin")
    review = require("reviewer", "admin")
    admin = require("admin")

    @app.get("/v1/session")
    def session(user: Credential = Depends(principal)):
        return {"tenant": user.tenant, "principal": user.principal, "role": user.role, "demo_enabled": demo_mode}

    @app.get("/v1/benchmarks")
    def benchmarks(user: Credential = Depends(review)):
        from src.api.dashboard import benchmark_summaries
        return {"runs": benchmark_summaries()}

    @app.get("/v1/policies")
    def policies(user: Credential = Depends(review)):
        with store.connection() as db:
            rows = db.execute("SELECT policy_id,version,fingerprint FROM policies WHERE tenant_id=? ORDER BY policy_id,version LIMIT 100", (user.tenant,)).fetchall()
        return {"items": [dict(row) for row in rows]}

    if demo_mode:
        from src.workloads.catalog import PROFILES, SCENARIOS
        from src.workloads.generator import EVALUATION_CLOCK, WorkloadGenerator

        demo_lock = threading.Lock()

        @app.get("/v1/demo/options")
        def demo_options(user: Credential = Depends(ingest)):
            if user.tenant != "tenant_demo":
                raise HTTPException(403, "Synthetic tenant required")
            return {"profiles": sorted(PROFILES), "scenarios": sorted(SCENARIOS), "max_count": 20}

        def execute_demo(data: DemoRequest):
            if not demo_lock.acquire(blocking=False):
                raise BackpressureError("Synthetic workload already running")
            try:
                generator = WorkloadGenerator(data.count, seed=data.seed, profile=data.profile,
                                              weights={data.scenario: 1} if data.scenario else None)
                jobs, rejected, pressure = [], 0, 0
                for item in generator:
                    try:
                        job = pool.submit(item.envelope, clock=EVALUATION_CLOCK)
                        jobs.append(job)
                    except BackpressureError:
                        pressure += 1
                    except (ValidationError, ConflictError):
                        rejected += 1
                unique = list(dict.fromkeys(jobs))
                return {"requested": data.count, "accepted": len(unique), "duplicates": len(jobs) - len(unique),
                        "rejected": rejected, "backpressure": pressure, "job_ids": unique}
            finally:
                demo_lock.release()

        @app.post("/v1/demo/run")
        async def demo_run(data: DemoRequest, user: Credential = Depends(ingest)):
            if user.tenant != "tenant_demo":
                raise HTTPException(403, "Synthetic tenant required")
            if data.profile not in PROFILES or (data.scenario is not None and data.scenario not in SCENARIOS):
                raise HTTPException(422, "Unsupported synthetic scenario")
            return await run_in_threadpool(execute_demo, data)

    def submit_one(raw: bytes, user: Credential) -> str:
        history = _signed_input(raw)
        if history[0].event.tenant_id != user.tenant:
            raise HTTPException(403, "Tenant mismatch")
        return pool.submit(raw, clock=clock() if clock else None)

    @app.get("/health/live")
    def live():
        return {"status": "ok"}

    @app.get("/health/ready")
    def ready():
        if not app.state.ready or any(not t.is_alive() for t in pool._threads):
            raise HTTPException(503, "Not ready")
        with store.connection() as db:
            db.execute("SELECT 1").fetchone()
        return {"status": "ready"}

    @app.post("/v1/calls", status_code=202, openapi_extra={"requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object", "required": ["submission", "attestations"], "properties": {"submission": {"type": "object"}, "attestations": {"type": "array", "items": {"type": "object"}}}}}}}})
    async def submit(request: Request, user: Credential = Depends(ingest)):
        raw = await _bounded_body(request, MAX_JSON_BYTES)
        job = await run_in_threadpool(submit_one, raw, user)
        return {"job_id": job, "status_url": f"/v1/jobs/{job}"}

    @app.post("/v1/calls/batch", status_code=207, openapi_extra={"requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object", "required": ["submissions"], "properties": {"submissions": {"type": "array", "items": {"type": "object"}}}}}}}})
    async def batch(request: Request, user: Credential = Depends(ingest)):
        data = _parse_json(await _bounded_body(request, MAX_JSON_BYTES))
        if not isinstance(data, dict) or set(data) != {"submissions"} or not isinstance(data["submissions"], list) or not 1 <= len(data["submissions"]) <= max_batch:
            raise HTTPException(422, "Invalid batch")
        results = []
        for item in data["submissions"]:
            try:
                raw = json.dumps(item, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()
                job = await run_in_threadpool(submit_one, raw, user)
                results.append({"status": 202, "job_id": job})
            except HTTPException as exc:
                results.append({"status": exc.status_code, "error": "REJECTED"})
            except (StorageError, ValidationError, ValueError) as exc:
                status = 429 if isinstance(exc, BackpressureError) else 409 if isinstance(exc, ConflictError) else 503 if isinstance(exc, StorageError) else 422
                results.append({"status": status, "error": "REJECTED"})
        return {"items": results}

    @app.get("/v1/jobs/{job_id}")
    def job_status(job_id: str, user: Credential = Depends(require("ingest", "reviewer", "admin"))):
        with store.connection() as db:
            row = db.execute("SELECT j.job_id,j.call_id,j.state,j.attempt,j.max_attempts,j.last_error_code,r.audit_id FROM jobs j LEFT JOIN reports r ON r.job_id=j.job_id WHERE j.tenant_id=? AND j.job_id=?", (user.tenant, job_id)).fetchone()
        if row is None:
            raise HTTPException(404, "Not found")
        result = dict(row)
        result["call_id"] = reference("call", user.tenant, result["call_id"])
        return result

    @app.get("/v1/audits/{audit_id}")
    def audit(audit_id: str, user: Credential = Depends(review)):
        raw = store.get_report_json(user.tenant, audit_id)
        if raw is None:
            raise HTTPException(404, "Not found")
        return _safe_report(raw, reference)

    @app.get("/v1/audits")
    def audits(user: Credential = Depends(review), limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=100000), verdict: str | None = None, policy_id: str | None = None, since: datetime | None = None, until: datetime | None = None):
        if verdict is not None and verdict not in {"COMPLIANT", "VIOLATION", "REVIEW_REQUIRED"}:
            raise HTTPException(422, "Invalid verdict")
        if any(value is not None and (value.tzinfo is None or value.utcoffset() is None) for value in (since, until)):
            raise HTTPException(422, "Timezone required")
        clauses, params = ["r.tenant_id=?"], [user.tenant]
        effective_verdict = "CASE WHEN r.verdict='COMPLIANT' AND COALESCE(json_extract(r.report_json,'$.speech_coverage'),'UNVERIFIED') NOT IN ('VERIFIED_NO_SPEECH','VERIFIED_TRANSCRIPT','NOT_REQUIRED') THEN 'REVIEW_REQUIRED' ELSE r.verdict END"
        for condition, value in ((effective_verdict + "=?", verdict), ("p.policy_id=?", policy_id),
                                 ("julianday(json_extract(r.report_json,'$.finished_at')) >= julianday(?)", since.isoformat() if since else None),
                                 ("julianday(json_extract(r.report_json,'$.finished_at')) <= julianday(?)", until.isoformat() if until else None)):
            if value is not None:
                clauses.append(condition)
                params.append(value)
        with store.connection() as db:
            rows = db.execute("SELECT r.report_json FROM reports r JOIN policies p ON p.tenant_id=r.tenant_id AND p.fingerprint=r.fingerprint WHERE " + " AND ".join(clauses) + " ORDER BY json_extract(r.report_json,'$.finished_at'),r.audit_id LIMIT ? OFFSET ?", (*params, limit + 1, offset)).fetchall()
        return {"items": [_safe_report(row[0], reference) for row in rows[:limit]], "next_offset": offset + limit if len(rows) > limit else None}

    @app.get("/v1/violations")
    def violations(user: Credential = Depends(review), limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=100000)):
        with store.connection() as db:
            rows = db.execute("SELECT audit_id,call_id,rule_id,event_id,disposition FROM findings WHERE tenant_id=? AND disposition='BLOCK' ORDER BY audit_id,ordinal LIMIT ? OFFSET ?", (user.tenant, limit + 1, offset)).fetchall()
        return {"items": [{"audit_id": r["audit_id"], "rule_id": r["rule_id"], "event_id": reference("event", user.tenant, r["call_id"], r["event_id"]), "disposition": r["disposition"]} for r in rows[:limit]], "next_offset": offset + limit if len(rows) > limit else None}

    @app.get("/v1/audits/{audit_id}/evidence")
    def evidence(audit_id: str, user: Credential = Depends(review)):
        if store.get_report_json(user.tenant, audit_id) is None:
            raise HTTPException(404, "Not found")
        with store.connection() as db:
            rows = db.execute("SELECT finding_ordinal,call_id,event_id FROM evidence_refs WHERE tenant_id=? AND audit_id=? ORDER BY finding_ordinal,event_id", (user.tenant, audit_id)).fetchall()
        return {"references": [{"finding_ordinal": r["finding_ordinal"], "event_id": reference("event", user.tenant, r["call_id"], r["event_id"])} for r in rows]}

    @app.post("/v1/audits/{audit_id}/reviews", status_code=201)
    async def add_review(audit_id: str, request: Request, user: Credential = Depends(review)):
        data = _parse_json(await _bounded_body(request, 4096))
        if not isinstance(data, dict) or set(data) != {"decision"} or data["decision"] not in ("confirmed", "dismissed", "needs_review"):
            raise HTTPException(422, "Invalid review")
        if await run_in_threadpool(store.get_report_json, user.tenant, audit_id) is None:
            raise HTTPException(404, "Not found")
        created = datetime.now(timezone.utc).isoformat()
        review_id = await run_in_threadpool(store.add_review, user.tenant, audit_id, user.principal, data["decision"], created)
        return {"review_id": review_id, "created_at": created}

    @app.get("/v1/audits/{audit_id}/reviews")
    def review_history(audit_id: str, user: Credential = Depends(review), limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=100000)):
        if store.get_report_json(user.tenant, audit_id) is None:
            raise HTTPException(404, "Not found")
        with store.connection() as db:
            rows = db.execute("SELECT review_id,reviewer,decision,created_at FROM reviews WHERE tenant_id=? AND audit_id=? ORDER BY created_at,review_id LIMIT ? OFFSET ?", (user.tenant, audit_id, limit + 1, offset)).fetchall()
        return {"reviews": [dict(r) for r in rows[:limit]], "next_offset": offset + limit if len(rows) > limit else None}

    @app.get("/v1/review-queue")
    def review_queue(user: Credential = Depends(review), limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=100000)):
        return audits(user=user, limit=limit, offset=offset, verdict="REVIEW_REQUIRED", policy_id=None, since=None, until=None)

    @app.get("/v1/policies/active")
    def active_policy(user: Credential = Depends(review)):
        snapshot = service._registry.snapshot()
        if snapshot.bundle.tenant_id != user.tenant:
            raise HTTPException(404, "Not found")
        return {"policy_id": snapshot.bundle.policy_id, "version": snapshot.bundle.version, "fingerprint": snapshot.fingerprint, "policy": json.loads(snapshot.canonical_json)}

    @app.get("/v1/policies/{policy_id}/versions/{version}")
    def historical_policy(policy_id: str, version: str, user: Credential = Depends(review)):
        policy = store.get_policy(user.tenant, policy_id, version)
        if policy is None:
            raise HTTPException(404, "Not found")
        return {"policy_id": policy.bundle.policy_id, "version": policy.bundle.version, "fingerprint": policy.fingerprint, "policy": json.loads(policy.canonical_json)}

    @app.get("/metrics")
    def metrics(user: Credential = Depends(admin)):
        with store.connection() as db:
            states = dict(db.execute("SELECT j.state,count(*) FROM jobs j JOIN job_inputs i ON i.job_id=j.job_id WHERE j.tenant_id=? GROUP BY j.state", (user.tenant,)).fetchall())
            effective_verdict = "CASE WHEN r.verdict='COMPLIANT' AND COALESCE(json_extract(r.report_json,'$.speech_coverage'),'UNVERIFIED') NOT IN ('VERIFIED_NO_SPEECH','VERIFIED_TRANSCRIPT','NOT_REQUIRED') THEN 'REVIEW_REQUIRED' ELSE r.verdict END"
            verdicts = dict(db.execute("SELECT " + effective_verdict + " AS effective_verdict,count(*) FROM reports r JOIN job_inputs i ON i.job_id=r.job_id WHERE r.tenant_id=? GROUP BY effective_verdict", (user.tenant,)).fetchall())
            retries = db.execute("SELECT coalesce(sum(max(j.attempt-1,0)),0) FROM jobs j JOIN job_inputs i ON i.job_id=j.job_id WHERE j.tenant_id=?", (user.tenant,)).fetchone()[0]
            durations = db.execute("SELECT avg(i.finished_at-i.accepted_at) FROM job_inputs i JOIN jobs j ON j.job_id=i.job_id WHERE j.tenant_id=? AND i.finished_at IS NOT NULL", (user.tenant,)).fetchone()[0]
            latency_count = db.execute("SELECT count(*) FROM job_inputs i JOIN jobs j ON j.job_id=i.job_id WHERE j.tenant_id=? AND i.finished_at IS NOT NULL", (user.tenant,)).fetchone()[0]
            percentiles = {}
            for label, percentile in (("p50", .5), ("p95", .95), ("p99", .99)):
                rank = max(0, math.ceil(percentile * latency_count) - 1)
                row = db.execute("SELECT i.finished_at-i.accepted_at FROM job_inputs i JOIN jobs j ON j.job_id=i.job_id WHERE j.tenant_id=? AND i.finished_at IS NOT NULL ORDER BY i.finished_at-i.accepted_at LIMIT 1 OFFSET ?", (user.tenant, rank)).fetchone()
                percentiles[label] = row[0] if row else None
            reviews = db.execute("SELECT count(DISTINCT r.audit_id) FROM reviews r JOIN reports a ON a.audit_id=r.audit_id JOIN job_inputs i ON i.job_id=a.job_id WHERE r.tenant_id=?", (user.tenant,)).fetchone()[0]
            now = time.time()
            recent = db.execute("SELECT count(*) FROM job_inputs i JOIN jobs j ON j.job_id=i.job_id WHERE j.tenant_id=? AND j.state='COMPLETED' AND i.finished_at BETWEEN ? AND ?", (user.tenant, now - 60, now)).fetchone()[0]
        total = sum(verdicts.values())
        active = pool.active_workers if user.tenant == service._registry.snapshot().bundle.tenant_id else 0
        return {"persistent": {"accepted_jobs": sum(states.values()), "completed_audits": total, "failed_jobs": states.get("FAILED", 0), "processing_jobs": states.get("PROCESSING", 0), "retries": retries, "queue_depth": states.get("PENDING", 0) + states.get("RETRY_PENDING", 0), "verdicts": verdicts, "mean_latency_seconds": durations, "latency_seconds": percentiles, "recent_audits_per_second": recent / 60, "human_review_rate": reviews / total if total else None}, "process_local": {"active_workers": active}}

    return app
