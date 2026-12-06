"""Asynchronous DAG execution engine with dependency handling and budget enforcement."""

import asyncio
import re
from dataclasses import dataclass, field
from typing import Any

from app.components.base import ComponentExecutionResult
from app.components.registry import ComponentRegistry
from app.engine.budget import BudgetController, BudgetExceededError
from app.engine.dag import validate_workflow_graph
from app.schemas.infer import WorkflowGraph, WorkflowNodeSpec
from app.services.telemetry import ComponentTelemetryInput


def _sanitize_error(error: str | None, fallback: str) -> str:
    if not error:
        return fallback
    sanitized = " ".join(error.split())
    return sanitized[:300]


_INTERNAL_OUTPUT_REF_RE = re.compile(r"^\$([A-Za-z_][A-Za-z0-9_-]*)\.([A-Za-z_][A-Za-z0-9_]*)$")


@dataclass
class DAGExecutionState:
    """Mutable state accumulated while executing a validated DAG."""

    outputs: dict[str, dict[str, Any]] = field(default_factory=dict)
    results: dict[str, ComponentExecutionResult] = field(default_factory=dict)
    telemetry_items: list[ComponentTelemetryInput] = field(default_factory=list)
    termination_reason: str = "completed"
    warnings: list[str] = field(default_factory=list)
    failed_provider_endpoints: dict[tuple[str, str], str] = field(default_factory=dict)
    error_details: list[tuple[str, str, str]] = field(default_factory=list)
    node_error_categories: dict[str, str] = field(default_factory=dict)


