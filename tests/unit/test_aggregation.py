from itertools import permutations

import pytest

from src.decisions.aggregate import Decision, Disposition, Finding, aggregate


def test_breach_dominates_uncertainty_and_order():
    findings = [Finding("a", Disposition.REVIEW), Finding("b", Disposition.BLOCK),
                Finding("c", Disposition.ERROR)]
    for ordered in permutations(findings):
        assert aggregate(ordered, checks_complete=False, evidence_complete=False) == Decision.VIOLATION


@pytest.mark.parametrize("complete,evidence,disposition,expected", [
    (True, True, Disposition.ALLOW, Decision.COMPLIANT),
    (False, True, Disposition.ALLOW, Decision.REVIEW_REQUIRED),
    (True, False, Disposition.ALLOW, Decision.REVIEW_REQUIRED),
    (True, True, Disposition.ERROR, Decision.REVIEW_REQUIRED),
    (True, True, Disposition.REVIEW, Decision.REVIEW_REQUIRED),
    (True, True, Disposition.WARN, Decision.REVIEW_REQUIRED),
])
def test_fail_safe_decisions(complete, evidence, disposition, expected):
    assert aggregate([Finding("rule", disposition)], checks_complete=complete,
                     evidence_complete=evidence) == expected


def test_warning_requires_explicit_permission():
    assert aggregate([Finding("r", Disposition.WARN)], checks_complete=True,
                     evidence_complete=True, allow_warnings=True) == Decision.COMPLIANT


def test_invalid_disposition_rejected():
    with pytest.raises(ValueError):
        Finding("rule", "BLOCK")
