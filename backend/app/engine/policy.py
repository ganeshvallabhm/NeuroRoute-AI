"""Central reason-coded stopping and escalation policy decisions."""

from typing import Literal

from app.engine.estimator import ComplexityAnalysisOutput
from app.schemas.infer import VerificationCheckResult

PolicyAction = Literal[
    "terminate_verified",
    "terminate_unverified_low_risk",
    "terminate_verification_failed",
    "terminate_abstained",
    "terminate_failed",
    "terminate_budget_exhausted",
    "escalate",
]


def decide_next_action(
    *,
    budget_exhausted: bool,
    final_answer: str | None,
    verifications: list[VerificationCheckResult],
    missing_evidence: list[str],
    analysis: ComplexityAnalysisOutput,
    preference: str,
    failure_category: str | None,
    remaining_model_calls: int,
) -> tuple[PolicyAction, str]:
    """Choose a corrective action or terminal state before reserving escalation budget."""
    if budget_exhausted:
        return "terminate_budget_exhausted", "budget_exhausted"
    failed_checks = [check for check in verifications if check.passed is False]
    if failed_checks:
        if remaining_model_calls >= 2:
            return "escalate", "failed_verification_check"
        return "terminate_verification_failed", "verification_failed"
    if final_answer is None:
        if failure_category in {"timeout", "unavailable", "server_error"} and remaining_model_calls >= 1:
            return "escalate", "transient_model_failure"
        if failure_category == "rate_limited":
            return "terminate_failed", "provider_rate_limited"
        if failure_category:
            return "terminate_failed", "model_execution_failed"
    if missing_evidence:
        if remaining_model_calls >= 1:
            return "escalate", "missing_required_evidence"
        return "terminate_abstained", "missing_required_evidence"
    if not verifications and not analysis.verification_required and preference != "reliability":
        return "terminate_unverified_low_risk", "unverified_low_risk"
    return "terminate_verified", "answer_accepted"