def _compose_model_prompt(
    base_query: str,
    node: WorkflowNodeSpec,
    outputs: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Assemble grounded prompt for synthesis or verifier nodes from upstream outputs."""
    params = dict(node.input_params)
    for k, v in list(params.items()):
        if isinstance(v, str):
            match = _INTERNAL_OUTPUT_REF_RE.match(v)
            if match is None:
                continue
            ref_node, ref_field = match.groups()
            upstream = outputs.get(ref_node, {})
            params[k] = upstream.get(ref_field, "")

    if node.component_id in {"model.lightweight", "model.advanced"} and node.dependencies:
        sections = [f"User Question: {base_query}"]
        seen_chunks: set[str] = set()
        passages_lines: list[str] = []
        any_retrieval_dep = False
        for dep_id in node.dependencies:
            dep_out = outputs.get(dep_id, {})
            if "hits" in dep_out:
                any_retrieval_dep = True
                for h in dep_out.get("hits") or []:
                    chunk_key = str(h.get("chunk_id") or h.get("excerpt", "")[:120])
                    if chunk_key in seen_chunks:
                        continue
                    seen_chunks.add(chunk_key)
                    passages_lines.append(
                        f"- [doc={h['document_id']} chunk={h['chunk_id']} page={h.get('page_number')}]: {h['excerpt']}"
                    )
            if "formatted_result" in dep_out:
                sections.append(
                    f"Deterministic Calculator Result ({dep_out.get('expression')}): "
                    f"{dep_out.get('formatted_result')}"
                )
            if "response" in dep_out and dep_id.startswith("vision"):
                sections.append(f"Vision Analysis:\n{dep_out.get('response')}")
        if passages_lines:
            sections.insert(1, "Retrieved Passages:\n" + "\n".join(passages_lines))
        elif any_retrieval_dep:
            sections.insert(1, "Retrieved Passages: None found.")
        sections.append(
            "Answer concisely using only verified tool/retrieved facts where provided. "
            "If evidence is insufficient, state what is missing."
        )
        params["prompt"] = "\n\n".join(sections)

    if node.component_id == "model.verifier" and "evidence" not in params:
        ev_parts: list[str] = []
        ret_entries = [
            dep_out for dep_id, dep_out in outputs.items()
            if dep_id.startswith("retrieve") and dep_out.get("hits")
        ]
        if ret_entries:
            seen_ev: set[str] = set()
            ev_excerpts: list[str] = []
            for h in ret_entries[-1]["hits"]:
                chunk_key = str(h.get("chunk_id") or h.get("excerpt", "")[:120])
                if chunk_key in seen_ev:
                    continue
                seen_ev.add(chunk_key)
                ev_excerpts.append(h["excerpt"][:200])
                if len(ev_excerpts) >= 3:
                    break
            if ev_excerpts:
                ev_parts.append("; ".join(ev_excerpts))
        for dep_id, dep_out in outputs.items():
            if dep_id.startswith("calc") and "formatted_result" in dep_out:
                ev_parts.append(f"Calculator={dep_out['formatted_result']}")
            if dep_id.startswith("vision") and "response" in dep_out:
                ev_parts.append(f"Vision={str(dep_out['response'])[:300]}")
        if ev_parts:
            params["evidence"] = "\n".join(ev_parts)[:3500]

    return params


class AsyncDAGExecutor:
    """Executes validated DAGs asynchronously with parallel independent branches."""

    def __init__(self, *, registry: ComponentRegistry, max_nodes: int) -> None:
        self._registry = registry
        self._max_nodes = max_nodes

    async def execute_graph(
        self,
        *,
        graph: WorkflowGraph,
        base_query: str,
        budget: BudgetController,
        state: DAGExecutionState | None = None,
    ) -> DAGExecutionState:
        """Run all pending nodes in topological dependency order."""
        validate_workflow_graph(graph, registry=self._registry, max_nodes=self._max_nodes)
        exec_state = state or DAGExecutionState()
        node_map = {n.node_id: n for n in graph.nodes}

        while True:
            pending = [n for n in graph.nodes if n.status == "pending"]
            if not pending:
                break

            # Skip any pending node whose dependency failed/skipped/cancelled
            progressed = False
            for node in pending:
                dep_statuses = [node_map[d].status for d in node.dependencies]
                if any(s in {"failed", "skipped", "cancelled"} for s in dep_statuses):
                    node.status = "skipped"
                    node.error_message = "Skipped because upstream dependency did not complete."
                    progressed = True
                    continue
                missing_retrieval = any(
                    dep_id.startswith("retrieve")
                    and node_map[dep_id].status == "completed"
                    and not (
                        exec_state.outputs.get(dep_id, {}).get("hits")
                        or exec_state.outputs.get(dep_id, {}).get("relevant_chunks")
                    )
                    for dep_id in node.dependencies
                )
                if missing_retrieval and node.component_id.startswith("model.") and node.component_id != "model.vision":
                    node.status = "skipped"
                    node.error_message = "Skipped synthesis because required retrieval evidence is missing."
                    exec_state.warnings.append(
                        "Required document evidence was absent; model synthesis was not invoked."
                    )
                    progressed = True

            ready = [
                n
                for n in graph.nodes
                if n.status == "pending"
                and all(node_map[d].status == "completed" for d in n.dependencies)
            ]
            if not ready:
                if progressed:
                    continue
                break

            async def _run_node(node: WorkflowNodeSpec) -> None:
                component = self._registry.get(node.component_id)
                effective_params: dict[str, Any] = {}
                try:
                    effective_params = _compose_model_prompt(base_query, node, exec_state.outputs)
                    if "max_tokens" in effective_params:
                        effective_params["max_tokens"] = min(
                            int(effective_params["max_tokens"]),
                            budget.remaining_tokens(),
                        )
                        if effective_params["max_tokens"] < 1:
                            node.status = "cancelled"
                            node.error_message = "Token budget exhausted."
                            exec_state.termination_reason = "budget_exhausted"
                            exec_state.warnings.append(node.error_message)
                            return
                except Exception as exc:
                    node.status = "failed"
                    node.error_message = _sanitize_error(
                        f"Prompt composition failed: {type(exc).__name__}",
                        "Prompt composition failed.",
                    )
                    return
                if component.uses_llm:
                    try:
                        prompt_text = str(effective_params.get("prompt") or "")
                        estimated_tokens = len(prompt_text) // 4 + int(effective_params.get("max_tokens") or 256)
                        await budget.reserve_model_call(estimated_min_tokens=estimated_tokens)
                    except BudgetExceededError as exc:
                        node.status = "cancelled"
                        node.error_message = exc.reason
                        exec_state.termination_reason = "budget_exhausted"
                        exec_state.warnings.append(exc.reason)
                        return

                if budget.is_time_exceeded():
                    node.status = "cancelled"
                    node.error_message = "Execution duration budget exhausted."
                    exec_state.termination_reason = "budget_exhausted"
                    return

                node.status = "running"
                remaining_seconds = budget.remaining_seconds()
                effective_timeout = min(node.timeout_seconds, remaining_seconds)
                if effective_timeout <= 0:
                    node.status = "cancelled"
                    node.error_message = "Execution duration budget exhausted."
                    exec_state.termination_reason = "budget_exceeded"
                    return
                try:
                    result = await asyncio.wait_for(
                        component.execute(
                            effective_params,
                            timeout_seconds=effective_timeout,
                        ),
                        timeout=effective_timeout,
                    )
                except asyncio.TimeoutError:
                    result = ComponentExecutionResult(
                        component_id=node.component_id,
                        category=component.category,
                        status="timeout",
                        latency_ms=round(effective_timeout * 1000.0, 2),
                        is_model_call=component.uses_llm,
                        error_category="timeout",
                        error_message=_sanitize_error(
                            None,
                            f"Node {node.node_id} exceeded its per-node or remaining global deadline.",
                        ),
                    )
                except asyncio.CancelledError:
                    node.status = "cancelled"
                    node.error_message = "Node cancelled while sibling execution was being resolved."
                    raise
                except Exception as exc:
                    result = ComponentExecutionResult(
                        component_id=node.component_id,
                        category=component.category,
                        status="error",
                        latency_ms=0.0,
                        is_model_call=component.uses_llm,
                        error_category="unexpected_error",
                        error_message=_sanitize_error(
                            f"Unexpected component failure: {type(exc).__name__}",
                            "Unexpected component failure.",
                        ),
                    )
                finish_reason = (
                    str(result.output.get("finish_reason"))
                    if result.output and result.output.get("finish_reason")
                    else None
                )
                if result.status == "success" and finish_reason:
                    normalized_finish = finish_reason.upper()
                    if normalized_finish in {"MAX_TOKENS", "LENGTH"}:
                        result.status = "error"
                        result.error_category = "truncated_response"
                        result.error_message = (
                            f"Model response truncated with finish_reason={finish_reason}; output budget insufficient."
                        )
                    elif normalized_finish in {"CONTENT_FILTER", "SAFETY"}:
                        result.status = "error"
                        result.error_category = "content_filtered"
                        result.error_message = (
                            f"Model response blocked with finish_reason={finish_reason}; policy filter triggered."
                        )
                node.latency_ms = result.latency_ms
                exec_state.results[node.node_id] = result
                await budget.record_http_attempts(result.http_attempts if result.is_model_call else 0)

                if result.usage and result.usage.total_tokens:
                    await budget.reconcile_tokens(result.usage.total_tokens)

                exec_state.telemetry_items.append(
                    ComponentTelemetryInput(
                        component_id=result.component_id,
                        component_category=result.category,
                        provider=result.provider,
                        model_id=result.model_id,
                        latency_ms=result.latency_ms,
                        usage=result.usage,
                        is_model_call=result.is_model_call,
                        status=result.status,
                        error_category=result.error_category,
                        error_message=result.error_message,
                        metadata={"node_id": node.node_id, "revision": graph.revision},
                        http_attempts=result.http_attempts,
                    )
                )

                if result.status == "success" and result.output is not None:
                    node.status = "completed"
                    exec_state.outputs[node.node_id] = result.output
                else:
                    node.status = "failed"
                    node.error_message = result.error_message or f"Node {node.node_id} failed."
                    category = result.error_category or "execution_error"
                    exec_state.error_details.append(
                        (node.component_id, category, node.error_message)
                    )
                    exec_state.node_error_categories[node.node_id] = category
                    if category in {"unreachable", "auth_error", "rate_limited"}:
                        endpoint = component.adapter_endpoint()
                        if endpoint is not None:
                            provider, base_url, _configured = endpoint
                            exec_state.failed_provider_endpoints[(provider, base_url)] = category
                    if category == "rate_limited":
                        exec_state.warnings.append(
                            f"Provider rate limit hit on {node.component_id}; not retried."
                        )

            await asyncio.gather(*(_run_node(n) for n in ready), return_exceptions=True)

        return exec_state
