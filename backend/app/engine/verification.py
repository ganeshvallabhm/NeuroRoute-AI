"""Task-specific verification checks across arithmetic, citations, JSON, vision, and verifier."""

import json
import re
from typing import Any

from app.engine.estimator import ComplexityAnalysisOutput
from app.schemas.infer import EvidenceCitation, VerificationCheckResult

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _extract_json_candidate(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3:
            return "\n".join(lines[1:-1]).strip()
    return stripped


def run_task_verifications(
    *,
    analysis: ComplexityAnalysisOutput,
    outputs: dict[str, dict[str, Any]],
    final_answer: str | None,
) -> tuple[list[VerificationCheckResult], list[EvidenceCitation], list[str]]:
    """Evaluate observable verification signals and extract valid citations."""
    checks: list[VerificationCheckResult] = []
    citations: list[EvidenceCitation] = []
    missing_evidence: list[str] = []

    # 1. Arithmetic deterministic verification
    calc_outputs = [v for k, v in outputs.items() if k.startswith("calc") and "formatted_result" in v]
    if calc_outputs:
        calc_out = calc_outputs[-1]
        expected_str = str(calc_out["formatted_result"])
        if final_answer is None:
            checks.append(
                VerificationCheckResult(
                    check_name="deterministic_arithmetic",
                    check_type="deterministic",
                    passed=False,
                    details="Calculator produced a value, but no final answer was generated.",
                    is_independent=True,
                )
            )
        elif final_answer.strip() == expected_str:
            checks.append(
                VerificationCheckResult(
                    check_name="deterministic_arithmetic",
                    check_type="deterministic",
                    passed=True,
                    details=f"AST calculator deterministically evaluated '{calc_out['expression']}' = {expected_str}.",
                    is_independent=False,
                )
            )
        else:
            matched = expected_str in final_answer
            checks.append(
                VerificationCheckResult(
                    check_name="arithmetic_answer_consistency",
                    check_type="deterministic",
                    passed=matched,
                    details=(
                        f"Final answer includes deterministic calculator result {expected_str}."
                        if matched
                        else f"Final answer does not contain deterministic calculator result {expected_str}."
                    ),
                    is_independent=True,
                )
            )

    # 2. Document-grounding & citation verification
    ret_outputs = [v for k, v in outputs.items() if k.startswith("retrieve") and "hits" in v]
    if ret_outputs:
        latest_ret = ret_outputs[-1]
        hits = latest_ret.get("hits") or []
        for h in hits:
            citations.append(
                EvidenceCitation(
                    document_id=h["document_id"],
                    chunk_id=h["chunk_id"],
                    source_filename=h["source_filename"],
                    page_number=h.get("page_number"),
                    relevance_score=float(h["score"]),
                    excerpt=h["excerpt"],
                )
            )
        if not hits:
            missing_evidence.append("No relevant passages retrieved from indexed documents.")
            checks.append(
                VerificationCheckResult(
                    check_name="retrieval_evidence_presence",
                    check_type="citation",
                    passed=False,
                    details=latest_ret.get("empty_reason") or "Zero passages retrieved.",
                    is_independent=True,
                )
            )
        elif final_answer:
            ans_tokens = set(_TOKEN_RE.findall(final_answer.lower()))
            ev_tokens = set(_TOKEN_RE.findall(" ".join(h["excerpt"].lower() for h in hits)))
            overlap = len(ans_tokens & ev_tokens)
            grounded = overlap >= 2 or (len(ans_tokens) <= 4 and overlap >= 1)
            checks.append(
                VerificationCheckResult(
                    check_name="citation_lexical_grounding",
                    check_type="citation",
                    passed=grounded,
                    details=(
                        f"Retrieved {len(hits)} passage(s) with {overlap} overlapping lexical terms "
                        "(lexical overlap does not prove semantic entailment)."
                    ),
                    is_independent=True,
                )
            )

    # 3. Structured JSON output check
    if analysis.structured_output_requested and final_answer is not None:
        candidate = _extract_json_candidate(final_answer)
        try:
            json.loads(candidate)
            checks.append(
                VerificationCheckResult(
                    check_name="structured_json_schema",
                    check_type="structured_json",
                    passed=True,
                    details="Final answer is valid JSON.",
                    is_independent=True,
                )
            )
        except ValueError as exc:
            checks.append(
                VerificationCheckResult(
                    check_name="structured_json_schema",
                    check_type="structured_json",
                    passed=False,
                    details=f"Expected structured JSON output, but parsing failed: {exc}",
                    is_independent=True,
                )
            )

    # 4. Vision structural check
    vis_outputs = [v for k, v in outputs.items() if k.startswith("vision") and "image_format" in v]
    if vis_outputs:
        v_out = vis_outputs[-1]
        ok = bool(v_out.get("response")) and v_out.get("width", 0) >= 1
        checks.append(
            VerificationCheckResult(
                check_name="vision_structural_check",
                check_type="vision_structural",
                passed=ok,
                details=(
                    f"Validated {v_out.get('image_format')} ({v_out.get('width')}x{v_out.get('height')}). "
                    "Visual semantic accuracy cannot be independently verified without ground-truth labels."
                ),
                is_independent=False,
            )
        )

    # 5. Heuristic model verifier pass
    ver_outputs = [v for k, v in outputs.items() if k.startswith("verify") and "verdict_text" in v]
    if ver_outputs:
        ver_out = ver_outputs[-1]
        checks.append(
            VerificationCheckResult(
                check_name="model_verifier_pass",
                check_type="heuristic_model",
                passed=ver_out.get("verified_flag"),
                details=(
                    f"Heuristic verifier ({ver_out.get('model_id')}): {ver_out.get('verdict_text', '')[:200]} "
                    "(model agreement is heuristic, not proof of correctness)."
                ),
                is_independent=False,
            )
        )

    return checks, citations, missing_evidence
