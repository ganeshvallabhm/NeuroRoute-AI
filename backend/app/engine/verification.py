"""Task-specific verification checks across arithmetic, citations, JSON, vision, and verifier."""

import json
import re
import math
from typing import Any

from app.engine.estimator import ComplexityAnalysisOutput
from app.schemas.infer import EvidenceCitation, VerificationCheckResult

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _extract_json_candidate(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped


def run_task_verifications(
    *,
    analysis: ComplexityAnalysisOutput,
    outputs: dict[str, dict[str, Any]],
    final_answer: str | None,
    answer_candidate_id: str | None = None,
    graph_revision: int = 0,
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
            def _numbers(text: str) -> list[float]:
                values: list[float] = []
                for token in re.findall(
                    r"(?<![\w])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\w])",
                    text,
                ):
                    normalized = token.replace(",", "")
                    try:
                        value = float(normalized)
                        if math.isfinite(value):
                            values.append(value)
                    except ValueError:
                        continue
                return values

            expected = float(calc_out["result"]) if "result" in calc_out else None
            answer_numbers = _numbers(final_answer)
            matched = (
                expected is not None
                and any(
                    math.isclose(
                        value,
                        expected,
                        rel_tol=1e-9,
                        abs_tol=1e-9,
                    )
                    for value in answer_numbers
                )
            )
            checks.append(
                VerificationCheckResult(
                    check_name="arithmetic_answer_consistency",
                    check_type="deterministic",
                    passed=matched,
                    details=(
                        f"Final answer contains a complete numeric value equal to {expected_str}."
                        if matched
                        else f"Final answer does not contain a complete numeric value equal to {expected_str}."
                    ),
                    is_independent=True,
                    answer_candidate_id=answer_candidate_id,
                    graph_revision=graph_revision,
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
            ans_lower = final_answer.lower()
            explicit_abstention = any(
                phrase in ans_lower
                for phrase in (
                    "insufficient evidence",
                    "not provided in the",
                    "not specified in the",
                    "cannot be determined from the",
                )
            )
            if explicit_abstention:
                missing_evidence.append(
                    "Model abstained cleanly because retrieved passages do not contain the requested fact."
                )
                checks.append(
                    VerificationCheckResult(
                        check_name="citation_abstention_alignment",
                        check_type="citation",
                        passed=True,
                        details="Model explicitly abstained rather than inventing an unsupported claim.",
                        is_independent=True,
                        answer_candidate_id=answer_candidate_id,
                        graph_revision=graph_revision,
                    )
                )
            else:
                stopwords = {"the","a","an","is","are","of","to","in","and","or","for","with","on","at","it","as"}
                ans_tokens = set(_TOKEN_RE.findall(ans_lower)) - stopwords
                ev_tokens = set(_TOKEN_RE.findall(" ".join(h["excerpt"].lower() for h in hits))) - stopwords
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

    # 3. Structured JSON output check (strict raw JSON parsing; no markdown wrapper loophole)
    if (
        analysis.structured_output_requested
        and getattr(analysis, "structured_output_format", "text") == "json"
        and final_answer is not None
    ):
        raw_candidate = final_answer.strip()
        try:
            json.loads(raw_candidate)
            checks.append(
                VerificationCheckResult(
                    check_name="structured_json_syntax",
                    check_type="structured_json",
                    passed=True,
                    details="Final answer is valid raw JSON.",
                    is_independent=True,
                )
            )
        except ValueError as exc:
            fenced_note = (
                " Expected raw JSON without markdown code fences."
                if raw_candidate.startswith("```")
                else ""
            )
            checks.append(
                VerificationCheckResult(
                    check_name="structured_json_syntax",
                    check_type="structured_json",
                    passed=False,
                    details=f"Expected structured JSON output, but parsing failed: {exc}.{fenced_note}",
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
    if final_answer is not None:
        ver_outputs = [
            v for v in ver_outputs
            if v.get("candidate_answer") is None or v.get("candidate_answer") == final_answer
        ]
    if ver_outputs:
        ver_out = ver_outputs[-1]
        verdict_text = str(ver_out.get("verdict_text") or "").strip()
        normalized_verdict = verdict_text.upper()
        if re.search(r"^\s*(PASS|VERIFIED|CORRECT)\b", normalized_verdict):
            parsed_verdict: bool | None = True
        elif re.search(r"^\s*(FAIL|REJECT|INCORRECT)\b", normalized_verdict):
            parsed_verdict = False
        else:
            parsed_verdict = None
        checks.append(
            VerificationCheckResult(
                check_name="model_verifier_pass",
                check_type="heuristic_model",
                passed=parsed_verdict,
                details=(
                    f"Heuristic verifier ({ver_out.get('model_id')}): "
                    f"{'explicit PASS' if parsed_verdict is True else ('explicit FAIL' if parsed_verdict is False else 'malformed or missing verdict')} "
                    f"{verdict_text[:200]} "
                    "(model agreement is heuristic, not proof of correctness)."
                ),
                is_independent=False,
            )
        )

    return checks, citations, missing_evidence
