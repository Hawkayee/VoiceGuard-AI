"""Combine strict deterministic evaluation with review-only semantic candidates."""

from dataclasses import replace
from typing import Mapping

from src.decisions.aggregate import Disposition, Finding, aggregate
from src.invariants.engine import Evaluation, PolicyFinding, SignedEvent, evaluate
from src.semantic.detectors import Detector, Turn, _eligible


def evaluate_hybrid(snapshot, history: tuple[SignedEvent, ...], verifier, *, clock, replay_store,
                    required_sources: frozenset[str], detectors: Mapping[str, Detector], history_policy=None) -> Evaluation:
    """Run detectors only after authenticated complete history; never infer safety from a non-match."""
    base = evaluate(snapshot, history, verifier, clock=clock, replay_store=replay_store, required_sources=required_sources, history_policy=history_policy)
    if not base.complete:
        return base
    turns = tuple(Turn(item.event.event_id, item.event.payload.speaker, item.event.payload.text)
                  for item in history if item.event.event_type == "transcript_final")
    findings = [f for f in base.findings if f.finding_type != "SEMANTIC_UNAVAILABLE"]
    for rule in snapshot.rules:
        definition = rule.definition
        if not definition.enabled or definition.kind != "semantic_candidate":
            continue
        try:
            detector = detectors.get(definition.detector)
            if detector is None or detector.version != definition.detector or not turns:
                raise ValueError("detector or transcript unavailable")
            threshold = definition.semantic_threshold if definition.semantic_threshold is not None else 0.35
            for category in definition.categories:
                result = detector.detect(turns, category, threshold=threshold)
                if result.coverage != "UNKNOWN" or result.version != definition.detector or result.artifact_hash != detector.artifact_hash or len(result.candidates) > 1000:
                    raise ValueError("unexpected detector response")
                for candidate in result.candidates:
                    matching = next((t for t in turns if t.event_id == candidate.event_id), None)
                    if (matching is None or candidate.category != category or candidate.speaker != matching.speaker or not _eligible(candidate.speaker, category) or
                            candidate.detector != definition.detector or not 0 <= candidate.start < candidate.end <= len(matching.text) or
                            not 0 <= candidate.score <= 1 or candidate.context not in {"direct", "multi_turn", "negated_or_ambiguous", "quoted_or_reported"}):
                        raise ValueError("invalid detector evidence")
                    applicable = rule.applies_to("transcript_final", {"speaker": matching.speaker})
                    if applicable is False:
                        continue
                    findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, definition.id,
                        candidate.event_id, (candidate.event_id,), "SEMANTIC_CANDIDATE", Disposition.REVIEW,
                        definition.severity, "Semantic candidate requires human review.", detector_id=result.version,
                        start_offset=candidate.start, end_offset=candidate.end, detector_score=candidate.score,
                        detector_artifact_hash=result.artifact_hash, detector_threshold=threshold,
                        semantic_context=candidate.context))
            findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, definition.id,
                history[0].event.event_id, (), "SEMANTIC_COVERAGE_UNKNOWN", Disposition.REVIEW,
                definition.severity, "Semantic coverage cannot establish absence of violations.", detector_id=detector.version))
        except Exception:
            findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, definition.id,
                history[0].event.event_id, (), "SEMANTIC_DETECTOR_FAILURE", Disposition.ERROR,
                definition.severity, "Semantic detector failed or is unavailable.", detector_id=definition.detector or "unknown", error_code="SEMANTIC_DETECTOR_FAILURE"))
    decision = aggregate((Finding(f.rule_id, f.disposition, f.evidence_event_ids) for f in findings), checks_complete=base.complete, evidence_complete=base.complete)
    return replace(base, decision=decision, findings=tuple(findings))
