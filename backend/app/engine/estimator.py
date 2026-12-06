"""Explainable deterministic heuristic complexity and modality estimator."""

import re
import time
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.components.base import BaseComponent
from app.tools.calculator import CalculatorValidationError, evaluate_expression

ComplexityBand = Literal[
    "trivial_lookup",
    "focused_single_tool",
    "standard_reasoning",
    "compound_multitool",
    "deep_multimodal_synthesis",
]

_MATH_KEYWORDS = frozenset(
    {
        "calculate",
        "compute",
        "multiply",
        "divide",
        "subtract",
        "sum",
        "total",
        "percentage",
        "percent",
        "ratio",
        "average",
        "mean",
        "arithmetic",
        "equation",
        "square root",
    }
)
_DOC_KEYWORDS = frozenset(
    {
        "document",
        "documents",
        "uploaded",
        "file",
        "pdf",
        "txt",
        "report",
        "manual",
        "policy",
        "passage",
        "section",
        "according to",
        "based on the",
        "in the text",
        "cite",
        "citation",
        "source",
    }
)
_VISION_KEYWORDS = frozenset(
    {
        "image",
        "photo",
        "picture",
        "screenshot",
        "diagram",
        "chart",
        "figure",
        "visual",
        "shown in",
    }
)
_STRUCTURED_KEYWORDS = frozenset(
    {
        "json",
        "yaml",
        "csv",
        "table",
        "markdown table",
        "schema",
        "bullet",
        "bullets",
        "numbered list",
        "structured",
    }
)
_REASONING_KEYWORDS = frozenset(
    {
        "compare",
        "contrast",
        "trade-off",
        "tradeoff",
        "analyze",
        "analyse",
        "synthesize",
        "evaluate",
        "step by step",
        "step-by-step",
        "explain why",
        "justify",
        "pros and cons",
        "architecture",
        "derive",
    }
)
_VERIFICATION_KEYWORDS = frozenset(
    {
        "verify",
        "double-check",
        "double check",
        "fact-check",
        "fact check",
        "prove",
        "validate",
        "audit",
        "accurate",
        "exact",
    }
)
_AMBIGUOUS_PRONOUNS = frozenset({"it", "this", "that", "they", "them", "these", "those"})
_MATH_BOILERPLATE_RE = re.compile(
    r"\b(?:calculate|compute|evaluate|find|what|is|solve|please|exact|exactly|verify|value|result|of|the)\b",
    flags=re.IGNORECASE,
)


_NUM_TOKEN_RE = r"-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_NL_REJECTION_TERMS = re.compile(
    r"\b(?:usd|eur|inr|gbp|dollars?|euros?|per|each|seat|seats|cost|price|rate|tax|discount|interest|"
    r"profit|loss|speed|distance|age|older|younger|years?|months?|days?|if|when|while|suppose|assume|assuming|"
    r"explain|why|compare|analyze|analyse|according|document|report|policy|uploaded|pdf|image|picture|photo|"
    r"json|yaml|csv|table|bullets|above|previous|step|then|difference|between|remainder)\b",
    flags=re.IGNORECASE,
)
_NL_BOILERPLATE_PREFIX_RE = re.compile(
    r"^(?:please\s+)?(?:(?:can|could)\s+you\s+)?(?:calculate|compute|evaluate|find|what\s+is|what's|tell\s+me|solve)\s*(?:the\s+(?:value|result)\s+of\s+)?",
    flags=re.IGNORECASE,
)


def remaining_non_math_words(
    query: str,
    extracted_expr: str,
    matched_span: str | None = None,
) -> list[str]:
    """Return meaningful non-math topic words left after stripping math expression/span and boilerplate."""
    lowered = query.lower()
    span = matched_span.lower() if matched_span else extracted_expr.lower()
    if span and span in lowered:
        remainder = lowered.replace(span, " ", 1)
    else:
        remainder = lowered.replace(extracted_expr.lower(), " ", 1)
    remainder = _MATH_BOILERPLATE_RE.sub(" ", remainder)
    return re.findall(r"[A-Za-z0-9]+", remainder)


