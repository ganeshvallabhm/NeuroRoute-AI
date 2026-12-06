# Failure-Aware Escalation & Bounded Truncation Recovery Architecture

This document explains NeuroRoute AI's **Priority 1** and **Priority 2** inference reliability upgrades (`backend/app/engine/dag.py`, `executor.py`, `stopping.py`, `orchestrator.py`, `schemas/infer.py`).

---

## 1. Root Cause of Historical `MAX_TOKENS` Truncation (`af7d62d5e302`)

1. Reasoning-capable Gemini 3 models (`gemini-3-flash-preview` and non-lite reasoning models) deduct `thoughtsTokenCount` directly from `maxOutputTokens` inside `GenerateContentResponse`.
2. Previously, `allocate_output_budget` gave `standard_reasoning` (`balanced`) a fixed `max_tokens=512` ceiling while `select_reasoning_effort` picked `reasoning_effort="medium"`. When the model emitted ~465–488 thinking tokens, almost nothing remained for the visible answer, hitting `finishReason="MAX_TOKENS"`.
3. Worse, the pre-upgrade escalation loop called `allocate_output_budget` and `select_reasoning_effort` with unchanged arguments on `model.advanced`, re-sending `512` + `"medium"` and repeating truncation.

---

## 2. Thinking-Aware Allocation & Bounded Truncation Recovery

- **`is_thinking_capable_model(provider, model_id)` & `allocate_output_budget(...)` (`dag.py`)**:
  - Reserves dedicated thinking-overhead headroom (`+256` for `low`, `+512` for `medium`, `+768` for `high`) for thinking-capable models on top of larger visible floors (`640`/`768` balanced for `standard_reasoning`/`compound_multitool`).
  - Uses `reasoning_effort="low"` for initial `balanced` `standard_reasoning` queries so routine multi-sentence synthesis does not overspend thinking tokens.
- **`adapt_budget_for_truncation(...)` (`dag.py`)**:
  - Doubles or adds `+512` (`+128` for verifier) tokens within remaining token budget and steps down reasoning effort (`high -> medium -> low -> minimal`).
  - Returns `changed=False` cleanly if remaining budget cannot expand tokens and effort is already `"minimal"`, avoiding wasted duplicate calls.
- **Explicit Separation in `executor.py`**:
  - `MAX_TOKENS` / `LENGTH` -> `error_category="truncated_response"` (recoverable).
  - `CONTENT_FILTER` / `SAFETY` -> `error_category="content_filtered"` (terminal; never retried via token expansion).
- **Strict Assurance Integrity**:
  - Truncated non-superseded outputs are rejected by `determine_assurance_state(..., has_active_truncation=True)`, never receive `assurance_state="verified"`, and never report `execution_status="completed"`.

---

## 3. Unified `FAILURE_RECOVERY_MATRIX` (`stopping.py`)

`classify_failure_category(...)` maps active node errors, verification failures, and missing evidence into ten core recovery policies:

| Failure Category | Recoverable? | Escalation Action | Tool Output Reuse | Special Constraint |
| --- | --- | --- | --- | --- |
| `truncated_response` | Yes | `expand_budget_and_lower_reasoning` | Yes | Never repeat identical `(component, max_tokens, reasoning_effort)` |
| `invalid_json` | Yes | `escalate_with_strict_json_repair` | Yes | Forces `temperature=0.0` + schema-only instruction |
| `missing_document_evidence` | Yes | `relax_retrieval_threshold_and_resynthesize` | Reuses calc/vision; relaxes retrieval (`top_k=6/8`, `min_score=0.01`) | Halts cleanly after one relaxed retrieval attempt if evidence stays missing |
| `low_confidence` | Yes | `escalate_to_stronger_slot_and_verify` | Yes | Verifies escalated answer when model call budget allows |
| `unsupported_modality` | **No** | `halt_unsupported_modality` | Yes | Immediate honest termination; no text guessing |
| `timeout` | Conditional | `fallback_slot_or_compact_retry` | Yes | Moves to `model.advanced` or compact `"minimal"` effort; never duplicates |
| `auth_error` | Independent only | `fallback_independent_provider_only` | Yes | Blocked by `failed_provider_endpoints` on same `(provider, base_url)` |
| `rate_limited` | Independent only | `fallback_independent_provider_or_halt` | Yes | Zero retry on exhausted endpoint |
| `invalid_input` | **No** | `halt_invalid_input` | No | Zero wasted escalations on deterministic bad inputs |
| `budget_exhausted` | **No** | `halt_budget_exhausted` | Yes | Preserves completed intermediate results |
| `content_filtered` | **No** | `halt_content_filtered` | Yes | Immediate halt on policy safety filter |

---

## 4. Strategy Fingerprinting & Audit Trace (`orchestrator.py`)

Every escalation evaluates `_strategy_fingerprint(...)` against `attempted_strategies: set[tuple[...]]` **before** reserving an escalation budget unit. Completed upstream tool nodes (`calc_*`, `retrieve_*`, `vision_*`) are preserved in `preserved_deps` and surfaced in both `EscalationEventDTO` and `StrategyTransitionDTO`:

- `attempt`
- `previous_strategy`
- `failure_reason` / `failure_category`
- `new_strategy`
- `escalation_reason`
- `reused_node_ids`
- `remaining_budget`
- `outcome`
