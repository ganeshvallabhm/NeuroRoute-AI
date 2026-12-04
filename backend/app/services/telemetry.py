"""Telemetry collection, token/thinking-token accounting, and cost separation service."""

from dataclasses import dataclass
from datetime import UTC, datetime
import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, sessionmaker

from app.adapters.base import CostStatus, TokenUsage
from app.core.config import Settings
from app.db.database import session_scope
from app.db.models import ComponentExecution, InferenceRun


@dataclass(frozen=True)
class ComponentTelemetryInput:
    """Telemetry payload recorded for a single component execution."""

    component_id: str
    component_category: str
    latency_ms: float
    status: str
    provider: str | None = None
    model_id: str | None = None
    usage: TokenUsage | None = None
    is_model_call: bool = False
    error_category: str | None = None
    error_message: str | None = None
    metadata: dict[str, Any] | None = None
    http_attempts: int = 1


def parse_pricing_table(raw_json: str) -> dict[str, dict[str, float]]:
    """Parse optional per-model pricing JSON without failing on empty strings."""
    text = raw_json.strip()
    if not text:
        return {}
    try:
        parsed = json.loads(text)
    except ValueError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    clean: dict[str, dict[str, float]] = {}
    for model_id, rates in parsed.items():
        if not isinstance(model_id, str) or not isinstance(rates, dict):
            continue
        inp = rates.get("input_per_1m")
        out = rates.get("output_per_1m")
        if isinstance(inp, (int, float)) and isinstance(out, (int, float)) and inp >= 0 and out >= 0:
            clean[model_id] = {"input_per_1m": float(inp), "output_per_1m": float(out)}
    return clean


def resolve_usage_costs(
    usage: TokenUsage | None,
    *,
    model_id: str | None,
    is_model_call: bool,
    settings: Settings,
    status: str = "success",
) -> tuple[float | None, float | None, CostStatus]:
    """Separate actual billed cost, estimated equivalent cost, and unknown cost status."""
    if not is_model_call:
        return 0.0, 0.0, "not_applicable"
    if status != "success":
        return None, None, "unknown"

    if usage is not None and usage.cost_status == "free_tier" and usage.actual_billed_cost_usd == 0.0:
        return 0.0, usage.estimated_equivalent_cost_usd, "free_tier"

    actual_billed: float | None = 0.0 if settings.neuroroute_billing_mode == "free_tier" else None
    if usage is None or not model_id:
        return actual_billed, None, "unknown"

    pricing = parse_pricing_table(settings.neuroroute_model_pricing_json)
    rates = pricing.get(model_id)
    if rates is None:
        return actual_billed, None, "unknown"

    if usage.prompt_tokens is None or usage.completion_tokens is None:
        return actual_billed, None, "unknown"

    billed_output_tokens = usage.completion_tokens + (usage.thinking_tokens or 0)
    equivalent = round(
        (usage.prompt_tokens / 1_000_000.0) * rates["input_per_1m"]
        + (billed_output_tokens / 1_000_000.0) * rates["output_per_1m"],
        8,
    )
    status: CostStatus = "free_tier" if settings.neuroroute_billing_mode == "free_tier" else "estimated"
    if settings.neuroroute_billing_mode == "paid":
        actual_billed = equivalent
    return actual_billed, equivalent, status


def _safe_sum(values: list[int | None]) -> int | None:
    present = [v for v in values if v is not None]
    return sum(present) if present else None