def _normalize_math_candidate(candidate: str) -> str:
    return re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", candidate.strip())


def _extract_nl_arithmetic_expression(text: str) -> tuple[str, str] | None:
    """Conservatively convert unambiguous standalone NL arithmetic into an AST-validated expression."""
    stripped = text.strip()
    if not stripped or len(stripped) > 220:
        return None
    if any(ch in stripped for ch in ("$", "€", "£", "₹", ";", "\n", "\r", "'", '"', "=", "[", "]", "{", "}", "\\", "`")):
        return None
    if re.search(r"__|import\s*\(|eval\s*\(|exec\s*\(|open\s*\(", stripped, flags=re.IGNORECASE):
        return None
    if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", stripped) or re.search(
        r"\b\d{3}-\d{3}-\d{4}\b|\b\d{10,}\b|[A-Za-z]+-\d{2,}-\d+",
        stripped,
    ):
        return None
    if _NL_REJECTION_TERMS.search(stripped):
        return None
    words_lower = set(re.findall(r"[a-z]+", stripped.lower()))
    if words_lower & _AMBIGUOUS_PRONOUNS:
        return None
    if re.search(r"[!?]\s+\S", stripped) or re.search(r"(?<!\d)\.(?!\d)\s+\S", stripped):
        return None

    core = _NL_BOILERPLATE_PREFIX_RE.sub("", stripped).rstrip("?.! ").strip()
    if not core:
        return None

    def _valid(compiled: str, span: str) -> tuple[str, str] | None:
        normalized = _normalize_math_candidate(compiled)
        try:
            evaluate_expression(normalized)
            return normalized, span
        except CalculatorValidationError:
            return None

    def _parse_num_list(list_fragment: str) -> list[str] | None:
        cleaned = re.sub(r"\s*,\s*(?:and\s+)?|\s+and\s+", "|", list_fragment.strip())
        parts = [p.strip() for p in cleaned.split("|") if p.strip()]
        if len(parts) < 2:
            return None
        nums: list[str] = []
        for part in parts:
            if not re.fullmatch(_NUM_TOKEN_RE, part):
                return None
            nums.append(_normalize_math_candidate(part))
        return nums

    # 1. Percentage: "15 percent of 2400" / "15% of 2400"
    m = re.fullmatch(rf"({_NUM_TOKEN_RE})\s*(?:%|percent)\s+of\s+({_NUM_TOKEN_RE})", core, flags=re.IGNORECASE)
    if m:
        p, x = _normalize_math_candidate(m.group(1)), _normalize_math_candidate(m.group(2))
        return _valid(f"({x}) * ({p} / 100)", core)

    # 2. Division
    for pat in (
        rf"divide\s+({_NUM_TOKEN_RE})\s+by\s+({_NUM_TOKEN_RE})",
        rf"({_NUM_TOKEN_RE})\s+divided\s+by\s+({_NUM_TOKEN_RE})",
        rf"(?:the\s+)?quotient\s+of\s+({_NUM_TOKEN_RE})\s+and\s+({_NUM_TOKEN_RE})",
        rf"(?:the\s+)?ratio\s+of\s+({_NUM_TOKEN_RE})\s+to\s+({_NUM_TOKEN_RE})",
    ):
        m = re.fullmatch(pat, core, flags=re.IGNORECASE)
        if m:
            a, b = _normalize_math_candidate(m.group(1)), _normalize_math_candidate(m.group(2))
            return _valid(f"{a} / {b}", core)

    # 3. Multiplication
    for pat in (
        rf"multiply\s+({_NUM_TOKEN_RE})\s+by\s+({_NUM_TOKEN_RE})",
        rf"({_NUM_TOKEN_RE})\s+(?:multiplied\s+by|times)\s+({_NUM_TOKEN_RE})",
    ):
        m = re.fullmatch(pat, core, flags=re.IGNORECASE)
        if m:
            a, b = _normalize_math_candidate(m.group(1)), _normalize_math_candidate(m.group(2))
            return _valid(f"{a} * {b}", core)

    m = re.fullmatch(r"(?:the\s+)?product\s+of\s+(.+)", core, flags=re.IGNORECASE)
    if m:
        nums = _parse_num_list(m.group(1))
        if nums:
            expr = f"({' * '.join(nums)})" if len(nums) > 2 else f"{nums[0]} * {nums[1]}"
            return _valid(expr, core)

    # 4. Subtraction (argument order strictly preserved!)
    m = re.fullmatch(rf"subtract\s+({_NUM_TOKEN_RE})\s+from\s+({_NUM_TOKEN_RE})", core, flags=re.IGNORECASE)
    if m:
        subtrahend, minuend = _normalize_math_candidate(m.group(1)), _normalize_math_candidate(m.group(2))
        return _valid(f"{minuend} - {subtrahend}", core)

    m = re.fullmatch(rf"({_NUM_TOKEN_RE})\s+minus\s+({_NUM_TOKEN_RE})", core, flags=re.IGNORECASE)
    if m:
        a, b = _normalize_math_candidate(m.group(1)), _normalize_math_candidate(m.group(2))
        return _valid(f"{a} - {b}", core)

    # 5. Addition / Sum / Total
    for pat in (
        r"(?:the\s+)?(?:sum|total)\s+of\s+(.+)",
        r"add\s+(.+)",
    ):
        m = re.fullmatch(pat, core, flags=re.IGNORECASE)
        if m:
            frag = re.sub(r"\s+to\s+", " and ", m.group(1), flags=re.IGNORECASE) if core.lower().startswith("add ") else m.group(1)
            nums = _parse_num_list(frag)
            if nums:
                expr = f"({' + '.join(nums)})" if len(nums) > 2 else f"{nums[0]} + {nums[1]}"
                return _valid(expr, core)

    if re.fullmatch(rf"{_NUM_TOKEN_RE}(?:\s+plus\s+{_NUM_TOKEN_RE})+", core, flags=re.IGNORECASE):
        plus_nums = [_normalize_math_candidate(p) for p in re.split(r"\s+plus\s+", core, flags=re.IGNORECASE)]
        expr = f"({' + '.join(plus_nums)})" if len(plus_nums) > 2 else f"{plus_nums[0]} + {plus_nums[1]}"
        return _valid(expr, core)

    # 6. Average / Mean & Roots / Squares
    m = re.fullmatch(r"(?:the\s+)?(?:average|mean)\s+of\s+(.+)", core, flags=re.IGNORECASE)
    if m:
        nums = _parse_num_list(m.group(1))
        if nums:
            return _valid(f"(({' + '.join(nums)}) / {len(nums)})", core)

    m = re.fullmatch(rf"(?:the\s+)?square\s+root\s+of\s+({_NUM_TOKEN_RE})", core, flags=re.IGNORECASE)
    if m:
        return _valid(f"sqrt({_normalize_math_candidate(m.group(1))})", core)

    m = re.fullmatch(rf"({_NUM_TOKEN_RE})\s+squared", core, flags=re.IGNORECASE)
    if m:
        return _valid(f"pow({_normalize_math_candidate(m.group(1))}, 2)", core)

    m = re.fullmatch(rf"({_NUM_TOKEN_RE})\s+cubed", core, flags=re.IGNORECASE)
    if m:
        return _valid(f"pow({_normalize_math_candidate(m.group(1))}, 3)", core)

    return None


