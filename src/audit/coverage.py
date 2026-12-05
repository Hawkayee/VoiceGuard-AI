"""Fail-safe presentation of immutable reports predating capture verification."""
from __future__ import annotations

import json


VERIFIED_SPEECH = frozenset({"VERIFIED_TRANSCRIPT", "VERIFIED_NO_SPEECH", "NOT_REQUIRED"})


def safe_stored_report(raw: str) -> str:
    """Present an old unverified COMPLIANT result as review without rewriting it."""
    data = json.loads(raw)
    coverage = data.get("speech_coverage", "UNVERIFIED")
    changed = "speech_coverage" not in data
    if changed:
        data["speech_coverage"] = "UNVERIFIED"
    if data.get("status") == "COMPLIANT" and coverage not in VERIFIED_SPEECH:
        data["status"] = "REVIEW_REQUIRED"
        data["speech_coverage"] = "UNVERIFIED"
        errors = list(data.get("engine_errors", []))
        if not any(error.get("code") == "SPEECH_COVERAGE_UNVERIFIED" for error in errors):
            errors.append({"code": "SPEECH_COVERAGE_UNVERIFIED", "engine": "speech_capture", "retryable": False})
        data["engine_errors"] = errors
        changed = True
    if changed:
        return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return raw