def _safe_sum_floats(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return round(sum(present), 8) if present else None


class TelemetryService:
    """Persists and queries execution runs, component telemetry, and token/cost totals."""

    def __init__(self, session_factory: sessionmaker[Session], settings: Settings) -> None:
        self._session_factory = session_factory
        self._settings = settings

    def record_run(
        self,
        *,
        endpoint: str,
        request_summary: str,
        status: str,
        total_latency_ms: float,
        components: list[ComponentTelemetryInput],
        complexity_tier: str | None = None,
        complexity_score: float | None = None,
        error_category: str | None = None,
        error_message: str | None = None,
    ) -> str:
        """Persist an InferenceRun and its ComponentExecution records in one transaction."""
        now = datetime.now(UTC)
        prompt_list: list[int | None] = []
        completion_list: list[int | None] = []
        thinking_list: list[int | None] = []
        total_list: list[int | None] = []
        actual_costs: list[float | None] = []
        estimated_costs: list[float | None] = []
        cost_statuses: list[CostStatus] = []

        with session_scope(self._session_factory) as session:
            run = InferenceRun(
                endpoint=endpoint,
                request_summary=request_summary[:500],
                status=status,
                complexity_tier=complexity_tier,
                complexity_score=complexity_score,
                total_latency_ms=round(total_latency_ms, 2),
                error_category=error_category,
                error_message=error_message[:500] if error_message else None,
                completed_at=now,
            )
            session.add(run)
            session.flush()

            for item in components:
                actual_cost, estimated_cost, cost_status = resolve_usage_costs(
                    item.usage,
                    model_id=item.model_id,
                    is_model_call=item.is_model_call,
                    settings=self._settings,
                    status=item.status,
                )
                in_tok = item.usage.prompt_tokens if item.usage else None
                out_tok = item.usage.completion_tokens if item.usage else None
                think_tok = item.usage.thinking_tokens if item.usage else None
                prov_total = item.usage.total_tokens if item.usage else None
                raw_usage_json = (
                    json.dumps(item.usage.raw_usage, sort_keys=True)
                    if item.usage and item.usage.raw_usage is not None
                    else None
                )
                meta_json = json.dumps(item.metadata, sort_keys=True) if item.metadata else None

                execution = ComponentExecution(
                    run_id=run.id,
                    component_id=item.component_id,
                    component_category=item.component_category,
                    provider=item.provider,
                    model_id=item.model_id,
                    latency_ms=round(item.latency_ms, 2),
                    http_attempts=item.http_attempts,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    thinking_tokens=think_tok,
                    provider_total_tokens=prov_total,
                    raw_usage_json=raw_usage_json,
                    actual_billed_cost_usd=actual_cost,
                    estimated_equivalent_cost_usd=estimated_cost,
                    cost_status=cost_status,
                    status=item.status,
                    error_category=item.error_category,
                    error_message=item.error_message[:500] if item.error_message else None,
                    metadata_json=meta_json,
                )
                session.add(execution)

                prompt_list.append(in_tok)
                completion_list.append(out_tok)
                thinking_list.append(think_tok)
                total_list.append(prov_total)
                actual_costs.append(actual_cost)
                estimated_costs.append(estimated_cost)
                cost_statuses.append(cost_status)

            run.total_prompt_tokens = _safe_sum(prompt_list)
            run.total_completion_tokens = _safe_sum(completion_list)
            run.total_thinking_tokens = _safe_sum(thinking_list)
            run.total_tokens = _safe_sum(total_list)
            run.actual_billed_cost_usd = _safe_sum_floats(actual_costs)
            run.estimated_equivalent_cost_usd = _safe_sum_floats(estimated_costs)
            if "unknown" in cost_statuses:
                run.cost_status = "unknown"
            elif "estimated" in cost_statuses:
                run.cost_status = "estimated"
            elif "free_tier" in cost_statuses:
                run.cost_status = "free_tier"
            else:
                run.cost_status = "not_applicable"

            return run.id

    def list_runs(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        status: str | None = None,
    ) -> tuple[list[InferenceRun], int]:
        """Return paginated InferenceRun rows and total matching count."""
        with self._session_factory() as session:
            base_stmt = select(InferenceRun)
            count_stmt = select(func.count(InferenceRun.id))
            if status:
                base_stmt = base_stmt.where(InferenceRun.status == status)
                count_stmt = count_stmt.where(InferenceRun.status == status)
            total = int(session.execute(count_stmt).scalar_one())
            rows = list(
                session.execute(
                    base_stmt.order_by(InferenceRun.created_at.desc()).offset(offset).limit(limit)
                ).scalars()
            )
            return rows, total

    def get_run_detail(self, run_id: str) -> InferenceRun | None:
        """Fetch an InferenceRun with its ComponentExecution and verification records."""
        with self._session_factory() as session:
            stmt = (
                select(InferenceRun)
                .where(InferenceRun.id == run_id)
                .options(
                    joinedload(InferenceRun.executions),
                    joinedload(InferenceRun.verification_events),
                )
            )
            return session.execute(stmt).unique().scalar_one_or_none()

    def get_summary(self) -> dict[str, Any]:
        """Aggregate run, component latency, token, and cost telemetry safely."""
        with self._session_factory() as session:
            runs = list(session.execute(select(InferenceRun)).scalars())
            executions = list(session.execute(select(ComponentExecution)).scalars())

        runs_by_status: dict[str, int] = {}
        for run in runs:
            runs_by_status[run.status] = runs_by_status.get(run.status, 0) + 1

        component_stats: dict[str, dict[str, Any]] = {}
        for ex in executions:
            entry = component_stats.setdefault(
                ex.component_id,
                {
                    "component_id": ex.component_id,
                    "component_category": ex.component_category,
                    "execution_count": 0,
                    "success_count": 0,
                    "error_count": 0,
                    "total_latency_ms": 0.0,
                },
            )
            entry["execution_count"] += 1
            if ex.status == "success":
                entry["success_count"] += 1
            else:
                entry["error_count"] += 1
            entry["total_latency_ms"] += ex.latency_ms

        per_component = [
            {
                "component_id": stats["component_id"],
                "component_category": stats["component_category"],
                "execution_count": stats["execution_count"],
                "success_count": stats["success_count"],
                "error_count": stats["error_count"],
                "avg_latency_ms": round(stats["total_latency_ms"] / stats["execution_count"], 2),
            }
            for stats in sorted(component_stats.values(), key=lambda x: x["component_id"])
        ]

        model_executions = [
            ex for ex in executions if ex.component_category in {"model", "verifier", "vision"}
        ]
        known_model_executions = [
            ex
            for ex in model_executions
            if ex.status == "success" and ex.cost_status != "unknown"
        ]
        unknown_model_executions = [
            ex
            for ex in model_executions
            if ex.status != "success" or ex.cost_status == "unknown"
        ]

        return {
            "total_runs": len(runs),
            "total_component_executions": len(executions),
            "runs_by_status": runs_by_status,
            "total_input_tokens": _safe_sum([ex.input_tokens for ex in executions]) or 0,
            "total_output_tokens": _safe_sum([ex.output_tokens for ex in executions]) or 0,
            "total_thinking_tokens": _safe_sum([ex.thinking_tokens for ex in executions]) or 0,
            "total_provider_reported_tokens": (
                _safe_sum([ex.provider_total_tokens for ex in executions]) or 0
            ),
            "total_actual_billed_cost_usd": _safe_sum_floats(
                [ex.actual_billed_cost_usd for ex in executions]
            ),
            "total_estimated_equivalent_cost_usd": _safe_sum_floats(
                [ex.estimated_equivalent_cost_usd for ex in executions]
            ),
            "unknown_cost_execution_count": sum(
                1 for ex in executions if ex.cost_status == "unknown"
            ),
            "cost_coverage": {
                "value": (
                    _safe_sum_floats([ex.estimated_equivalent_cost_usd for ex in executions])
                    if not unknown_model_executions
                    else None
                ),
                "known_model_calls": len(known_model_executions),
                "unknown_model_calls": len(unknown_model_executions),
                "complete": not unknown_model_executions,
            },
            "usage_missing_count": sum(
                1 for ex in model_executions
                if ex.provider_total_tokens is None
            ),
            "components": per_component,
        }