def _extract_math_with_span(text: str) -> tuple[str, str] | None:
    """Extract canonical arithmetic expression and matched source span."""
    stripped = text.strip()
    if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", stripped):
        return None
    if re.search(r"\b\d{3}-\d{3}-\d{4}\b|\b\d{10,}\b|[A-Za-z]+-\d{2,}-\d+", stripped):
        return None

    lower = stripped.lower()
    raw_candidate = re.sub(r"^(?:calculate|compute|evaluate|find|what\s+is|solve)\s*:?\s*", "", lower)
    raw_candidate = raw_candidate.rstrip("?. ").strip()
    candidate = _normalize_math_candidate(raw_candidate)

    if candidate:
        try:
            evaluate_expression(candidate)
            return candidate, raw_candidate
        except CalculatorValidationError:
            pass

    atom = r"(?:\([^()\n]+\)|(?:sqrt|pow|abs|round|min|max|floor|ceil|log|log10|exp)\s*\([^()\n]+\)|-?\d[\d,]*(?:\.\d+(?:[eE][+-]?\d+)?)?)"
    chain_pattern = re.compile(
        rf"{atom}(?:\s*(?:\*\*|//|[+\-*/%])\s*{atom})+",
        re.IGNORECASE,
    )
    match = chain_pattern.search(stripped)
    if match:
        candidate = _normalize_math_candidate(match.group(0))
        try:
            evaluate_expression(candidate)
            return candidate, match.group(0)
        except CalculatorValidationError:
            return None

    return _extract_nl_arithmetic_expression(stripped)


