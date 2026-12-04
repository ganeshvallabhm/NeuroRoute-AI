"""End-to-end adaptive inference orchestrator with bounded escalation and telemetry."""

import json
import time
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.components.registry import ComponentRegistry
from app.core.config import Settings
from app.db.database import session_scope
from app.db.models import VerificationEscalationEvent, WorkflowRunDetail
from app.engine.budget import BudgetController, BudgetExceededError
from app.engine.confidence import estimate_confidence
from app.engine.dag import (
    WorkflowPlanner,
    allocate_output_budget,
    build_task_system_prompt,
    select_reasoning_effort,
)
from app.engine.estimator import ComplexityAnalysisInput, analyze_request_complexity
from app.engine.executor import AsyncDAGExecutor, DAGExecutionState
from app.engine.optimizer import RoutingOptimizer
from app.engine.stopping import (
    can_reuse_existing_synthesis,
    determine_assurance_state,
    requires_model_verifier,
    should_correct,
)
from app.engine.verification import run_task_verifications
from app.schemas.infer import (
    EscalationEventDTO,
    ExecutionStatus,
    InferRequest,
    InferResponse,
    WorkflowEdge,
    WorkflowGraph,
    WorkflowNodeSpec,
)
from app.services.telemetry import TelemetryService
from app.tools.ingestion import DocumentIngestionService


_PROVIDER_OUTAGE_CATEGORIES = frozenset({"unreachable", "auth_error", "rate_limited"})
_OUTAGE_PRIORITY = ("rate_limited", "auth_error", "unreachable", "timeout", "model_unavailable", "truncated_response", "provider_error")


def _extract_final_answer(
    outputs: dict[str, dict[str, Any]],
    graph: WorkflowGraph | None = None,
) -> str | None:
    synth_keys = [key for key in outputs if key.startswith("synth") and "content" in outputs[key]]
    if synth_keys:
        key = synth_keys[-1]
        return str(outputs[key]["content"])
    for key in reversed(list(outputs.keys())):
        out = outputs[key]
        if (
            key.startswith("vision")
            and "response" in out
            and not any(k.startswith("retrieve") or k.startswith("calc") for k in outputs)
        ):
            return str(out["response"])
        if (
            key.startswith("calc")
            and "formatted_result" in out
            and not any(k.startswith("retrieve") or k.startswith("vision") for k in outputs)
        ):
            if graph is not None and any(n.node_id.startswith("synth") for n in graph.nodes):
                return None
            return str(out["formatted_result"])
    return None


def _redact_workflow_images(graph: WorkflowGraph) -> WorkflowGraph:
    public_graph = graph.model_copy(deep=True)
    for node in public_graph.nodes:
        if "image_base64" in node.input_params:
            node.input_params["image_base64"] = "[REDACTED]"
        if "image_base64" in node.resource_constraints:
            node.resource_constraints["image_base64"] = "[REDACTED]"
    return public_graph


