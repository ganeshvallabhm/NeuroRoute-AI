"""Reason-coded stopping policy for answer termination and bounded correction."""

from app.engine.estimator import ComplexityAnalysisOutput
from app.schemas.infer import (
    AssuranceState,
    VerificationCheckResult,
    WorkflowNodeSpec,
)


def requires_model_verifier(
    *,
    analysis: ComplexityAnalysisOutput,
    preference: str,
    verifications: list[VerificationCheckResult] | None = None,
) -> bool:
    """Return True when task risk and preference justify a separate LLM verifier call.

    Deterministic objective checks (AST arithmetic, strict JSON syntax, lexical citation
    presence/grounding) satisfy low-risk requests without invoking a second LLM call.
    """
    checks = verifications or []
    task_types = set(analysis.detected_task_types)
    has_failed = any(check.passed is False for check in checks)
    has_calc_pass = any(
        check.check_type == "deterministic"
        and check.check_name == "deterministic_arithmetic"
        and check.passed is True
        for check in checks
    )

    # Pure deterministic arithmetic stops immediately when exact calculation succeeded.
    if (
        has_calc_pass
        and not has_failed
        and "document_grounding" not in task_types
        and "multi_step_reasoning" not in task_types
    ):
        return False

    if preference == "reliability":
        return True
    if preference in {"speed", "cost_efficiency"}:
        return False

    # Balanced preference reserves a separate LLM verifier for genuinely high-risk cases.
    needs_doc = "document_grounding" in task_types
    needs_math = "arithmetic_calculation" in task_types
    needs_reasoning = "multi_step_reasoning" in task_types
    explicit_verify = any(
        reason.startswith("Explicit verification terms")
        for reason in analysis.verification_reasons
    )
    if explicit_verify:
        return True
    if needs_reasoning or (needs_doc and needs_math):
        return True
    return False


def can_reuse_existing_synthesis(
    *,
    last_synth: WorkflowNodeSpec | None,
    stopping_reason_code: str,
    verifications: list[VerificationCheckResult],
    missing_evidence: list[str],
    final_answer: str | None,
) -> bool:
    """Return True when valid synthesis output exists and only verification remains."""
    return (
        last_synth is not None
        and last_synth.status == "completed"
        and final_answer is not None
        and bool(final_answer.strip())
        and not missing_evidence
        and not any(check.passed is False for check in verifications)
        and stopping_reason_code
        in {"required_verifier_verdict_unknown", "required_verifier_not_run"}
    )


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
    preference: str = "balanced",
) -> tuple[bool, str]:
    if missing_evidence:
        return True, "missing_required_evidence"
    failed = [check for check in verifications if check.passed is False]
    if failed:
        return True, "failed_verification_check"
    if requires_model_verifier(
        analysis=analysis,
        preference=preference,
        verifications=verifications,
    ):
        verifier_checks = [check for check in verifications if check.check_type == "heuristic_model"]
        if not verifier_checks:
            return True, "required_verifier_not_run"
        if any(check.passed is None for check in verifier_checks):
            return True, "required_verifier_verdict_unknown"
    if final_answer is None:
        return True, "missing_final_answer"
    return False, "answer_accepted"
