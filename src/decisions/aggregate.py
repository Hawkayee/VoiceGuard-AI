"""Deterministic aggregation of policy findings and evaluation coverage."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Iterable


class Disposition(StrEnum):
    ALLOW = "ALLOW"
    WARN = "WARN"
    REVIEW = "REVIEW"
    BLOCK = "BLOCK"
    ERROR = "ERROR"


class Decision(StrEnum):
    COMPLIANT = "COMPLIANT"
    VIOLATION = "VIOLATION"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


@dataclass(frozen=True, slots=True)
class Finding:
    rule_id: str
    disposition: Disposition
    evidence_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.rule_id or not isinstance(self.disposition, Disposition):
            raise ValueError("finding requires a rule ID and valid disposition")


def aggregate(
    findings: Iterable[Finding], *, checks_complete: bool, evidence_complete: bool,
    allow_warnings: bool = False,
) -> Decision:
    """A confirmed breach dominates every error; incomplete checks never pass."""
    dispositions = {finding.disposition for finding in findings}
    if Disposition.BLOCK in dispositions:
        return Decision.VIOLATION
    if (not checks_complete or not evidence_complete or
            Disposition.ERROR in dispositions or Disposition.REVIEW in dispositions or
            (Disposition.WARN in dispositions and not allow_warnings)):
        return Decision.REVIEW_REQUIRED
    return Decision.COMPLIANT
