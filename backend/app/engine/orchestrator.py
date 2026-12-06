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
    adapt_budget_for_truncation,
    allocate_output_budget,
    build_task_system_prompt,
    select_reasoning_effort,
    slot_provider_and_model,
)
from app.engine.estimator import ComplexityAnalysisInput, analyze_request_complexity
from app.engine.executor import AsyncDAGExecutor, DAGExecutionState
from app.engine.optimizer import RoutingOptimizer
from app.engine.stopping import (
    can_reuse_existing_synthesis,
    classify_failure_category,
    determine_assurance_state,
    requires_model_verifier,
    resolve_failure_recovery_policy,
    should_correct,
)
from app.engine.verification import run_task_verifications
from app.schemas.infer import (
    EscalationEventDTO,
    ExecutionStatus,
    InferRequest,
    InferResponse,
    RoutingDecisionSummaryDTO,
    StrategyTransitionDTO,
    WorkflowEdge,
    WorkflowGraph,
    WorkflowNodeSpec,
)
from app.services.telemetry import TelemetryService
from app.tools.ingestion import DocumentIngestionService


_PROVIDER_OUTAGE_CATEGORIES = frozenset({"unreachable", "auth_error", "rate_limited"})
_OUTAGE_PRIORITY = (
    "rate_limited",
    "auth_error",
    "unreachable",
    "content_filtered",
    "unsupported_modality",
    "invalid_input",
    "timeout",
    "model_unavailable",
    "truncated_response",
    "provider_error",
)


def _node_status_map(graph: WorkflowGraph) -> dict[str, str]:
    return {node.node_id: node.status for node in graph.nodes}


def _active_node_error_categories(
    graph: WorkflowGraph,
    state: DAGExecutionState,
) -> list[str]:
    return [
        state.node_error_categories[node.node_id]
        for node in graph.nodes
        if node.status != "superseded" and node.node_id in state.node_error_categories
    ]


def _strategy_fingerprint(
    *,
    role: str,
    component_id: str,
    max_tokens: int | None = None,
    reasoning_effort: str | None = None,
    prompt_mode: str = "standard",
    min_score: float | None = None,
    top_k: int | None = None,
) -> tuple[tuple[Any, ...], str]:
    key = (
        role,
        component_id,
        max_tokens,
        reasoning_effort,
        prompt_mode,
        min_score,
        top_k,
    )
    parts = [f"max_tokens={max_tokens}" if max_tokens is not None else None]
    if reasoning_effort is not None:
        parts.append(f"effort={reasoning_effort}")
    if prompt_mode != "standard":
        parts.append(f"prompt={prompt_mode}")
    if min_score is not None:
        parts.append(f"min_score={min_score}")
    if top_k is not None:
        parts.append(f"top_k={top_k}")
    detail = ", ".join(p for p in parts if p)
    label = f"{component_id}({detail})" if detail else component_id
    return key, label