def _safe_extract_math_expression(text: str) -> str | None:
    """Extract one complete arithmetic expression without treating dates or identifiers as math."""
    res = _extract_math_with_span(text)
    return res[0] if res is not None else None


class DecisionFactor(BaseModel):
    """Single explainable heuristic rule contribution."""

    signal: str
    matched: bool
    weight: float
    explanation: str


class ComplexityAnalysisInput(BaseModel):
    """Input schema for heuristic request complexity and modality estimation."""

    query: str = Field(min_length=1, max_length=8000)
    has_image: bool = False
    document_ids: list[str] | None = Field(default=None, max_length=50)
    available_document_count: int = Field(default=0, ge=0)
    require_structured_output: bool | None = None


class ComplexityAnalysisOutput(BaseModel):
    """Structured explainable complexity and capability analysis result."""

    query: str
    estimator_type: Literal["heuristic_rules_v1"] = "heuristic_rules_v1"
    is_trained_ml_model: bool = False
    complexity_score: float = Field(ge=0.0, le=1.0)
    complexity_band: ComplexityBand
    detected_task_types: list[str]
    required_capabilities: list[str]
    suggested_components: list[str]
    extracted_math_expression: str | None = None
    matched_math_span: str | None = None
    expression_coverage: float = Field(default=1.0, ge=0.0, le=1.0)
    verification_required: bool
    verification_reasons: list[str]
    ambiguity_detected: bool
    structured_output_requested: bool
    structured_output_format: Literal[
        "text",
        "json",
        "yaml",
        "csv",
        "table",
        "bullets",
        "numbered_list",
    ] = "text"
    available_document_count: int
    decision_factors: list[DecisionFactor]
    known_limitations: list[str]
    duration_ms: float


def _contains_any_phrase(lower_text: str, phrases: frozenset[str]) -> list[str]:
    hits: list[str] = []
    for phrase in sorted(phrases):
        if " " in phrase or "-" in phrase:
            if phrase in lower_text:
                hits.append(phrase)
        elif re.search(rf"\b{re.escape(phrase)}\b", lower_text):
            hits.append(phrase)
    return hits


