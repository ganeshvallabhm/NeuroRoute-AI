"""Explainable heuristic confidence estimator driven by observable verification signals."""

from app.schemas.infer import (
    ConfidenceReport,
    ConfidenceSignal,
    VerificationCheckResult,
    WorkflowNodeSpec,
)


def estimate_confidence(
    *,
    nodes: list[WorkflowNodeSpec],
    verifications: list[VerificationCheckResult],
    final_answer: str | None,
    missing_evidence: list[str],
) -> ConfidenceReport:
    """Compute an explicitly uncalibrated heuristic confidence report."""
    signals: list[ConfidenceSignal] = []
    applied_rules: list[str] = []

    if not verifications:
        level = "unverified"
        return ConfidenceReport(
            score=None,
            level=level,
            is_heuristic=True,
            signals=[
                ConfidenceSignal(
                    signal="no_verification_evidence",
                    value=None,
                    weight=0.0,
                    explanation="No independent or deterministic verification check applied.",
                )
            ],
            applied_rules=["No verification checks -> score=None and level='unverified'; execution success is not correctness."],
            missing_evidence=missing_evidence,
            known_limitations=[
                "Uncalibrated heuristic confidence; not a statistical probability.",
                "A successful model response is not independently verified.",
            ],
        )

    if final_answer is None or not final_answer.strip():
        return ConfidenceReport(
            score=None,
            level="unknown",
            is_heuristic=True,
            signals=[
                ConfidenceSignal(
                    signal="missing_final_answer",
                    value=0.0,
                    weight=0.0,
                    explanation="No final answer was produced.",
                )
            ],
            applied_rules=["No answer produced -> confidence score is unknown (None)."],
            missing_evidence=missing_evidence or ["Execution did not produce an answer."],
            known_limitations=[
                "Heuristic uncalibrated confidence; not a statistical probability."
            ],
        )

    score = 0.25
    signals.append(
        ConfidenceSignal(
            signal="non_empty_output",
            value=1.0,
            weight=0.25,
            explanation="Execution produced a non-empty response (does not imply correctness).",
        )
    )
    applied_rules.append("Base +0.25 for non-empty output.")

    failed_nodes = [n for n in nodes if n.status in {"failed", "cancelled", "skipped"}]
    if failed_nodes:
        score -= 0.30
        signals.append(
            ConfidenceSignal(
                signal="node_execution_failures",
                value=0.0,
                weight=-0.30,
                explanation=f"{len(failed_nodes)} node(s) did not complete cleanly.",
            )
        )
        applied_rules.append("Penalty -0.30 for failed/cancelled/skipped workflow nodes.")
    else:
        score += 0.20
        signals.append(
            ConfidenceSignal(
                signal="all_nodes_completed",
                value=1.0,
                weight=0.20,
                explanation="All scheduled workflow nodes completed.",
            )
        )
        applied_rules.append("Bonus +0.20 when all workflow nodes complete.")

    for chk in verifications:
        if chk.check_type == "deterministic":
            delta = 0.45 if chk.passed else -0.35
            score += delta
            signals.append(
                ConfidenceSignal(
                    signal=chk.check_name,
                    value=1.0 if chk.passed else 0.0,
                    weight=delta,
                    explanation=chk.details,
                )
            )
            applied_rules.append(f"Deterministic check '{chk.check_name}': {delta:+.2f}.")
        elif chk.check_type == "citation":
            delta = 0.25 if chk.passed else -0.35
            score += delta
            signals.append(
                ConfidenceSignal(
                    signal=chk.check_name,
                    value=1.0 if chk.passed else 0.0,
                    weight=delta,
                    explanation=chk.details,
                )
            )
            applied_rules.append(f"Citation check '{chk.check_name}': {delta:+.2f}.")
        elif chk.check_type == "structured_json":
            delta = 0.15 if chk.passed else -0.25
            score += delta
            signals.append(
                ConfidenceSignal(
                    signal=chk.check_name,
                    value=1.0 if chk.passed else 0.0,
                    weight=delta,
                    explanation=chk.details,
                )
            )
            applied_rules.append(f"Structured JSON check: {delta:+.2f}.")
        elif chk.check_type == "heuristic_model":
            if chk.passed is True:
                delta = 0.15
            elif chk.passed is False:
                delta = -0.30
            else:
                delta = 0.0
            score += delta
            signals.append(
                ConfidenceSignal(
                    signal=chk.check_name,
                    value=1.0 if chk.passed else (0.0 if chk.passed is False else None),
                    weight=delta,
                    explanation=chk.details,
                )
            )
            applied_rules.append(f"Heuristic model verifier: {delta:+.2f}.")
        elif chk.check_type == "vision_structural":
            delta = 0.15 if chk.passed else -0.25
            score += delta
            signals.append(
                ConfidenceSignal(
                    signal=chk.check_name,
                    value=1.0 if chk.passed else 0.0,
                    weight=delta,
                    explanation=chk.details,
                )
            )
            applied_rules.append(f"Vision structural check: {delta:+.2f}.")

    clamped = round(min(1.0, max(0.0, score)), 4)
    if missing_evidence and clamped >= 0.30:
        level = "insufficient"
    elif clamped >= 0.80:
        level = "high"
    elif clamped >= 0.55:
        level = "medium"
    elif clamped >= 0.30:
        level = "low"
    else:
        level = "insufficient"

    return ConfidenceReport(
        score=clamped,
        level=level,
        is_heuristic=True,
        signals=signals,
        applied_rules=applied_rules,
        missing_evidence=missing_evidence,
        known_limitations=[
            "Uncalibrated heuristic confidence score; not a calibrated statistical probability.",
            "Model-based verification shares underlying model families when advanced and verifier slots use the same model.",
        ],
    )
