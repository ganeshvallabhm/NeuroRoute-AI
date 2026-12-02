"""Reason-coded stopping policy for answer termination and bounded correction."""

from app.engine.estimator import ComplexityAnalysisOutput
from app.schemas.infer import AssuranceState, ConfidenceReport, VerificationCheckResult


def determine_assurance_state(
    *,
    final_answer: str | None,
    verifications: list[VerificationCheckResult],
    missing_evidence: list[str],
) -> AssuranceState:
    if missing_evidence:
        return "insufficient_evidence"
    if final_answer is None or not final_answer.strip():
        return "failed"
    if any(check.passed is False for check in verifications):
        return "failed"
    for check in verifications:
        if (
            check.check_type == "deterministic"
            and check.check_name == "deterministic_arithmetic"
            and check.passed is True
        ):
            return "verified"
    return "unverified"


def should_correct(
    *,
    analysis: ComplexityAnalysisOutput,
    verifications: list[VerificationCheckResult],
    missing_evidence: list[str],
    final_answer: str | None,
) -> tuple[bool, str]:
    if missing_evidence:
        return True, "missing_required_evidence"
    failed = [check for check in verifications if check.passed is False]
    if failed:
        return True, "failed_verification_check"
    if analysis.verification_required:
        verifier_checks = [check for check in verifications if check.check_type == "heuristic_model"]
        if not verifier_checks:
            return True, "required_verifier_not_run"
        if any(check.passed is None for check in verifier_checks):
            return True, "required_verifier_verdict_unknown"
    if final_answer is None:
        return True, "missing_final_answer"
    return False, "answer_accepted"
