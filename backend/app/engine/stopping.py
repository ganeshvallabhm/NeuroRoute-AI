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


from dataclasses import dataclass


@dataclass(frozen=True)
class FailureRecoveryPolicy:
    """Declarative failure recovery strategy for a specific error/verification class."""

    failure_category: str
    recoverable: bool
    action: str
    halt_immediately: bool = False
    requires_independent_provider: bool = False
    adapt_max_tokens: bool = False
    reduce_reasoning_effort: bool = False
    enforce_strict_json_prompt: bool = False
    relax_retrieval: bool = False
    preferred_escalation_slot: str | None = "model.advanced"
    reuse_valid_tool_outputs: bool = True
    require_reverification: bool = True
    rationale: str = ""


FAILURE_RECOVERY_MATRIX: dict[str, FailureRecoveryPolicy] = {
    "truncated_response": FailureRecoveryPolicy(
        failure_category="truncated_response",
        recoverable=True,
        action="expand_budget_and_lower_reasoning",
        adapt_max_tokens=True,
        reduce_reasoning_effort=True,
        preferred_escalation_slot="model.advanced",
        reuse_valid_tool_outputs=True,
        require_reverification=True,
        rationale="Output hit MAX_TOKENS/LENGTH; increase token budget and step down reasoning effort without repeating identical strategy.",
    ),
    "invalid_json": FailureRecoveryPolicy(
        failure_category="invalid_json",
        recoverable=True,
        action="escalate_with_strict_json_repair",
        preferred_escalation_slot="model.advanced",
        enforce_strict_json_prompt=True,
        reuse_valid_tool_outputs=True,
        require_reverification=True,
        rationale="Response failed strict JSON validation; escalate with temperature=0 and explicit schema-only instruction.",
    ),
    "missing_document_evidence": FailureRecoveryPolicy(
        failure_category="missing_document_evidence",
        recoverable=True,
        action="relax_retrieval_threshold_and_resynthesize",
        relax_retrieval=True,
        preferred_escalation_slot="model.advanced",
        reuse_valid_tool_outputs=True,
        require_reverification=True,
        rationale="Initial document retrieval lacked grounded evidence; widen top_k and lower min_score before re-synthesizing.",
    ),
    "low_confidence": FailureRecoveryPolicy(
        failure_category="low_confidence",
        recoverable=True,
        action="escalate_to_stronger_slot_and_verify",
        preferred_escalation_slot="model.advanced",
        reuse_valid_tool_outputs=True,
        require_reverification=True,
        rationale="Verifier flagged low confidence or check failure; escalate to advanced model while reusing valid tool outputs.",
    ),
    "unsupported_modality": FailureRecoveryPolicy(
        failure_category="unsupported_modality",
        recoverable=False,
        action="halt_unsupported_modality",
        halt_immediately=True,
        preferred_escalation_slot=None,
        reuse_valid_tool_outputs=True,
        require_reverification=False,
        rationale="Active vision slot does not support input modality; fail honestly without text-only guessing.",
    ),
    "timeout": FailureRecoveryPolicy(
        failure_category="timeout",
        recoverable=True,
        action="fallback_slot_or_compact_retry",
        reduce_reasoning_effort=True,
        preferred_escalation_slot="model.advanced",
        reuse_valid_tool_outputs=True,
        require_reverification=True,
        rationale="Upstream model timed out; allow independent slot fallback or compact low-reasoning escalation.",
    ),
    "auth_error": FailureRecoveryPolicy(
        failure_category="auth_error",
        recoverable=True,
        action="fallback_independent_provider_only",
        requires_independent_provider=True,
        preferred_escalation_slot="model.advanced",
        reuse_valid_tool_outputs=True,
        require_reverification=False,
        rationale="Authentication failure cannot recover on the same provider endpoint; permit only configured independent providers.",
    ),
    "rate_limited": FailureRecoveryPolicy(
        failure_category="rate_limited",
        recoverable=True,
        action="fallback_independent_provider_or_halt",
        requires_independent_provider=True,
        preferred_escalation_slot="model.advanced",
        reuse_valid_tool_outputs=True,
        require_reverification=False,
        rationale="Provider rate limit cannot recover on the exhausted endpoint; permit only configured independent providers.",
    ),
    "invalid_input": FailureRecoveryPolicy(
        failure_category="invalid_input",
        recoverable=False,
        action="halt_invalid_input",
        halt_immediately=True,
        preferred_escalation_slot=None,
        reuse_valid_tool_outputs=False,
        require_reverification=False,
        rationale="Invalid input or mathematical impossibility (e.g. division by zero) cannot improve through escalation.",
    ),
    "budget_exhausted": FailureRecoveryPolicy(
        failure_category="budget_exhausted",
        recoverable=False,
        action="halt_budget_exhausted",
        halt_immediately=True,
        preferred_escalation_slot=None,
        reuse_valid_tool_outputs=True,
        require_reverification=False,
        rationale="Computational budget exhausted; stop cleanly and preserve completed outputs.",
    ),
    "content_filtered": FailureRecoveryPolicy(
        failure_category="content_filtered",
        recoverable=False,
        action="halt_content_filtered",
        halt_immediately=True,
        preferred_escalation_slot=None,
        reuse_valid_tool_outputs=True,
        require_reverification=False,
        rationale="Safety/content filter is terminal under default policy; do not retry blindly.",
    ),
    "unreachable": FailureRecoveryPolicy(
        failure_category="unreachable",
        recoverable=True,
        action="fallback_independent_provider_only",
        requires_independent_provider=True,
        preferred_escalation_slot="model.advanced",
        reuse_valid_tool_outputs=True,
        require_reverification=False,
        rationale="Network/DNS outage blocks same-provider escalation; permit only configured independent providers.",
    ),
    "unconfigured": FailureRecoveryPolicy(
        failure_category="unconfigured",
        recoverable=True,
        action="fallback_independent_provider_only",
        requires_independent_provider=True,
        preferred_escalation_slot="model.advanced",
        reuse_valid_tool_outputs=True,
        require_reverification=False,
        rationale="Slot is unconfigured; fallback only if an alternate configured slot exists.",
    ),
    "model_unavailable": FailureRecoveryPolicy(
        failure_category="model_unavailable",
        recoverable=True,
        action="fallback_independent_provider_only",
        requires_independent_provider=True,
        preferred_escalation_slot="model.advanced",
        reuse_valid_tool_outputs=True,
        require_reverification=False,
        rationale="Requested model unavailable; permit only an independent slot/model.",
    ),
    "provider_error": FailureRecoveryPolicy(
        failure_category="provider_error",
        recoverable=True,
        action="fallback_slot_and_verify",
        preferred_escalation_slot="model.advanced",
        reuse_valid_tool_outputs=True,
        require_reverification=True,
        rationale="Transient provider error; attempt escalation to advanced slot if endpoint differs or remained healthy.",
    ),
}