def _node_strategy_description(node: WorkflowNodeSpec | None) -> tuple[tuple[Any, ...] | None, str]:
    if node is None:
        return None, "none"
    role = (
        "verifier"
        if node.node_id.startswith("verify")
        else ("vision" if node.node_id.startswith("vision") else "synth")
    )
    sys_prompt = str(node.input_params.get("system_prompt") or "")
    if "json" in sys_prompt.lower():
        prompt_mode = "strict_json"
    elif "verification critique" in sys_prompt.lower():
        prompt_mode = "verifier_refined"
    else:
        prompt_mode = "standard"
    key, label = _strategy_fingerprint(
        role=role,
        component_id=node.component_id,
        max_tokens=node.input_params.get("max_tokens"),
        reasoning_effort=node.input_params.get("reasoning_effort"),
        prompt_mode=prompt_mode,
    )
    return key, label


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

        # 4. Bounded Automatic Escalation & Failure-Aware Policy Loop
        escalation_events: list[EscalationEventDTO] = []
        strategy_transitions: list[StrategyTransitionDTO] = []
        attempted_strategies: set[tuple[Any, ...]] = set()
        for init_node in graph.nodes:
            if init_node.node_id.startswith(("synth", "verify", "vision")):
                init_key, _ = _node_strategy_description(init_node)
                if init_key is not None:
                    attempted_strategies.add(init_key)
            elif init_node.node_id.startswith("retrieve"):
                ret_key, _ = _strategy_fingerprint(
                    role="retrieve",
                    component_id=init_node.component_id,
                    min_score=init_node.input_params.get("min_score"),
                    top_k=init_node.input_params.get("top_k"),
                )
                attempted_strategies.add(ret_key)

        while True:
            active_error_cats = _active_node_error_categories(graph, state)
            has_active_truncation = "truncated_response" in active_error_cats
            needs_correction, stopping_reason_code = should_correct(
                analysis=analysis,
                verifications=verifications,
                missing_evidence=missing_evidence,
                final_answer=final_answer,
                preference=request.optimization_preference,
                has_active_truncation=has_active_truncation,
            )
            if not needs_correction:
                break
            if state.termination_reason == "budget_exhausted":
                break

            failure_category = classify_failure_category(
                stopping_reason_code=stopping_reason_code,
                error_categories=active_error_cats,
                verifications=verifications,
                missing_evidence=missing_evidence,
                termination_reason=state.termination_reason,
            )
            recovery_policy = resolve_failure_recovery_policy(failure_category)
            if recovery_policy.halt_immediately or not recovery_policy.recoverable:
                state.warnings.append(
                    f"Escalation halted by policy ({failure_category} -> {recovery_policy.action}): {recovery_policy.rationale}"
                )
                stopping_reason_code = failure_category
                break

            synth_nodes = [n for n in graph.nodes if n.node_id.startswith("synth")]
            last_synth = synth_nodes[-1] if synth_nodes else None
            verify_nodes = [n for n in graph.nodes if n.node_id.startswith("verify")]
            last_verify = verify_nodes[-1] if verify_nodes else None
            vision_nodes = [n for n in graph.nodes if n.node_id.startswith("vision")]
            last_vision = vision_nodes[-1] if vision_nodes else None
            ret_nodes = [n for n in graph.nodes if n.node_id.startswith("retrieve")]

            verifier_truncated = (
                last_verify is not None
                and last_verify.status == "failed"
                and state.node_error_categories.get(last_verify.node_id) == "truncated_response"
                and last_synth is not None
                and last_synth.status == "completed"
                and final_answer is not None
            )
            reuse_synth = verifier_truncated or (
                failure_category != "truncated_response"
                and can_reuse_existing_synthesis(
                    last_synth=last_synth,
                    stopping_reason_code=stopping_reason_code,
                    verifications=verifications,
                    missing_evidence=missing_evidence,
                    final_answer=final_answer,
                )
            )
            vision_only_truncated = (
                last_synth is None
                and last_vision is not None
                and failure_category == "truncated_response"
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
            elif vision_only_truncated:
                vis_provider, vis_configured, vis_outage = _endpoint_status("tool.vision_handler")
                if not vis_configured or vis_outage is not None:
                    reason_text = vis_outage or "unconfigured"
                    state.warnings.append(
                        f"Skipped vision retry because provider '{vis_provider}' is '{reason_text}'."
                    )
                    stopping_reason_code = _outage_reason_code(vis_outage)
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

            if (
                recovery_policy.relax_retrieval
                and any(n.node_id.startswith("retrieve_esc") for n in graph.nodes)
            ):
                state.warnings.append(
                    "Relaxed retrieval already attempted without surfacing sufficient supporting evidence."
                )
                stopping_reason_code = "missing_required_evidence"
                break

            # Pre-build and validate non-duplicate recovery strategy before consuming escalation budget
            status_by_id = _node_status_map(graph)
            rem_tokens_for_adapt = max(1, budget.remaining_tokens() or request.max_token_budget)
            adv_provider_cfg, adv_model_cfg = slot_provider_and_model(
                self._settings, "model.advanced"
            )
            ver_provider_cfg, ver_model_cfg = slot_provider_and_model(
                self._settings, "model.verifier"
            )
            vis_provider_cfg, vis_model_cfg = slot_provider_and_model(
                self._settings, "model.vision"
            )
            esc_system_prompt = build_task_system_prompt(analysis)
            prompt_mode = "strict_json" if recovery_policy.enforce_strict_json_prompt else (
                "strict_json" if (esc_system_prompt and "json" in esc_system_prompt.lower()) else "standard"
            )
            if recovery_policy.enforce_strict_json_prompt and esc_system_prompt is None:
                esc_system_prompt = (
                    "Return only raw valid JSON with no markdown code fences, commentary, or extra prose."
                )

            synth_reasoning = select_reasoning_effort(
                analysis=analysis,
                preference=request.optimization_preference,
                role="synth",
            )
            synth_max_tokens = allocate_output_budget(
                analysis=analysis,
                preference=request.optimization_preference,
                role="synth",
                max_token_budget=min(1536, rem_tokens_for_adapt),
                provider=adv_provider_cfg,
                model_id=adv_model_cfg,
                reasoning_effort=synth_reasoning,
            )
            ver_reasoning = select_reasoning_effort(
                analysis=analysis,
                preference=request.optimization_preference,
                role="verifier",
            )
            ver_max_tokens = allocate_output_budget(
                analysis=analysis,
                preference=request.optimization_preference,
                role="verifier",
                max_token_budget=rem_tokens_for_adapt,
                provider=ver_provider_cfg,
                model_id=ver_model_cfg,
                reasoning_effort=ver_reasoning,
            )

            candidate_key: tuple[Any, ...] | None = None
            previous_strategy_label = "none"
            new_strategy_label = "none"
            if reuse_synth and last_synth is not None:
                _, previous_strategy_label = _node_strategy_description(last_verify or last_synth)
                if verifier_truncated and last_verify is not None:
                    prev_ver_tokens = int(last_verify.input_params.get("max_tokens", ver_max_tokens))
                    prev_ver_effort = last_verify.input_params.get("reasoning_effort")
                    ver_max_tokens, ver_reasoning, adapted_ver, _ = adapt_budget_for_truncation(
                        previous_max_tokens=prev_ver_tokens,
                        previous_reasoning_effort=prev_ver_effort,
                        remaining_token_budget=rem_tokens_for_adapt,
                        role="verifier",
                        provider=ver_provider_cfg,
                        model_id=ver_model_cfg,
                    )
                    if not adapted_ver:
                        state.warnings.append(
                            "Skipped duplicate verifier truncation retry because remaining budget cannot expand verifier tokens."
                        )
                        stopping_reason_code = "truncation_budget_exhausted"
                        break
                candidate_key, new_strategy_label = _strategy_fingerprint(
                    role="verifier",
                    component_id="model.verifier",
                    max_tokens=ver_max_tokens,
                    reasoning_effort=ver_reasoning,
                )
            elif vision_only_truncated and last_vision is not None:
                _, previous_strategy_label = _node_strategy_description(last_vision)
                prev_vis_tokens = int(last_vision.input_params.get("max_tokens", 256))
                prev_vis_effort = last_vision.input_params.get("reasoning_effort")
                vis_max_tokens, vis_reasoning, adapted_vis, _ = adapt_budget_for_truncation(
                    previous_max_tokens=prev_vis_tokens,
                    previous_reasoning_effort=prev_vis_effort,
                    remaining_token_budget=rem_tokens_for_adapt,
                    role="vision",
                    provider=vis_provider_cfg,
                    model_id=vis_model_cfg,
                )
                if not adapted_vis:
                    state.warnings.append(
                        "Halted vision truncation recovery: remaining budget cannot increase output tokens."
                    )
                    stopping_reason_code = "truncation_budget_exhausted"
                    break
                candidate_key, new_strategy_label = _strategy_fingerprint(
                    role="vision",
                    component_id="tool.vision_handler",
                    max_tokens=vis_max_tokens,
                    reasoning_effort=vis_reasoning,
                )
            elif last_synth is not None or (missing_evidence and ret_nodes):
                _, previous_strategy_label = _node_strategy_description(last_synth or (ret_nodes[-1] if ret_nodes else None))
                if failure_category == "truncated_response" and last_synth is not None:
                    prev_synth_tokens = int(last_synth.input_params.get("max_tokens", synth_max_tokens))
                    prev_synth_effort = last_synth.input_params.get("reasoning_effort")
                    synth_max_tokens, synth_reasoning, adapted_synth, _ = adapt_budget_for_truncation(
                        previous_max_tokens=prev_synth_tokens,
                        previous_reasoning_effort=prev_synth_effort,
                        remaining_token_budget=rem_tokens_for_adapt,
                        role="synth",
                        provider=adv_provider_cfg,
                        model_id=adv_model_cfg,
                    )
                    if not adapted_synth and (
                        last_synth.component_id == "model.advanced"
                        or rem_tokens_for_adapt <= prev_synth_tokens
                    ):
                        state.warnings.append(
                            "Halted truncation recovery: remaining token budget cannot adapt strategy beyond prior attempt."
                        )
                        stopping_reason_code = "truncation_budget_exhausted"
                        break
                elif failure_category == "timeout" and last_synth is not None:
                    synth_reasoning = "minimal"
                    synth_max_tokens = min(
                        max(256, int(last_synth.input_params.get("max_tokens", synth_max_tokens))),
                        rem_tokens_for_adapt,
                    )
                elif (
                    failure_category == "low_confidence"
                    and last_synth is not None
                    and last_synth.component_id == "model.advanced"
                    and prompt_mode != "verifier_refined"
                ):
                    failed_critiques = "; ".join(
                        v.details for v in verifications if v.passed is False
                    ) or "Refine clarity and completeness."
                    prompt_mode = "verifier_refined"
                    esc_system_prompt = (
                        f"{esc_system_prompt} " if esc_system_prompt else ""
                    ) + f"Address prior verification critique: {failed_critiques[:240]}"
                if missing_evidence and ret_nodes:
                    ret_top_k = 8 if request.optimization_preference == "reliability" else 6
                    candidate_key, new_strategy_label = _strategy_fingerprint(
                        role="retrieve_plus_synth",
                        component_id="model.advanced",
                        max_tokens=synth_max_tokens,
                        reasoning_effort=synth_reasoning,
                        prompt_mode=prompt_mode,
                        min_score=0.01,
                        top_k=ret_top_k,
                    )
                else:
                    candidate_key, new_strategy_label = _strategy_fingerprint(
                        role="synth",
                        component_id="model.advanced",
                        max_tokens=synth_max_tokens,
                        reasoning_effort=synth_reasoning,
                        prompt_mode=prompt_mode,
                    )

            allow_transient_verifier_retry = (
                reuse_synth
                and failure_category in {"provider_error", "model_unavailable", "timeout"}
                and last_verify is not None
                and last_verify.node_id == "verify_1"
                and not any(n.node_id.startswith("verify_esc") for n in graph.nodes)
            )
            if (
                candidate_key is not None
                and candidate_key in attempted_strategies
                and not allow_transient_verifier_retry
            ):
                state.warnings.append(
                    f"Prevented duplicate ineffective escalation strategy '{new_strategy_label}'."
                )
                stopping_reason_code = "duplicate_strategy_prevented"
                break

            try:
                attempt = await budget.reserve_escalation()
            except BudgetExceededError as exc:
                state.warnings.append(f"Escalation halted: {exc.reason}")
                break

            if candidate_key is not None:
                attempted_strategies.add(candidate_key)

            trigger = (
                "; ".join(v.details for v in verifications if v.passed is False)
                or "; ".join(msg for _cid, _cat, msg in state.error_details[-2:])
                or f"Confidence level '{confidence.level}'"
            )[:300]

            added_nodes: list[WorkflowNodeSpec] = []
            added_edges: list[WorkflowEdge] = []
            reused_node_ids: list[str] = []
            action_desc = ""
            verifier_skipped_due_to_outage = False
            supersede_synth = not reuse_synth and not vision_only_truncated

            # Determine justified corrective action & preserve completed tool outputs
            if reuse_synth and last_synth is not None:
                reused_node_ids = [last_synth.node_id]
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
                action_desc = (
                    f"Reused completed {last_synth.node_id}; retried model.verifier ({new_strategy_label})."
                )
            elif vision_only_truncated and last_vision is not None:
                last_vision.status = "superseded"
                esc_vis_id = f"vision_esc_{attempt}"
                added_nodes.append(
                    WorkflowNodeSpec(
                        node_id=esc_vis_id,
                        component_id="tool.vision_handler",
                        input_params={
                            "prompt": request.query,
                            "image_base64": request.image_base64,
                            "content_type": request.image_content_type,
                            "max_tokens": vis_max_tokens,
                            "reasoning_effort": vis_reasoning,
                        },
                        dependencies=[],
                        output_bindings={"response": "vision_answer"},
                        required_capabilities=["multimodal_vision"],
                        timeout_seconds=25.0,
                    )
                )
                action_desc = f"Retried vision analysis with expanded budget ({new_strategy_label})."
            elif missing_evidence and ret_nodes and attempt == 1:
                esc_ret_id = f"retrieve_esc_{attempt}"
                esc_synth_id = f"synth_esc_{attempt}"
                preserved_tool_deps = [
                    dep
                    for dep in (last_synth.dependencies if last_synth is not None else [])
                    if dep != ret_nodes[-1].node_id and status_by_id.get(dep) == "completed"
                ]
                reused_node_ids = list(preserved_tool_deps)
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
                    "temperature": 0.0 if prompt_mode == "strict_json" else 0.1,
                    "reasoning_effort": synth_reasoning,
                }
                if esc_system_prompt is not None:
                    esc_synth_params["system_prompt"] = esc_system_prompt
                added_nodes.append(
                    WorkflowNodeSpec(
                        node_id=esc_synth_id,
                        component_id="model.advanced",
                        input_params=esc_synth_params,
                        dependencies=[esc_ret_id, *preserved_tool_deps],
                        output_bindings={"content": "candidate_answer"},
                        required_capabilities=["text_generation"],
                        timeout_seconds=20.0,
                    )
                )
                added_edges.append(WorkflowEdge(source=esc_ret_id, target=esc_synth_id))
                for dep in preserved_tool_deps:
                    added_edges.append(WorkflowEdge(source=dep, target=esc_synth_id))
                action_desc = "Relaxed retrieval threshold (min_score=0.01) + advanced synthesis."
            elif last_synth is not None:
                preserved_deps = [
                    dep
                    for dep in last_synth.dependencies
                    if status_by_id.get(dep) == "completed"
                ]
                reused_node_ids = list(preserved_deps)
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
                        dependencies=preserved_deps,
                        output_bindings={"content": "candidate_answer"},
                        required_capabilities=["reasoning_llm"],
                        timeout_seconds=20.0,
                    )
                )
                for dep in preserved_deps:
                    added_edges.append(WorkflowEdge(source=dep, target=esc_synth_id))
                needs_verifier_node = (
                    recovery_policy.require_reverification
                    and requires_model_verifier(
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
                        action_desc = f"Escalated to {new_strategy_label} + separate model.verifier pass."
                    else:
                        verifier_skipped_due_to_outage = True
                        reason_text = ver_outage or "unconfigured"
                        state.warnings.append(
                            f"Escalated to independent model.advanced; skipped model.verifier because provider '{ver_provider}' is '{reason_text}'."
                        )
                        action_desc = f"Escalated to independent {new_strategy_label} (verifier skipped: {reason_text})."
                else:
                    action_desc = f"Escalated to {new_strategy_label} ({recovery_policy.action})."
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

            # Reset final_answer strictly from current outputs; never treat superseded failed nodes as valid
            final_answer = _extract_final_answer(state.outputs, graph)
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
            post_active_errors = _active_node_error_categories(graph, state)
            post_truncated = "truncated_response" in post_active_errors
            esc_ok = (
                final_answer is not None
                and not post_truncated
                and not missing_evidence
                and not any(v.passed is False for v in verifications)
            )
            budget_snapshot = {
                "remaining_model_calls": budget.remaining_model_calls(),
                "remaining_tokens": budget.remaining_tokens(),
                "remaining_escalations": max(0, budget.max_escalations - attempt),
            }
            escalation_events.append(
                EscalationEventDTO(
                    attempt=attempt,
                    trigger_reason=trigger,
                    action_taken=action_desc,
                    added_node_ids=[n.node_id for n in added_nodes],
                    succeeded=esc_ok,
                    failure_category=failure_category,
                    previous_strategy=previous_strategy_label,
                    new_strategy=new_strategy_label,
                    reused_node_ids=reused_node_ids,
                    remaining_budget=budget_snapshot,
                )
            )
            strategy_transitions.append(
                StrategyTransitionDTO(
                    attempt=attempt,
                    previous_strategy=previous_strategy_label,
                    failure_reason=trigger,
                    failure_category=failure_category,
                    new_strategy=new_strategy_label,
                    escalation_reason=recovery_policy.action,
                    reused_node_ids=reused_node_ids,
                    remaining_budget=budget_snapshot,
                    outcome="succeeded" if esc_ok else "failed",
                )
            )
            if verifier_skipped_due_to_outage and final_answer is not None:
                break

        # 5. Final status & termination reason
        total_latency_ms = round((time.monotonic() - start_mono) * 1000.0, 2)
        run_error_category: str | None = None
        run_error_message: str | None = None
        active_final_errors = _active_node_error_categories(graph, state)
        has_active_truncation = "truncated_response" in active_final_errors

        def _primary_error() -> tuple[str | None, str | None]:
            if not state.error_details:
                return None, None
            for priority_cat in _OUTAGE_PRIORITY:
                for _cid, cat, msg in reversed(state.error_details):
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
            elif run_error_category == "truncated_response":
                stopping_reason_code = "truncated_output_unrecovered"
                term_reason = f"Output truncated after bounded recovery ({run_error_message})"
            elif run_error_category in {"content_filtered", "unsupported_modality", "invalid_input"}:
                stopping_reason_code = run_error_category
                term_reason = f"Terminated cleanly ({run_error_category}): {run_error_message}"
            elif run_error_category is not None:
                stopping_reason_code = "provider_execution_failed"
                term_reason = f"Inference failed ({run_error_category}): {run_error_message}"
            else:
                stopping_reason_code = "missing_final_answer"
                term_reason = "All synthesis/tool paths failed or were cancelled."
                run_error_category = "execution_error"
                run_error_message = term_reason
        elif has_active_truncation or any(n.status == "failed" for n in graph.nodes if n.status != "superseded"):
            exec_status = "partial"
            run_error_category, run_error_message = _primary_error()
            if has_active_truncation:
                stopping_reason_code = "partial_truncated_verification"
                term_reason = "Candidate generated, but downstream verifier/branch truncated cleanly without verification."
            else:
                stopping_reason_code = "partial_node_failure"
                term_reason = "Completed with partial node failures."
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

        matched_signals = [
            f"{factor.signal}: {factor.explanation}"
            for factor in analysis.decision_factors
            if factor.matched
        ][:5] or ["Standard profile (no elevated complexity rules matched)."]
        model_budget_notes = [
            f"{n.node_id}({n.component_id}): max_tokens={n.input_params.get('max_tokens')}, effort={n.input_params.get('reasoning_effort')}"
            for n in graph.nodes
            if n.status != "superseded" and ("max_tokens" in n.input_params)
        ]
        if model_budget_notes:
            budget_alloc_str = "; ".join(model_budget_notes)
        else:
            budget_alloc_str = "0 LLM tokens allocated (deterministic local tool execution)."

        reused_all = list(dict.fromkeys(nid for t in strategy_transitions for nid in t.reused_node_ids))
        if (
            budget_summary.used_model_calls == 0
            and any(n.component_id == "tool.calculator" for n in graph.nodes)
        ):
            avoided_reason = (
                "Offloaded deterministic arithmetic directly to AST tool.calculator; "
                "avoided lightweight, advanced, and verifier LLM calls (0 model calls)."
            )
        elif reused_all:
            avoided_reason = (
                f"Reused completed intermediate nodes ({', '.join(reused_all)}) across escalation "
                "instead of re-executing completed upstream work."
            )
        elif not any(n.component_id == "model.verifier" for n in graph.nodes):
            avoided_reason = (
                "Avoided redundant model.verifier call (verification criteria satisfied by local checks or low-risk preference)."
            )
        else:
            avoided_reason = "All scheduled model and verification stages were required within policy bounds."

        verification_outcome_str = (
            "; ".join(
                f"{chk.check_name}={'passed' if chk.passed is True else ('failed' if chk.passed is False else 'unknown')}"
                for chk in verifications
            )
            if verifications
            else "No explicit verification checks executed."
        )
        decision_summary = RoutingDecisionSummaryDTO(
            detected_task_types=list(analysis.detected_task_types) or ["general_lookup"],
            complexity_band=analysis.complexity_band,
            complexity_score=analysis.complexity_score,
            complexity_signals=matched_signals,
            selected_components=list(dict.fromkeys(node.component_id for node in graph.nodes)),
            routing_rationale=public_graph.rationale or "Adaptive DAG routing.",
            budget_allocation=budget_alloc_str,
            avoided_calls_reason=avoided_reason,
            verification_outcome=verification_outcome_str,
            escalation_trigger=escalation_events[-1].trigger_reason if escalation_events else "None",
            strategy_changes=[
                f"Attempt {t.attempt}: {t.previous_strategy} -> {t.new_strategy} ({t.failure_category or 'recovery'}: {t.outcome})"
                for t in strategy_transitions
            ],
            final_stopping_reason=f"{term_reason} [{stopping_reason_code}]",
            is_legacy_partial=False,
        )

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
            session.add(
                VerificationEscalationEvent(
                    run_id=run_id,
                    event_type="routing_decision",
                    stage="decision_summary",
                    passed=(exec_status == "completed"),
                    confidence_score=confidence.score,
                    reason=decision_summary.routing_rationale[:500],
                    details_json=decision_summary.model_dump_json(),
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
            has_active_truncation=has_active_truncation,
        )
        if exec_status == "verification_failed":
            answer_assurance = "verification_failed"
        elif exec_status == "insufficient_evidence":
            answer_assurance = "abstained"
        elif has_active_truncation:
            answer_assurance = "unverified"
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
            strategy_transitions=strategy_transitions,
            routing_decision_summary=decision_summary,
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