def analyze_request_complexity(parsed: ComplexityAnalysisInput) -> ComplexityAnalysisOutput:
    """Analyze query complexity, modality, tools, and verification via deterministic rules."""
    start = time.monotonic()
    text = parsed.query.strip()
    lower = text.lower()
    words = re.findall(r"[a-zA-Z0-9_]+", lower)
    word_count = len(words)
    char_count = len(text)
    question_marks = text.count("?")

    factors: list[DecisionFactor] = []
    score = 0.05  # Base score

    # 1. Query length & multi-clause indicators
    length_weight = 0.0
    if word_count >= 35 or char_count >= 220:
        length_weight = 0.18
        length_msg = f"Long query ({word_count} words, {char_count} chars) suggests multi-part intent."
    elif word_count >= 14 or char_count >= 85:
        length_weight = 0.08
        length_msg = f"Moderate query length ({word_count} words)."
    else:
        length_msg = f"Short query ({word_count} words)."
    score += length_weight
    factors.append(
        DecisionFactor(
            signal="query_length",
            matched=length_weight > 0,
            weight=length_weight,
            explanation=length_msg,
        )
    )

    # 2. Mathematical intent & candidate expression extraction
    math_pair = _extract_math_with_span(text)
    extracted_expr = math_pair[0] if math_pair is not None else None
    matched_math_span = math_pair[1] if math_pair is not None else None
    expression_coverage = 1.0
    if extracted_expr:
        remainder_words = remaining_non_math_words(
            text,
            extracted_expr,
            matched_span=matched_math_span,
        )
        math_chars = len(matched_math_span or extracted_expr)
        expression_coverage = round(
            math_chars / max(1, math_chars + len(" ".join(remainder_words))),
            4,
        )
    math_hits = _contains_any_phrase(lower, _MATH_KEYWORDS)
    math_needed = bool(extracted_expr or math_hits)
    math_weight = 0.16 if extracted_expr else (0.12 if math_hits else 0.0)
    score += math_weight
    factors.append(
        DecisionFactor(
            signal="mathematical_intent",
            matched=math_needed,
            weight=math_weight,
            explanation=(
                f"Detected arithmetic expression '{extracted_expr}'."
                if extracted_expr
                else (
                    f"Detected math terms: {', '.join(math_hits)}."
                    if math_hits
                    else "No explicit mathematical operators or calculation keywords detected."
                )
            ),
        )
    )

    # 3. Document-grounding intent & available uploaded documents
    doc_hits = _contains_any_phrase(lower, _DOC_KEYWORDS)
    # "source" and "policy" are ordinary words unless they accompany explicit grounding intent.
    doc_hits = [hit for hit in doc_hits if hit not in {"source", "policy"} or re.search(
        r"\b(?:according to|based on|from|in)\s+(?:the\s+)?(?:uploaded\s+)?(?:source|policy)\b",
        lower,
    ) is not None]
    has_explicit_doc_ids = bool(parsed.document_ids)
    docs_available = parsed.available_document_count > 0 or has_explicit_doc_ids
    explicit_doc_cue = bool(re.search(
        r"\b(?:according to|based on)\b.{0,40}\b(?:uploaded\s+document|provided\s+document|the\s+document)\b"
        r"|(?:uploaded|provided)\s+(?:document|documents|file|pdf)\b",
        lower,
    ))
    doc_needed = has_explicit_doc_ids or explicit_doc_cue or (bool(doc_hits) and docs_available)
    doc_weight = 0.22 if (doc_needed and docs_available) else (0.14 if doc_needed else 0.0)
    score += doc_weight
    factors.append(
        DecisionFactor(
            signal="document_grounding",
            matched=doc_needed,
            weight=doc_weight,
            explanation=(
                f"Document grounding indicated (explicit_ids={has_explicit_doc_ids}, "
                f"keywords={doc_hits}, available_docs={parsed.available_document_count})."
                if doc_needed
                else f"No document grounding requested (available_docs={parsed.available_document_count})."
            ),
        )
    )

    # 4. Vision modality
    vision_hits = _contains_any_phrase(lower, _VISION_KEYWORDS)
    vision_needed = parsed.has_image or bool(vision_hits)
    vision_weight = 0.24 if parsed.has_image else (0.12 if vision_hits else 0.0)
    score += vision_weight
    factors.append(
        DecisionFactor(
            signal="vision_modality",
            matched=vision_needed,
            weight=vision_weight,
            explanation=(
                "Image input attached; vision processing required."
                if parsed.has_image
                else (
                    f"Visual reference keywords detected ({', '.join(vision_hits)}) without image attachment."
                    if vision_hits
                    else "Text-only request (no image input)."
                )
            ),
        )
    )

    # 5. Structured output formatting
    struct_hits = _contains_any_phrase(lower, _STRUCTURED_KEYWORDS)
    if re.search(r"\bjson\b", lower):
        structured_output_format: Literal[
            "text", "json", "yaml", "csv", "table", "bullets", "numbered_list"
        ] = "json"
    elif re.search(r"\byaml\b", lower):
        structured_output_format = "yaml"
    elif re.search(r"\bcsv\b", lower):
        structured_output_format = "csv"
    elif re.search(r"\b(?:markdown\s+)?table\b", lower):
        structured_output_format = "table"
    elif re.search(r"\bbullets?|bullet\s+list\b", lower):
        structured_output_format = "bullets"
    elif re.search(r"\bnumbered\s+list\b", lower):
        structured_output_format = "numbered_list"
    else:
        structured_output_format = "text"
    structured_requested = (
        bool(parsed.require_structured_output)
        if parsed.require_structured_output is not None
        else bool(struct_hits)
    )
    struct_weight = 0.10 if structured_requested else 0.0
    score += struct_weight
    factors.append(
        DecisionFactor(
            signal="structured_output",
            matched=structured_requested,
            weight=struct_weight,
            explanation=(
                f"Structured output requested ({', '.join(struct_hits) or 'explicit flag'})."
                if structured_requested
                else "Free-form natural language response acceptable."
            ),
        )
    )

    # 6. Multi-step reasoning indicators
    reasoning_hits = _contains_any_phrase(lower, _REASONING_KEYWORDS)
    multi_clause = question_marks > 1 or (" and " in lower and word_count >= 10)
    reasoning_needed = bool(reasoning_hits) or multi_clause
    reasoning_weight = 0.22 if reasoning_hits else (0.10 if multi_clause else 0.0)
    score += reasoning_weight
    factors.append(
        DecisionFactor(
            signal="multi_step_reasoning",
            matched=reasoning_needed,
            weight=reasoning_weight,
            explanation=(
                f"Reasoning indicators matched: {', '.join(reasoning_hits) or 'multi-clause query'}."
                if reasoning_needed
                else "Single-hop direct query."
            ),
        )
    )

    # 7. Ambiguity detection
    pronoun_hits = [w for w in words if w in _AMBIGUOUS_PRONOUNS]
    ambiguity_detected = (
        word_count <= 4
        and not math_needed
        and not parsed.has_image
        and not has_explicit_doc_ids
        and (bool(pronoun_hits) or word_count <= 2)
    )
    factors.append(
        DecisionFactor(
            signal="ambiguity",
            matched=ambiguity_detected,
            weight=0.05 if ambiguity_detected else 0.0,
            explanation=(
                "Very brief or pronoun-dependent query may require clarification or verification."
                if ambiguity_detected
                else "Query intent is sufficiently explicit."
            ),
        )
    )
    if ambiguity_detected:
        score += 0.05

    # 8. Verification requirements
    verify_hits = _contains_any_phrase(lower, _VERIFICATION_KEYWORDS)
    verification_reasons: list[str] = []
    if verify_hits:
        verification_reasons.append(f"Explicit verification terms: {', '.join(verify_hits)}")
    if doc_needed:
        verification_reasons.append("Document-grounded answers require source consistency checking.")
    if math_needed and (doc_needed or reasoning_needed):
        verification_reasons.append("Compound calculation/synthesis benefits from verification.")
    if reasoning_hits:
        verification_reasons.append("Multi-step reasoning carries elevated hallucination risk.")
    if structured_requested:
        verification_reasons.append("Structured output requires format constraint checking.")
    verification_required = len(verification_reasons) > 0
    if verification_required:
        score += 0.08
    factors.append(
        DecisionFactor(
            signal="verification_requirement",
            matched=verification_required,
            weight=0.08 if verification_required else 0.0,
            explanation=(
                "; ".join(verification_reasons)
                if verification_required
                else "Low-risk factual query does not strictly require separate verification."
            ),
        )
    )

    clamped_score = round(min(1.0, max(0.0, score)), 4)

    # Task types, capabilities, and suggested components
    task_types: list[str] = []
    capabilities: list[str] = []
    components: list[str] = []

    if parsed.has_image:
        task_types.append("vision_analysis")
        capabilities.append("multimodal_vision")
        components.append("tool.vision_handler")
    elif vision_hits:
        task_types.append("vision_referenced_missing_image")
        capabilities.append("multimodal_vision")

    if doc_needed:
        task_types.append("document_grounding")
        capabilities.append("lexical_retrieval")
        components.append("tool.tfidf_retriever")

    if math_needed:
        task_types.append("arithmetic_calculation")
        capabilities.append("deterministic_arithmetic")
        components.append("tool.calculator")

    if reasoning_needed:
        task_types.append("multi_step_reasoning")
        capabilities.append("reasoning_llm")
    elif not task_types:
        task_types.append("simple_factual_qa")
        capabilities.append("fast_inference")

    if structured_requested:
        task_types.append("structured_formatting")
        capabilities.append("structured_output")

    if ambiguity_detected:
        task_types.append("underspecified_query")

    # Select model synthesis component if non-trivial or synthesis needed
    remainder_count = (
        len(remaining_non_math_words(text, extracted_expr, matched_span=matched_math_span))
        if extracted_expr is not None
        else word_count
    )
    pure_deterministic_math = (
        extracted_expr is not None
        and not doc_needed
        and not parsed.has_image
        and not reasoning_needed
        and not structured_requested
        and remainder_count <= 2
        and word_count <= 18
    )
    if not pure_deterministic_math and not parsed.has_image:
        if reasoning_needed or (doc_needed and math_needed) or clamped_score >= 0.45:
            components.append("model.advanced")
        else:
            components.append("model.lightweight")

    if verification_required:
        capabilities.append("verification")
        components.append("model.verifier")

    # Deduplicate preserving order
    suggested_components = list(dict.fromkeys(components))

    # Granular 5-band classification (more expressive than 3 buckets)
    active_tool_modes = sum([bool(doc_needed), bool(math_needed), bool(parsed.has_image)])
    if parsed.has_image and (doc_needed or math_needed or reasoning_needed):
        band: ComplexityBand = "deep_multimodal_synthesis"
    elif active_tool_modes >= 2:
        band = "compound_multitool"
    elif reasoning_needed or clamped_score >= 0.48:
        band = "standard_reasoning"
    elif active_tool_modes == 1 or structured_requested:
        band = "focused_single_tool"
    else:
        band = "trivial_lookup"

    elapsed_ms = round((time.monotonic() - start) * 1000.0, 4)

    return ComplexityAnalysisOutput(
        query=text,
        complexity_score=clamped_score,
        complexity_band=band,
        detected_task_types=task_types,
        required_capabilities=list(dict.fromkeys(capabilities)),
        suggested_components=suggested_components,
        extracted_math_expression=extracted_expr,
        matched_math_span=matched_math_span,
        expression_coverage=expression_coverage,
        verification_required=verification_required,
        verification_reasons=verification_reasons,
        ambiguity_detected=ambiguity_detected,
        structured_output_requested=structured_requested,
        structured_output_format=structured_output_format,
        available_document_count=parsed.available_document_count,
        decision_factors=factors,
        known_limitations=[
            "Deterministic rule/keyword heuristic (not a trained ML classifier); "
            "worded math problems without operators or keywords (e.g., 'half a dozen pairs') "
            "may not trigger arithmetic extraction.",
            "Document grounding relies on explicit document_ids or lexical cues rather than "
            "semantic intent matching.",
            "Ambiguity detection is length/pronoun-based and cannot evaluate domain nuance.",
        ],
        duration_ms=elapsed_ms,
    )


class ComplexityEstimatorComponent(BaseComponent):
    """Allowlisted deterministic heuristic complexity & modality estimator."""

    component_id = "estimator.complexity"
    category = "estimator"
    name = "Heuristic Complexity & Modality Estimator"
    description = (
        "Deterministic rule-based analyzer identifying complexity score/band, math, "
        "document-grounding, vision, structured output, reasoning, and verification needs."
    )
    capabilities = ["complexity_estimation", "compound_intent_detection", "no_llm"]
    input_model = ComplexityAnalysisInput
    output_model = ComplexityAnalysisOutput
    uses_llm = False

    def __init__(self, *, timeout_seconds: float = 2.0) -> None:
        super().__init__(timeout_seconds=timeout_seconds)

    async def _run(self, parsed_input: BaseModel) -> tuple[BaseModel, dict[str, Any]]:
        assert isinstance(parsed_input, ComplexityAnalysisInput)
        output = analyze_request_complexity(parsed_input)
        return output, {"is_model_call": False}