class AdaptiveInferenceOrchestrator:
    """Coordinates estimation, DAG planning, execution, verification, and escalation."""

    def __init__(
        self,
        *,
        settings: Settings,
        session_factory: sessionmaker[Session],
        registry: ComponentRegistry,
        telemetry: TelemetryService,
        ingestion: DocumentIngestionService,
        optimizer: RoutingOptimizer,
    ) -> None:
        self._settings = settings
        self._session_factory = session_factory
        self._registry = registry
        self._telemetry = telemetry
        self._ingestion = ingestion
        self._optimizer = optimizer
        self._planner = WorkflowPlanner(
            registry=registry,
            optimizer=optimizer,
            settings=settings,
        )
        self._executor = AsyncDAGExecutor(
            registry=registry,
            max_nodes=settings.neuroroute_max_graph_nodes,
        )

    async def run(self, request: InferRequest) -> InferResponse:
        start_mono = time.monotonic()
        available_docs = len(self._ingestion.list_documents())

        # 1. Complexity & Modality Estimation
        analysis = analyze_request_complexity(
            ComplexityAnalysisInput(
                query=request.query,
                has_image=bool(request.image_base64),
                document_ids=request.document_ids,
                available_document_count=available_docs,
                require_structured_output=request.require_structured_output,
            )
        )

        # 2. Initialize Budget Controller & Initial DAG
        budget = BudgetController(
            max_model_calls=request.max_model_calls,
            max_execution_seconds=min(
                request.max_execution_seconds,
                self._settings.neuroroute_request_timeout_seconds * 2.0,
            ),
            max_token_budget=request.max_token_budget,
            max_escalations=min(request.max_escalations, self._settings.neuroroute_max_escalations),
        )
        graph = self._planner.plan_initial_graph(request=request, analysis=analysis)
        revisions: list[WorkflowGraph] = [graph.model_copy(deep=True)]

        # 3. Execute Initial DAG
        state = await self._executor.execute_graph(
            graph=graph,
            base_query=request.query,
            budget=budget,
        )

        final_answer = _extract_final_answer(state.outputs, graph)
        verifications, citations, missing_evidence = run_task_verifications(
            analysis=analysis,
            outputs=state.outputs,
            final_answer=final_answer,
            answer_candidate_id=(
                next((k for k in state.outputs if k.startswith("synth")), None)
            ),
            graph_revision=graph.revision,
        )
        confidence = estimate_confidence(
            nodes=graph.nodes,
            verifications=verifications,
            final_answer=final_answer,
            missing_evidence=missing_evidence,
        )
        stopping_reason_code = "answer_accepted"

        def _endpoint_status(component_id: str) -> tuple[str | None, bool, str | None]:
            try:
                comp = self._registry.get(component_id)
            except KeyError:
                return None, False, None
            endpoint = comp.adapter_endpoint()
            if endpoint is None:
                return None, False, None
            provider, base_url, configured = endpoint
            return provider, configured, state.failed_provider_endpoints.get((provider, base_url))

        def _outage_reason_code(category: str | None) -> str:
            if category == "rate_limited":
                return "provider_rate_limited"
            if category == "auth_error":
                return "provider_auth_error"
            if category == "unreachable":
                return "provider_unavailable"
            return "provider_quota_or_transient_failure"

        # 4. Bounded Automatic Escalation Loop
        escalation_events: list[EscalationEventDTO] = []
        while True:
            needs_correction, stopping_reason_code = should_correct(
                analysis=analysis,
                verifications=verifications,
                missing_evidence=missing_evidence,
                final_answer=final_answer,
                preference=request.optimization_preference,
            )
            if not needs_correction:
                break
            if state.termination_reason == "budget_exhausted":
                break

            synth_nodes = [n for n in graph.nodes if n.node_id.startswith("synth")]
            last_synth = synth_nodes[-1] if synth_nodes else None
            ret_nodes = [n for n in graph.nodes if n.node_id.startswith("retrieve")]
            reuse_synth = can_reuse_existing_synthesis(
                last_synth=last_synth,
                stopping_reason_code=stopping_reason_code,
                verifications=verifications,
                missing_evidence=missing_evidence,
                final_answer=final_answer,
            )

            if reuse_synth:
                ver_provider, ver_configured, ver_outage = _endpoint_status("model.verifier")
                if not ver_configured or ver_outage is not None:
                    reason_text = ver_outage or "unconfigured"
                    state.warnings.append(
                        f"Skipped verifier retry on existing synthesis because provider '{ver_provider}' is '{reason_text}'."
                    )
                    stopping_reason_code = _outage_reason_code(ver_outage)
                    break
            elif (missing_evidence and ret_nodes) or last_synth is not None:
                adv_provider, adv_configured, adv_outage = _endpoint_status("model.advanced")
                if adv_outage is not None:
                    state.warnings.append(
                        f"Skipped escalation to model.advanced because provider '{adv_provider}' failed with '{adv_outage}'."
                    )
                    stopping_reason_code = _outage_reason_code(adv_outage)
                    break
                if not adv_configured:
                    state.warnings.append(
                        "Skipped escalation to model.advanced because the advanced slot is unconfigured."
                    )
                    stopping_reason_code = "provider_unavailable"
                    break
                if (
                    last_synth is not None
                    and last_synth.component_id == "model.advanced"
                    and state.failed_provider_endpoints
                ):
                    outage_cat = next(iter(state.failed_provider_endpoints.values()))
                    stopping_reason_code = _outage_reason_code(outage_cat)
                    break
            else:
                outage_cat = next(iter(state.failed_provider_endpoints.values()), None)
                if outage_cat is not None:
                    stopping_reason_code = _outage_reason_code(outage_cat)
                break

            try:
                attempt = await budget.reserve_escalation()
            except BudgetExceededError as exc:
                state.warnings.append(f"Escalation halted: {exc.reason}")
                break

            trigger = (
                "; ".join(v.details for v in verifications if v.passed is False)
                or "; ".join(msg for _cid, _cat, msg in state.error_details)
                or f"Confidence level '{confidence.level}'"
            )[:300]

            added_nodes: list[WorkflowNodeSpec] = []
            added_edges: list[WorkflowEdge] = []
            action_desc = ""
            verifier_skipped_due_to_outage = False
            supersede_synth = not reuse_synth
            esc_system_prompt = build_task_system_prompt(analysis)
            synth_max_tokens = allocate_output_budget(
                analysis=analysis,
                preference=request.optimization_preference,
                role="synth",
                max_token_budget=min(1024, budget.remaining_tokens() or request.max_token_budget),
            )
            synth_reasoning = select_reasoning_effort(
                analysis=analysis,
                preference=request.optimization_preference,
                role="synth",
            )
            ver_max_tokens = allocate_output_budget(
                analysis=analysis,
                preference=request.optimization_preference,
                role="verifier",
                max_token_budget=budget.remaining_tokens() or request.max_token_budget,
            )
            ver_reasoning = select_reasoning_effort(
                analysis=analysis,
                preference=request.optimization_preference,
                role="verifier",
            )

            # Determine justified corrective action
            if reuse_synth and last_synth is not None:
                esc_ver_id = f"verify_esc_{attempt}"
                added_nodes.append(
                    WorkflowNodeSpec(
                        node_id=esc_ver_id,
                        component_id="model.verifier",
                        input_params={
                            "query": request.query,
                            "candidate_answer": f"${last_synth.node_id}.content",
                            "max_tokens": ver_max_tokens,
                            "reasoning_effort": ver_reasoning,
                        },
                        dependencies=[last_synth.node_id],
                        output_bindings={"verdict_text": "verifier_verdict"},
                        required_capabilities=["verification"],
                        timeout_seconds=20.0,
                    )
                )
                added_edges.append(
                    WorkflowEdge(source=last_synth.node_id, target=esc_ver_id, binding="content")
                )
                action_desc = f"Reused completed {last_synth.node_id}; retried model.verifier only."
            elif missing_evidence and ret_nodes and attempt == 1:
                esc_ret_id = f"retrieve_esc_{attempt}"
                esc_synth_id = f"synth_esc_{attempt}"
                added_nodes.append(
                    WorkflowNodeSpec(
                        node_id=esc_ret_id,
                        component_id="tool.tfidf_retriever",
                        input_params={
                            "query": request.query,
                            "document_ids": request.document_ids,
                            "top_k": 8 if request.optimization_preference == "reliability" else 6,
                            "min_score": 0.01,
                        },
                        dependencies=[],
                        output_bindings={"hits": "retrieved_hits"},
                        required_capabilities=["lexical_retrieval"],
                        timeout_seconds=5.0,
                    )
                )
                esc_synth_params: dict[str, Any] = {
                    "prompt": request.query,
                    "max_tokens": synth_max_tokens,
                    "temperature": 0.1,
                    "reasoning_effort": synth_reasoning,
                }
                if esc_system_prompt is not None:
                    esc_synth_params["system_prompt"] = esc_system_prompt
                added_nodes.append(
                    WorkflowNodeSpec(
                        node_id=esc_synth_id,
                        component_id="model.advanced",
                        input_params=esc_synth_params,
                        dependencies=[
                            esc_ret_id,
                            *[
                                dep
                                for dep in (last_synth.dependencies if last_synth is not None else [])
                                if dep != ret_nodes[-1].node_id
                            ],
                        ],
                        output_bindings={"content": "candidate_answer"},
                        required_capabilities=["text_generation"],
                        timeout_seconds=20.0,
                    )
                )
                added_edges.append(WorkflowEdge(source=esc_ret_id, target=esc_synth_id))
                for dep in (last_synth.dependencies if last_synth is not None else []):
                    if dep != ret_nodes[-1].node_id:
                        added_edges.append(WorkflowEdge(source=dep, target=esc_synth_id))
                action_desc = "Relaxed retrieval threshold (min_score=0.01) + advanced synthesis."
            elif last_synth is not None:
                esc_synth_id = f"synth_esc_{attempt}"
                esc_synth_params = {
                    "prompt": request.query,
                    "max_tokens": synth_max_tokens,
                    "temperature": 0.0,
                    "reasoning_effort": synth_reasoning,
                }
                if esc_system_prompt is not None:
                    esc_synth_params["system_prompt"] = esc_system_prompt
                added_nodes.append(
                    WorkflowNodeSpec(
                        node_id=esc_synth_id,
                        component_id="model.advanced",
                        input_params=esc_synth_params,
                        dependencies=list(last_synth.dependencies),
                        output_bindings={"content": "candidate_answer"},
                        required_capabilities=["reasoning_llm"],
                        timeout_seconds=20.0,
                    )
                )
                for dep in last_synth.dependencies:
                    added_edges.append(WorkflowEdge(source=dep, target=esc_synth_id))
                needs_verifier_node = (
                    requires_model_verifier(
                        analysis=analysis,
                        preference=request.optimization_preference,
                    )
                    and budget.remaining_model_calls() >= 2
                )
                if needs_verifier_node:
                    ver_provider, ver_configured, ver_outage = _endpoint_status("model.verifier")
                    if ver_configured and ver_outage is None:
                        esc_ver_id = f"verify_esc_{attempt}"
                        added_nodes.append(
                            WorkflowNodeSpec(
                                node_id=esc_ver_id,
                                component_id="model.verifier",
                                input_params={
                                    "query": request.query,
                                    "candidate_answer": f"${esc_synth_id}.content",
                                    "max_tokens": ver_max_tokens,
                                    "reasoning_effort": ver_reasoning,
                                },
                                dependencies=[esc_synth_id],
                                output_bindings={"verdict_text": "verifier_verdict"},
                                required_capabilities=["verification"],
                                timeout_seconds=20.0,
                            )
                        )
                        added_edges.append(WorkflowEdge(source=esc_synth_id, target=esc_ver_id, binding="content"))
                        action_desc = "Escalated to model.advanced + separate model.verifier pass."
                    else:
                        verifier_skipped_due_to_outage = True
                        reason_text = ver_outage or "unconfigured"
                        state.warnings.append(
                            f"Escalated to independent model.advanced; skipped model.verifier because provider '{ver_provider}' is '{reason_text}'."
                        )
                        action_desc = f"Escalated to independent model.advanced (verifier skipped: {reason_text})."
                else:
                    action_desc = "Escalated to model.advanced (task verified without redundant LLM verifier)."
            else:
                break

            if len(graph.nodes) + len(added_nodes) > self._settings.neuroroute_max_graph_nodes:
                state.warnings.append("Graph node cap reached; cannot append escalation nodes.")
                break

            for node in graph.nodes:
                if node.node_id.startswith("verify") or (
                    supersede_synth and node.node_id.startswith("synth")
                ):
                    node.status = "superseded"
            graph.revision += 1
            graph.nodes.extend(added_nodes)
            graph.edges.extend(added_edges)
            revisions.append(graph.model_copy(deep=True))

            await self._executor.execute_graph(
                graph=graph,
                base_query=request.query,
                budget=budget,
                state=state,
            )

            final_answer = _extract_final_answer(state.outputs, graph) or final_answer
            verifications, citations, missing_evidence = run_task_verifications(
                analysis=analysis,
                outputs=state.outputs,
                final_answer=final_answer,
                answer_candidate_id=(
                    next((k for k in reversed(list(state.outputs)) if k.startswith("synth")), None)
                ),
                graph_revision=graph.revision,
            )
            confidence = estimate_confidence(
                nodes=graph.nodes,
                verifications=verifications,
                final_answer=final_answer,
                missing_evidence=missing_evidence,
            )
            esc_ok = final_answer is not None and not any(v.passed is False for v in verifications)
            escalation_events.append(
                EscalationEventDTO(
                    attempt=attempt,
                    trigger_reason=trigger,
                    action_taken=action_desc,
                    added_node_ids=[n.node_id for n in added_nodes],
                    succeeded=esc_ok,
                )
            )
            if verifier_skipped_due_to_outage and final_answer is not None:
                break

        # 5. Final status & termination reason
        total_latency_ms = round((time.monotonic() - start_mono) * 1000.0, 2)
        run_error_category: str | None = None
        run_error_message: str | None = None

        def _primary_error() -> tuple[str | None, str | None]:
            if not state.error_details:
                return None, None
            for priority_cat in _OUTAGE_PRIORITY:
                for _cid, cat, msg in state.error_details:
                    if cat == priority_cat:
                        return cat, msg
            _cid, cat, msg = state.error_details[-1]
            return cat, msg

        if state.termination_reason == "budget_exhausted":
            exec_status: ExecutionStatus = "budget_exhausted"
            term_reason = "Terminated cleanly due to computational budget limit."
            stopping_reason_code = "budget_exhausted"
            run_error_category = "model_call_budget"
            run_error_message = term_reason
        elif missing_evidence:
            exec_status = "insufficient_evidence"
            term_reason = "Insufficient supporting evidence in indexed documents."
            stopping_reason_code = "missing_required_evidence"
            final_answer = "Insufficient evidence found in the provided documents to answer reliably."
            run_error_category = "insufficient_evidence"
            run_error_message = term_reason
        elif any(v.passed is False for v in verifications):
            exec_status = "verification_failed"
            term_reason = "Failed required verification after bounded correction."
            stopping_reason_code = "verification_failed"
            run_error_category = "verification_failed"
            run_error_message = "; ".join(
                v.details for v in verifications if v.passed is False
            )[:300] or term_reason
        elif final_answer is None:
            exec_status = "failed"
            run_error_category, run_error_message = _primary_error()
            if run_error_category in _PROVIDER_OUTAGE_CATEGORIES:
                stopping_reason_code = _outage_reason_code(run_error_category)
                term_reason = f"Provider unavailable ({run_error_category}): {run_error_message}"
            elif run_error_category is not None:
                stopping_reason_code = "provider_execution_failed"
                term_reason = f"Inference failed ({run_error_category}): {run_error_message}"
            else:
                stopping_reason_code = "missing_final_answer"
                term_reason = "All synthesis/tool paths failed or were cancelled."
                run_error_category = "execution_error"
                run_error_message = term_reason
        elif any(n.status == "failed" for n in graph.nodes if n.status != "superseded"):
            exec_status = "partial"
            term_reason = "Completed with partial node failures."
            stopping_reason_code = "partial_node_failure"
            run_error_category, run_error_message = _primary_error()
        else:
            exec_status = "completed"
            if escalation_events:
                term_reason = "Completed after bounded escalation."
                stopping_reason_code = "correction_succeeded"
            else:
                term_reason = "Completed within initial workflow and budget."
                stopping_reason_code = stopping_reason_code or "answer_accepted"

        # 6. Persist Run + Workflow Details + Verification/Escalation Events in SQLite
        run_id = self._telemetry.record_run(
            endpoint="/api/v1/infer",
            request_summary=request.query[:300],
            status=exec_status,
            complexity_tier=analysis.complexity_band,
            complexity_score=analysis.complexity_score,
            total_latency_ms=total_latency_ms,
            error_category=run_error_category,
            error_message=run_error_message,
            components=state.telemetry_items,
        )

        budget_summary = budget.summary()
        public_graph = _redact_workflow_images(graph)
        public_revisions = [_redact_workflow_images(r) for r in revisions]
        partial_results: dict[str, Any] = {}
        for node_id, output in state.outputs.items():
            if node_id.startswith("calc") and "formatted_result" in output:
                partial_results["calculator"] = {
                    "expression": output.get("expression"),
                    "formatted_result": output.get("formatted_result"),
                }
            if node_id.startswith("vision") and "response" in output:
                partial_results["vision"] = {"response": output.get("response")}
            if node_id.startswith("retrieve") and "hits" in output:
                partial_results["retrieved_hits"] = output.get("hits") or []
        with session_scope(self._session_factory) as session:
            session.add(
                WorkflowRunDetail(
                    run_id=run_id,
                    optimization_preference=request.optimization_preference,
                    workflow_json=public_graph.model_dump_json(),
                    revisions_json=json.dumps([r.model_dump(mode="json") for r in public_revisions]),
                    confidence_json=confidence.model_dump_json(),
                    budget_json=budget_summary.model_dump_json(),
                    termination_reason=term_reason,
                )
            )
            for chk in verifications:
                session.add(
                    VerificationEscalationEvent(
                        run_id=run_id,
                        event_type="verification",
                        stage=chk.check_name,
                        passed=chk.passed,
                        confidence_score=confidence.score,
                        reason=chk.details[:500],
                    )
                )
            for esc in escalation_events:
                session.add(
                    VerificationEscalationEvent(
                        run_id=run_id,
                        event_type="escalation",
                        stage=f"attempt_{esc.attempt}",
                        passed=esc.succeeded,
                        confidence_score=confidence.score,
                        reason=f"{esc.trigger_reason} -> {esc.action_taken}"[:500],
                    )
                )

        run_row = self._telemetry.get_run_detail(run_id)
        final_answer_node_id = next(
            (
                node.node_id
                for node in reversed(graph.nodes)
                if node.status == "completed"
                and (
                    node.node_id.startswith("synth")
                    or node.node_id.startswith("vision")
                    or (
                        node.node_id.startswith("calc")
                        and not any(n.node_id.startswith(("synth", "vision", "retrieve")) for n in graph.nodes)
                    )
                )
            ),
            None,
        )
        assurance_state = determine_assurance_state(
            final_answer=final_answer,
            verifications=verifications,
            missing_evidence=missing_evidence,
        )
        if exec_status == "verification_failed":
            answer_assurance = "verification_failed"
        elif exec_status == "insufficient_evidence":
            answer_assurance = "abstained"
        elif assurance_state == "verified":
            answer_assurance = "verified"
        elif assurance_state in {"unverified", "unknown"}:
            answer_assurance = "unverified_low_risk"
        else:
            answer_assurance = assurance_state
        model_executions = (
            [
                ex
                for ex in run_row.executions
                if ex.component_category in {"model", "verifier", "vision"}
            ]
            if run_row
            else []
        )
        cost_unknown_model_calls = sum(
            1
            for ex in model_executions
            if ex.status != "success" or ex.cost_status == "unknown"
        )
        cost_known_model_calls = sum(
            1
            for ex in model_executions
            if ex.status == "success" and ex.cost_status != "unknown"
        )
        usage_missing_count = sum(
            1
            for item in state.telemetry_items
            if item.is_model_call
            and (item.usage is None or item.usage.total_tokens is None)
        )
        return InferResponse(
            run_id=run_id,
            request_analysis=analysis,
            workflow_graph=public_graph,
            graph_revisions=public_revisions,
            final_answer=final_answer,
            final_answer_node_id=final_answer_node_id,
            assurance_state=assurance_state,
            answer_assurance=answer_assurance,
            partial_results=partial_results,
            evidence_citations=citations,
            verification_results=verifications,
            confidence=confidence,
            escalation_events=escalation_events,
            execution_status=exec_status,
            total_latency_ms=total_latency_ms,
            model_calls=budget_summary.used_model_calls,
            prompt_tokens=run_row.total_prompt_tokens if run_row else None,
            completion_tokens=run_row.total_completion_tokens if run_row else None,
            thinking_tokens=run_row.total_thinking_tokens if run_row else None,
            total_tokens=run_row.total_tokens if run_row else None,
            cost_status=run_row.cost_status if run_row else "unknown",
            actual_billed_cost_usd=run_row.actual_billed_cost_usd if run_row else None,
            estimated_equivalent_cost_usd=(
                run_row.estimated_equivalent_cost_usd if run_row else None
            ),
            cost_coverage={
                "value": (
                    run_row.estimated_equivalent_cost_usd
                    if run_row
                    and cost_unknown_model_calls == 0
                    else None
                ),
                "known_model_calls": cost_known_model_calls,
                "unknown_model_calls": cost_unknown_model_calls,
                "complete": cost_unknown_model_calls == 0,
            },
            usage_missing_count=usage_missing_count,
            budget_usage=budget_summary,
            termination_reason=term_reason,
            termination_reason_code=stopping_reason_code,
            error_category=run_error_category,
            error_message=run_error_message,
            warnings=state.warnings,
            limitations=list(dict.fromkeys(analysis.known_limitations + confidence.known_limitations)),
        )