def resolve_failure_recovery_policy(failure_category: str) -> FailureRecoveryPolicy:
    """Return the declared FailureRecoveryPolicy for any category."""
    return FAILURE_RECOVERY_MATRIX.get(
        failure_category,
        FAILURE_RECOVERY_MATRIX["low_confidence"],
    )


def classify_failure_category(
    *,
    stopping_reason_code: str,
    error_categories: list[str],
    verifications: list[VerificationCheckResult],
    missing_evidence: list[str],
    termination_reason: str | None = None,
) -> str:
    """Classify runtime verification and execution errors into one canonical failure category."""
    if termination_reason == "budget_exhausted" or stopping_reason_code == "budget_exhausted":
        return "budget_exhausted"
    if "truncated_response" in error_categories or stopping_reason_code == "truncated_response":
        return "truncated_response"
    if "content_filtered" in error_categories:
        return "content_filtered"
    if "unsupported_modality" in error_categories:
        return "unsupported_modality"
    if "invalid_input" in error_categories:
        return "invalid_input"
    for cat in (
        "rate_limited",
        "auth_error",
        "unreachable",
        "timeout",
        "unconfigured",
        "model_unavailable",
    ):
        if cat in error_categories:
            return cat
    if missing_evidence or stopping_reason_code == "missing_required_evidence":
        return "missing_document_evidence"
    if any(
        check.check_type == "structured_json" and check.passed is False
        for check in verifications
    ):
        return "invalid_json"
    if any(
        check.check_type == "citation" and check.passed is False
        for check in verifications
    ):
        return "missing_document_evidence"
    if "provider_error" in error_categories:
        return "provider_error"
    return "low_confidence"


def determine_assurance_state(
    *,
    final_answer: str | None,
    verifications: list[VerificationCheckResult],
    missing_evidence: list[str],
    has_active_truncation: bool = False,
) -> AssuranceState:
    if missing_evidence:
        return "insufficient_evidence"
    if final_answer is None or not final_answer.strip():
        return "failed"
    if has_active_truncation:
        return "unverified"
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
    has_active_truncation: bool = False,
) -> tuple[bool, str]:
    if missing_evidence:
        return True, "missing_required_evidence"
    if has_active_truncation:
        return True, "truncated_response"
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
