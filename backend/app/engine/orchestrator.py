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
from app.engine.dag import WorkflowPlanner
from app.engine.estimator import ComplexityAnalysisInput, analyze_request_complexity
from app.engine.executor import AsyncDAGExecutor, DAGExecutionState
from app.engine.optimizer import RoutingOptimizer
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


def _extract_final_answer(outputs: dict[str, dict[str, Any]]) -> str | None:
    for key in reversed(list(outputs.keys())):
        out = outputs[key]
        if key.startswith("synth") and "content" in out:
            return str(out["content"])
        if key.startswith("vision") and "response" in out:
            return str(out["response"])
        if key.startswith("calc") and "formatted_result" in out:
            return str(out["formatted_result"])
    return None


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

        final_answer = _extract_final_answer(state.outputs)
        verifications, citations, missing_evidence = run_task_verifications(
            analysis=analysis,
            outputs=state.outputs,
            final_answer=final_answer,
        )
        confidence = estimate_confidence(
            nodes=graph.nodes,
            verifications=verifications,
            final_answer=final_answer,
            missing_evidence=missing_evidence,
        )

        # 4. Bounded Automatic Escalation Loop
        escalation_events: list[EscalationEventDTO] = []
        while True:
            failed_verification = any(v.passed is False for v in verifications)
            low_confidence = confidence.level in {"low", "insufficient"}
            if not (failed_verification or low_confidence):
                break
            if state.termination_reason == "budget_exhausted":
                break

            try:
                attempt = await budget.reserve_escalation()
            except BudgetExceededError as exc:
                state.warnings.append(f"Escalation halted: {exc.reason}")
                break

            trigger = (
                "; ".join(v.details for v in verifications if v.passed is False)
                or f"Confidence level '{confidence.level}'"
            )[:300]

            added_nodes: list[WorkflowNodeSpec] = []
            added_edges: list[WorkflowEdge] = []
            action_desc = ""

            # Determine justified corrective action
            synth_nodes = [n for n in graph.nodes if n.node_id.startswith("synth")]
            last_synth = synth_nodes[-1] if synth_nodes else None
            ret_nodes = [n for n in graph.nodes if n.node_id.startswith("retrieve")]

            if missing_evidence and ret_nodes and attempt == 1:
                esc_ret_id = f"retrieve_esc_{attempt}"
                esc_synth_id = f"synth_esc_{attempt}"
                added_nodes.append(
                    WorkflowNodeSpec(
                        node_id=esc_ret_id,
                        component_id="tool.tfidf_retriever",
                        input_params={
                            "query": request.query,
                            "document_ids": request.document_ids,
                            "top_k": 8,
                            "min_score": 0.01,
                        },
                        dependencies=[],
                        output_bindings={"hits": "retrieved_hits"},
                        required_capabilities=["lexical_retrieval"],
                        timeout_seconds=5.0,
                    )
                )
                added_nodes.append(
                    WorkflowNodeSpec(
                        node_id=esc_synth_id,
                        component_id="model.advanced",
                        input_params={"prompt": request.query, "max_tokens": 512, "temperature": 0.1},
                        dependencies=[esc_ret_id],
                        output_bindings={"content": "candidate_answer"},
                        required_capabilities=["text_generation"],
                        timeout_seconds=20.0,
                    )
                )
                added_edges.append(WorkflowEdge(source=esc_ret_id, target=esc_synth_id))
                action_desc = "Relaxed retrieval threshold (min_score=0.01) + advanced synthesis."
            elif last_synth is not None:
                esc_synth_id = f"synth_esc_{attempt}"
                esc_ver_id = f"verify_esc_{attempt}"
                added_nodes.append(
                    WorkflowNodeSpec(
                        node_id=esc_synth_id,
                        component_id="model.advanced",
                        input_params={
                            "prompt": request.query,
                            "max_tokens": min(1024, request.max_token_budget),
                            "temperature": 0.0,
                        },
                        dependencies=list(last_synth.dependencies),
                        output_bindings={"content": "candidate_answer"},
                        required_capabilities=["reasoning_llm"],
                        timeout_seconds=20.0,
                    )
                )
                for dep in last_synth.dependencies:
                    added_edges.append(WorkflowEdge(source=dep, target=esc_synth_id))
                added_nodes.append(
                    WorkflowNodeSpec(
                        node_id=esc_ver_id,
                        component_id="model.verifier",
                        input_params={
                            "query": request.query,
                            "candidate_answer": f"${esc_synth_id}.content",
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
                escalation_events.append(
                    EscalationEventDTO(
                        attempt=attempt,
                        trigger_reason=trigger,
                        action_taken="No safe corrective node available; terminating honestly.",
                        added_node_ids=[],
                        succeeded=False,
                    )
                )
                break

            if len(graph.nodes) + len(added_nodes) > self._settings.neuroroute_max_graph_nodes:
                state.warnings.append("Graph node cap reached; cannot append escalation nodes.")
                break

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

            final_answer = _extract_final_answer(state.outputs) or final_answer
            verifications, citations, missing_evidence = run_task_verifications(
                analysis=analysis,
                outputs=state.outputs,
                final_answer=final_answer,
            )
            confidence = estimate_confidence(
                nodes=graph.nodes,
                verifications=verifications,
                final_answer=final_answer,
                missing_evidence=missing_evidence,
            )
            esc_ok = not any(v.passed is False for v in verifications) and confidence.level in {
                "high",
                "medium",
            }
            escalation_events.append(
                EscalationEventDTO(
                    attempt=attempt,
                    trigger_reason=trigger,
                    action_taken=action_desc,
                    added_node_ids=[n.node_id for n in added_nodes],
                    succeeded=esc_ok,
                )
            )

        # 5. Final status & termination reason
        total_latency_ms = round((time.monotonic() - start_mono) * 1000.0, 2)
        if state.termination_reason == "budget_exhausted":
            exec_status: ExecutionStatus = "budget_exhausted"
            term_reason = "Terminated cleanly due to computational budget limit."
        elif missing_evidence and (final_answer is None or confidence.level == "insufficient"):
            exec_status = "insufficient_evidence"
            term_reason = "Insufficient supporting evidence in indexed documents."
            if final_answer is None:
                final_answer = (
                    "Insufficient evidence found in the provided documents to answer reliably."
                )
        elif final_answer is None:
            exec_status = "failed"
            term_reason = "All synthesis/tool paths failed or were cancelled."
        elif any(n.status == "failed" for n in graph.nodes):
            exec_status = "partial"
            term_reason = "Completed with partial node failures."
        else:
            exec_status = "completed"
            term_reason = (
                "Completed after bounded escalation."
                if escalation_events
                else "Completed within initial workflow and budget."
            )

        # 6. Persist Run + Workflow Details + Verification/Escalation Events in SQLite
        run_id = self._telemetry.record_run(
            endpoint="/api/v1/infer",
            request_summary=request.query[:300],
            status=exec_status,
            complexity_tier=analysis.complexity_band,
            complexity_score=analysis.complexity_score,
            total_latency_ms=total_latency_ms,
            components=state.telemetry_items,
        )

        budget_summary = budget.summary()
        with session_scope(self._session_factory) as session:
            session.add(
                WorkflowRunDetail(
                    run_id=run_id,
                    optimization_preference=request.optimization_preference,
                    workflow_json=graph.model_dump_json(),
                    revisions_json=json.dumps([r.model_dump(mode="json") for r in revisions]),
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
        return InferResponse(
            run_id=run_id,
            request_analysis=analysis,
            workflow_graph=graph,
            graph_revisions=revisions,
            final_answer=final_answer,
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
            budget_usage=budget_summary,
            termination_reason=term_reason,
            warnings=state.warnings,
            limitations=list(dict.fromkeys(analysis.known_limitations + confidence.known_limitations)),
        )
