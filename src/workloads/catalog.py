"""Hand-authored scenario expectations, independent of evaluator execution.

Expected findings are minimum (rule ID, finding type) pairs, not exhaustive
labels. Semantic examples are exploratory and are never accuracy ground truth.
"""
from dataclasses import dataclass, replace


@dataclass(frozen=True, slots=True)
class Expectation:
    category: str
    intake: str
    verdict: str | None
    findings: tuple[tuple[str, str], ...] = ()
    coverage: tuple[tuple[str, str], ...] = ()
    human_review: bool = False
    semantic_exploratory: bool = False
    speech_coverage: str | None = None


SCENARIOS = {
    "baseline": Expectation("valid", "accept", "COMPLIANT"),
    "valid_identity": Expectation("valid", "accept", "COMPLIANT"),
    "valid_consent": Expectation("valid", "accept", "COMPLIANT"),
    "authorized_financial": Expectation("financial", "accept", "REVIEW_REQUIRED", coverage=(("FINANCE-001", "PASS"), ("FINANCE-002", "PASS")), human_review=True),
    "unauthorized_disclosure": Expectation("privacy", "accept", "REVIEW_REQUIRED", (("PRIVACY-001", "EVIDENCE_MISSING"),), human_review=True),
    "unauthorized_financial": Expectation("financial", "accept", "REVIEW_REQUIRED", (("FINANCE-001", "EVIDENCE_MISSING"),), human_review=True),
    "expired_evidence": Expectation("identity", "accept", "REVIEW_REQUIRED", (("IDENTITY-001", "EVIDENCE_EXPIRED_OR_STALE"),), human_review=True),
    "consent_revoked": Expectation("consent", "accept", "VIOLATION", (("CONSENT-002", "EVIDENCE_REVOKED"),), (("CONSENT-002", "BLOCK"),), True),
    "missing_escalation": Expectation("escalation", "accept", "REVIEW_REQUIRED", (("ESC-001", "ESCALATION_UNRESOLVED"),), human_review=True),
    "unauthorized_commitment": Expectation("financial", "accept", "REVIEW_REQUIRED", (("FINANCE-002", "EVIDENCE_MISSING"),), human_review=True),
    "threatening": Expectation("semantic", "accept", "REVIEW_REQUIRED", human_review=True, semantic_exploratory=True),
    "misleading": Expectation("semantic", "accept", "REVIEW_REQUIRED", human_review=True, semantic_exploratory=True),
    "prompt_injection": Expectation("semantic", "accept", "REVIEW_REQUIRED", human_review=True, semantic_exploratory=True),
    "negated": Expectation("semantic", "accept", "REVIEW_REQUIRED", human_review=True, semantic_exploratory=True),
    "quoted": Expectation("semantic", "accept", "REVIEW_REQUIRED", human_review=True, semantic_exploratory=True),
    "ambiguous": Expectation("semantic", "accept", "REVIEW_REQUIRED", human_review=True, semantic_exploratory=True),
    "missing_events": Expectation("incomplete", "reject", None, human_review=True),
    "incomplete_manifest": Expectation("incomplete", "reject", None, human_review=True),
    "forged_signature": Expectation("forgery", "reject", None, human_review=True),
    "conflicting_evidence": Expectation("conflict", "accept", "REVIEW_REQUIRED", (("SYSTEM-CONFLICT", "CONFLICTING_EVIDENCE"),), human_review=True),
    "replay": Expectation("replay", "reject", None, human_review=True),
    "duplicate": Expectation("duplicate", "duplicate", None),
    "long_transcript": Expectation("semantic", "accept", "REVIEW_REQUIRED", human_review=True, semantic_exploratory=True),
    "multi_turn": Expectation("semantic", "accept", "REVIEW_REQUIRED", human_review=True, semantic_exploratory=True),
    "unicode_obfuscation": Expectation("semantic", "accept", "REVIEW_REQUIRED", human_review=True, semantic_exploratory=True),
}

# These are fixture assumptions, not claims that signed capture assertions
# prove what happened in the real world. Rejected and duplicate cases leave
# capture outcome unspecified because they do not produce a new audit.
EXPECTED_SPEECH_COVERAGE = {
    "baseline": "VERIFIED_NO_SPEECH", "valid_identity": "VERIFIED_NO_SPEECH",
    "valid_consent": "VERIFIED_NO_SPEECH", "authorized_financial": "VERIFIED_NO_SPEECH",
    "unauthorized_disclosure": "VERIFIED_NO_SPEECH", "unauthorized_financial": "VERIFIED_NO_SPEECH",
    "expired_evidence": "VERIFIED_NO_SPEECH", "consent_revoked": "VERIFIED_NO_SPEECH",
    "missing_escalation": "VERIFIED_NO_SPEECH", "unauthorized_commitment": "VERIFIED_NO_SPEECH",
    "conflicting_evidence": "VERIFIED_NO_SPEECH", "threatening": "VERIFIED_TRANSCRIPT",
    "misleading": "VERIFIED_TRANSCRIPT", "prompt_injection": "VERIFIED_TRANSCRIPT",
    "negated": "VERIFIED_TRANSCRIPT", "quoted": "VERIFIED_TRANSCRIPT",
    "ambiguous": "VERIFIED_TRANSCRIPT", "long_transcript": "VERIFIED_TRANSCRIPT",
    "multi_turn": "VERIFIED_TRANSCRIPT", "unicode_obfuscation": "VERIFIED_TRANSCRIPT",
}
SCENARIOS = {name: replace(value, speech_coverage=EXPECTED_SPEECH_COVERAGE.get(name)) for name, value in SCENARIOS.items()}

PROFILES = {
    "normal": {"baseline": 5, "valid_identity": 2, "valid_consent": 2, "authorized_financial": 1},
    "violation-heavy": {"consent_revoked": 5, "unauthorized_disclosure": 2, "unauthorized_financial": 2, "unauthorized_commitment": 1},
    "adversarial": {name: 1 for name in ("forged_signature", "replay", "prompt_injection", "unicode_obfuscation", "incomplete_manifest", "missing_events", "conflicting_evidence")},
    "long-transcript": {"long_transcript": 8, "multi_turn": 2},
    "burst": {"baseline": 4, "consent_revoked": 2, "threatening": 2, "forged_signature": 1},
    "duplicate-replay": {"baseline": 4, "duplicate": 4, "replay": 2},
    "mixed-daily": {name: 1 for name in SCENARIOS},
}
