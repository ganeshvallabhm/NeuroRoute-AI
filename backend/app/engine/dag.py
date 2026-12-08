"""Compositional Dynamic DAG Planner and strict pre-execution DAG Validator."""

from collections import deque
import re
from typing import Literal
from uuid import uuid4

from app.components.registry import ComponentRegistry
from app.core.config import Settings
from app.engine.estimator import ComplexityAnalysisOutput, remaining_non_math_words
from app.engine.optimizer import RoutingOptimizer
from app.engine.stopping import requires_model_verifier
from app.schemas.infer import (
    InferRequest,
    OptimizationPreference,
    WorkflowEdge,
    WorkflowGraph,
    WorkflowNodeSpec,
)


def is_thinking_capable_model(provider: str | None, model_id: str | None) -> bool:
    """Return True when a model allocates internal thinking tokens from the output budget."""
    normalized_model = (model_id or "").strip().lower()
    if not normalized_model:
        return False
    if provider is not None and provider != "gemini":
        return "thinking" in normalized_model or "reasoner" in normalized_model
    if "lite" in normalized_model:
        return False
    return (
        normalized_model.startswith("gemini-3")
        or normalized_model.startswith("gemini-2.5")
        or "thinking" in normalized_model
        or "pro" in normalized_model
    )


def _thinking_overhead_tokens(
    *,
    provider: str | None,
    model_id: str | None,
    reasoning_effort: Literal["minimal", "low", "medium", "high"] | None,
    role: Literal["synth", "verifier", "vision"] = "synth",
) -> int:
    if not is_thinking_capable_model(provider, model_id):
        return 0
    if role == "synth":
        if reasoning_effort == "high":
            return 1280
        if reasoning_effort == "medium":
            return 960
        if reasoning_effort == "low":
            return 768
        return 0
    if reasoning_effort == "high":
        return 768
    if reasoning_effort == "medium":
        return 512
    if reasoning_effort == "low":
        return 256
    return 0


def slot_provider_and_model(
    settings: Settings,
    component_id: str,
) -> tuple[str | None, str | None]:
    """Resolve configured (provider, model_id) for an allowlisted model/vision slot."""
    mapping = {
        "model.lightweight": (
            settings.neuroroute_lightweight_provider,
            settings.neuroroute_lightweight_model_id,
        ),
        "model.advanced": (
            settings.neuroroute_advanced_provider,
            settings.neuroroute_advanced_model_id,
        ),
        "model.vision": (
            settings.neuroroute_vision_provider,
            settings.neuroroute_vision_model_id,
        ),
        "tool.vision_handler": (
            settings.neuroroute_vision_provider,
            settings.neuroroute_vision_model_id,
        ),
        "model.verifier": (
            settings.neuroroute_verifier_provider,
            settings.neuroroute_verifier_model_id,
        ),
    }
    return mapping.get(component_id, (None, None))


def allocate_output_budget(
    *,
    analysis: ComplexityAnalysisOutput,
    preference: OptimizationPreference,
    role: Literal["synth", "verifier", "vision"],
    max_token_budget: int,
    model_id: str | None = None,
    provider: str | None = None,
    reasoning_effort: Literal["minimal", "low", "medium", "high"] | None = None,
) -> int:
    """Allocate a task- and thinking-aware output budget clamped by remaining token budget."""
    cap = min(4096, max(1, max_token_budget))
    overhead = _thinking_overhead_tokens(
        provider=provider,
        model_id=model_id,
        reasoning_effort=reasoning_effort,
        role=role,
    )
    if role == "verifier":
        table = {"speed": 64, "cost_efficiency": 64, "balanced": 96, "reliability": 128}
        return min(table[preference] + overhead, cap)
    if role == "vision":
        table = {"speed": 128, "cost_efficiency": 160, "balanced": 256, "reliability": 384}
        return min(table[preference] + overhead, cap)

    band = analysis.complexity_band
    if band == "trivial_lookup":
        table = {"speed": 96, "cost_efficiency": 128, "balanced": 160, "reliability": 256}
        base = table[preference]
    elif band == "focused_single_tool" and analysis.structured_output_requested:
        table = {"speed": 224, "cost_efficiency": 256, "balanced": 320, "reliability": 512}
        base = table[preference]
    elif band == "focused_single_tool":
        table = {"speed": 192, "cost_efficiency": 224, "balanced": 320, "reliability": 512}
        base = table[preference]
    elif band in {"compound_multitool", "deep_multimodal_synthesis"}:
        table = {"speed": 448, "cost_efficiency": 512, "balanced": 768, "reliability": 1024}
        base = table[preference]
    else:
        table = {"speed": 384, "cost_efficiency": 448, "balanced": 640, "reliability": 896}
        base = table[preference]
    return min(base + overhead, cap)


def select_reasoning_effort(
    *,
    analysis: ComplexityAnalysisOutput,
    preference: OptimizationPreference,
    role: Literal["synth", "verifier", "vision"],
) -> Literal["minimal", "low", "medium", "high"]:
    """Choose reasoning effort supported by Gemini-3-class adapters by task complexity."""
    if role == "verifier":
        return "minimal" if preference != "reliability" else "low"
    if role == "vision":
        return "minimal" if preference in {"speed", "cost_efficiency"} else "low"
    if preference == "speed":
        return "minimal"
    if preference == "cost_efficiency":
        return "low" if "multi_step_reasoning" in analysis.detected_task_types else "minimal"
    if preference == "reliability":
        return "low" if analysis.complexity_band == "trivial_lookup" else "medium"
    if analysis.complexity_band in {"compound_multitool", "deep_multimodal_synthesis"}:
        return "medium"
    if analysis.complexity_band == "trivial_lookup":
        return "minimal"
    return "low"


def adapt_budget_for_truncation(
    *,
    previous_max_tokens: int,
    previous_reasoning_effort: Literal["minimal", "low", "medium", "high"] | None,
    remaining_token_budget: int,
    role: Literal["synth", "verifier", "vision"] = "synth",
    model_id: str | None = None,
    provider: str | None = None,
    max_cap: int = 2048,
) -> tuple[int, Literal["minimal", "low", "medium", "high"] | None, bool, str]:
    """Adapt (max_tokens, reasoning_effort) after MAX_TOKENS truncation without repeating configs."""
    step_down: dict[str | None, Literal["minimal", "low", "medium", "high"] | None] = {
        "high": "medium",
        "medium": "low",
        "low": "minimal",
        "minimal": "minimal",
        None: "minimal" if is_thinking_capable_model(provider, model_id) else None,
    }
    new_effort = step_down.get(previous_reasoning_effort, previous_reasoning_effort)
    effective_cap = min(max_cap, 4096, max(1, remaining_token_budget))
    if role == "verifier":
        desired_tokens = max(previous_max_tokens * 2, previous_max_tokens + 128, 256)
    else:
        desired_tokens = max(previous_max_tokens * 2, previous_max_tokens + 512, 1024)
    new_max_tokens = min(desired_tokens, effective_cap)
    if effective_cap > previous_max_tokens and new_max_tokens <= previous_max_tokens:
        new_max_tokens = min(previous_max_tokens + 256, effective_cap)
    if remaining_token_budget > 0 and new_max_tokens < previous_max_tokens and effective_cap >= previous_max_tokens:
        new_max_tokens = previous_max_tokens

    changed = (new_max_tokens > previous_max_tokens) or (new_effort != previous_reasoning_effort)
    note = (
        f"max_tokens {previous_max_tokens}->{new_max_tokens}, "
        f"reasoning_effort {previous_reasoning_effort}->{new_effort}"
    )
    return new_max_tokens, new_effort, changed, note


def build_task_system_prompt(analysis: ComplexityAnalysisOutput) -> str | None:
    """Return concise format discipline instructions when structured output is requested."""
    if analysis.structured_output_requested and analysis.structured_output_format == "json":
        return (
            "Return only raw valid JSON matching the requested schema. "
            "Do not wrap the response in markdown code fences or include extra prose."
        )
    return None


class DAGValidationError(ValueError):
    """Raised when a generated workflow graph fails structural, allowlist, or bound checks."""


_INTERNAL_OUTPUT_REF_RE = re.compile(r"^\$([A-Za-z_][A-Za-z0-9_-]*)\.([A-Za-z_][A-Za-z0-9_]*)$")


def validate_workflow_graph(
    graph: WorkflowGraph,
    *,
    registry: ComponentRegistry,
    max_nodes: int,
) -> list[str]:
    """Validate DAG uniqueness, allowlist, bindings, resource bounds, and acyclicity.

    Returns topological node_id execution order if valid; raises DAGValidationError otherwise.
    """
    if not graph.nodes:
        raise DAGValidationError("Workflow graph must contain at least one node.")
    if len(graph.nodes) > max_nodes:
        raise DAGValidationError(
            f"Workflow graph node count ({len(graph.nodes)}) exceeds max ({max_nodes})."
        )

    node_map: dict[str, WorkflowNodeSpec] = {}
    for node in graph.nodes:
        if node.node_id in node_map:
            raise DAGValidationError(f"Duplicate node_id detected: '{node.node_id}'.")
        if not registry.is_allowlisted(node.component_id):
            raise DAGValidationError(
                f"Component '{node.component_id}' on node '{node.node_id}' is not allowlisted."
            )
        if node.timeout_seconds <= 0:
            raise DAGValidationError(
                f"Node '{node.node_id}' has invalid timeout ({node.timeout_seconds}s)."
            )
        node_map[node.node_id] = node

    # Validate dependencies & output references ($upstream_id.field)
    in_degree: dict[str, int] = {nid: 0 for nid in node_map}
    adj: dict[str, list[str]] = {nid: [] for nid in node_map}

    declared_edges: set[tuple[str, str]] = set()
    for edge in graph.edges:
        if edge.source not in node_map:
            raise DAGValidationError(
                f"Edge references unknown source node '{edge.source}'."
            )
        if edge.target not in node_map:
            raise DAGValidationError(
                f"Edge references unknown target node '{edge.target}'."
            )
        pair = (edge.source, edge.target)
        if pair in declared_edges:
            raise DAGValidationError(
                f"Duplicate edge detected from '{edge.source}' to '{edge.target}'."
            )
        declared_edges.add(pair)
        target = node_map[edge.target]
        if edge.source not in target.dependencies:
            raise DAGValidationError(
                f"Edge '{edge.source}' -> '{edge.target}' is inconsistent with node dependencies."
            )

    for node in graph.nodes:
        for dep_id in node.dependencies:
            if dep_id not in node_map:
                raise DAGValidationError(
                    f"Node '{node.node_id}' depends on unknown node '{dep_id}'."
                )
            if dep_id == node.node_id:
                raise DAGValidationError(f"Self-dependency cycle on node '{node.node_id}'.")
            adj[dep_id].append(node.node_id)
            in_degree[node.node_id] += 1
            if (dep_id, node.node_id) not in declared_edges:
                raise DAGValidationError(
                    f"Dependency '{dep_id}' -> '{node.node_id}' has no corresponding graph edge."
                )

        for param_val in node.input_params.values():
            if isinstance(param_val, str):
                match = _INTERNAL_OUTPUT_REF_RE.match(param_val)
                if match is None:
                    continue
                ref_node, ref_field = match.groups()
                if ref_node not in node.dependencies:
                    raise DAGValidationError(
                        f"Node '{node.node_id}' references output '{param_val}' "
                        f"without declaring '{ref_node}' as a dependency."
                    )
                upstream = node_map[ref_node]
                if ref_field not in upstream.output_bindings:
                    raise DAGValidationError(
                        f"Node '{node.node_id}' references unknown output field "
                        f"'{ref_field}' on '{ref_node}'."
                    )

    # Kahn's topological sort for cycle detection
    queue = deque([nid for nid, deg in in_degree.items() if deg == 0])
    topo_order: list[str] = []
    while queue:
        current = queue.popleft()
        topo_order.append(current)
        for nxt in adj[current]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                queue.append(nxt)

    if len(topo_order) != len(node_map):
        raise DAGValidationError("Workflow graph contains a cycle and is not a valid DAG.")

    return topo_order


class WorkflowPlanner:
    """Dynamically composes validated computational DAGs from request signals & optimizer."""

    def __init__(
        self,
        *,
        registry: ComponentRegistry,
        optimizer: RoutingOptimizer,
        settings: Settings,
    ) -> None:
        self._registry = registry
        self._optimizer = optimizer
        self._settings = settings

    def plan_initial_graph(
        self,
        *,
        request: InferRequest,
        analysis: ComplexityAnalysisOutput,
    ) -> WorkflowGraph:
        """Build a bespoke DAG tailored to capabilities, budget, preference, and history."""
        nodes: list[WorkflowNodeSpec] = []
        edges: list[WorkflowEdge] = []
        rationale_parts: list[str] = []

        has_image = bool(request.image_base64)
        needs_doc = "document_grounding" in analysis.detected_task_types
        needs_math = "arithmetic_calculation" in analysis.detected_task_types
        needs_reasoning = "multi_step_reasoning" in analysis.detected_task_types
        pure_math = (
            needs_math
            and analysis.extracted_math_expression is not None
            and analysis.expression_coverage >= 0.75
            and len(
                remaining_non_math_words(
                    analysis.query,
                    analysis.extracted_math_expression,
                    matched_span=analysis.matched_math_span,
                )
            )
            <= 2
            and not needs_doc
            and not has_image
            and not needs_reasoning
            and not analysis.structured_output_requested
        )

        # 1. Pure deterministic math -> calculator only, zero LLM calls
        if pure_math:
            nodes.append(
                WorkflowNodeSpec(
                    node_id="calc_1",
                    component_id="tool.calculator",
                    input_params={"expression": analysis.extracted_math_expression},
                    dependencies=[],
                    output_bindings={"result": "calc_result", "formatted_result": "calc_text"},
                    required_capabilities=["deterministic_arithmetic"],
                    timeout_seconds=2.0,
                )
            )
            rationale_parts.append("Pure arithmetic expression routed directly to AST calculator without LLM.")
            graph = WorkflowGraph(
                graph_id=uuid4().hex[:12],
                revision=0,
                nodes=nodes,
                edges=edges,
                rationale=" ".join(rationale_parts),
            )
            validate_workflow_graph(
                graph,
                registry=self._registry,
                max_nodes=self._settings.neuroroute_max_graph_nodes,
            )
            return graph

        # 2. Parallel tool / modality branches
        synthesis_deps: list[str] = []

        if needs_doc:
            top_k = {"speed": 2, "cost_efficiency": 3, "balanced": 4, "reliability": 5}[
                request.optimization_preference
            ]
            nodes.append(
                WorkflowNodeSpec(
                    node_id="retrieve_1",
                    component_id="tool.tfidf_retriever",
                    input_params={
                        "query": request.query,
                        "document_ids": request.document_ids,
                        "top_k": top_k,
                        "min_score": 0.05,
                    },
                    dependencies=[],
                    output_bindings={"hits": "retrieved_hits"},
                    required_capabilities=["lexical_retrieval"],
                    timeout_seconds=5.0,
                )
            )
            synthesis_deps.append("retrieve_1")
            rationale_parts.append("Added lexical TF-IDF retrieval node.")

        if needs_math and analysis.extracted_math_expression:
            nodes.append(
                WorkflowNodeSpec(
                    node_id="calc_1",
                    component_id="tool.calculator",
                    input_params={"expression": analysis.extracted_math_expression},
                    dependencies=[],
                    output_bindings={"formatted_result": "calc_text"},
                    required_capabilities=["deterministic_arithmetic"],
                    timeout_seconds=2.0,
                )
            )
            synthesis_deps.append("calc_1")
            rationale_parts.append("Added parallel deterministic calculator node.")

        if has_image:
            vision_provider, vision_model_id = slot_provider_and_model(
                self._settings, "model.vision"
            )
            vision_effort = select_reasoning_effort(
                analysis=analysis,
                preference=request.optimization_preference,
                role="vision",
            )
            nodes.append(
                WorkflowNodeSpec(
                    node_id="vision_1",
                    component_id="tool.vision_handler",
                    input_params={
                        "prompt": request.query,
                        "image_base64": request.image_base64,
                        "content_type": request.image_content_type,
                        "max_tokens": allocate_output_budget(
                            analysis=analysis,
                            preference=request.optimization_preference,
                            role="vision",
                            max_token_budget=request.max_token_budget,
                            provider=vision_provider,
                            model_id=vision_model_id,
                            reasoning_effort=vision_effort,
                        ),
                        "reasoning_effort": vision_effort,
                    },
                    dependencies=[],
                    output_bindings={"response": "vision_answer"},
                    required_capabilities=["multimodal_vision"],
                    timeout_seconds=min(request.max_execution_seconds, 25.0),
                )
            )
            synthesis_deps.append("vision_1")
            rationale_parts.append("Added bounded vision handler node.")

        # 3. Synthesis / Generation node (if not purely handled by vision alone)
        missing_required_doc = (
            needs_doc
            and analysis.available_document_count == 0
            and not request.document_ids
        )
        missing_required_image = (
            "vision_referenced_missing_image" in analysis.detected_task_types
            and not has_image
        )
        if (
            not missing_required_doc
            and not missing_required_image
            and (not has_image or needs_doc or needs_math or needs_reasoning)
        ):
            default_model = "model.lightweight"
            if request.optimization_preference == "speed":
                default_model = "model.lightweight"
            elif request.optimization_preference == "cost_efficiency":
                default_model = "model.advanced" if needs_reasoning else "model.lightweight"
            elif (
                request.optimization_preference == "reliability"
                or needs_reasoning
                or (needs_doc and needs_math)
                or analysis.complexity_score >= 0.45
            ):
                default_model = "model.advanced"

            if request.optimization_preference == "reliability":
                chosen_model = "model.advanced"
                opt_reason = (
                    "Reliability preference requires model.advanced; historical routing "
                    "cannot bypass the explicit reliability constraint."
                )
            else:
                chosen_model, opt_reason = self._optimizer.select_preferred_model_component(
                    capability_key=analysis.complexity_band,
                    default_component=default_model,
                    eligible_components=["model.lightweight", "model.advanced"],
                    preference=request.optimization_preference,
                )
            rationale_parts.append(opt_reason)

            synth_id = "synth_1"
            synth_provider, synth_model_id = slot_provider_and_model(self._settings, chosen_model)
            synth_effort = select_reasoning_effort(
                analysis=analysis,
                preference=request.optimization_preference,
                role="synth",
            )
            synth_params: dict[str, object] = {
                "prompt": request.query,
                "max_tokens": allocate_output_budget(
                    analysis=analysis,
                    preference=request.optimization_preference,
                    role="synth",
                    max_token_budget=request.max_token_budget,
                    provider=synth_provider,
                    model_id=synth_model_id,
                    reasoning_effort=synth_effort,
                ),
                "temperature": 0.0 if analysis.structured_output_format == "json" else (0.1 if (needs_doc or needs_math) else 0.2),
                "reasoning_effort": synth_effort,
            }
            system_prompt = build_task_system_prompt(analysis)
            if system_prompt is not None:
                synth_params["system_prompt"] = system_prompt
            nodes.append(
                WorkflowNodeSpec(
                    node_id=synth_id,
                    component_id=chosen_model,
                    input_params=synth_params,
                    dependencies=list(synthesis_deps),
                    output_bindings={"content": "candidate_answer"},
                    required_capabilities=["text_generation"],
                    timeout_seconds=min(request.max_execution_seconds, 25.0),
                )
            )
            for dep in synthesis_deps:
                edges.append(WorkflowEdge(source=dep, target=synth_id))

            # 4. Task-aware verifier node aligned with stopping policy
            should_verify = (
                request.max_model_calls >= 2
                and requires_model_verifier(
                    analysis=analysis,
                    preference=request.optimization_preference,
                )
            )
            if should_verify:
                ver_provider, ver_model_id = slot_provider_and_model(
                    self._settings, "model.verifier"
                )
                ver_effort = select_reasoning_effort(
                    analysis=analysis,
                    preference=request.optimization_preference,
                    role="verifier",
                )
                nodes.append(
                    WorkflowNodeSpec(
                        node_id="verify_1",
                        component_id="model.verifier",
                        input_params={
                            "query": request.query,
                            "candidate_answer": "$synth_1.content",
                            "max_tokens": allocate_output_budget(
                                analysis=analysis,
                                preference=request.optimization_preference,
                                role="verifier",
                                max_token_budget=request.max_token_budget,
                                provider=ver_provider,
                                model_id=ver_model_id,
                                reasoning_effort=ver_effort,
                            ),
                            "reasoning_effort": ver_effort,
                        },
                        dependencies=[synth_id],
                        output_bindings={"verdict_text": "verifier_verdict"},
                        required_capabilities=["verification"],
                        timeout_seconds=min(request.max_execution_seconds, 20.0),
                    )
                )
                edges.append(WorkflowEdge(source=synth_id, target="verify_1", binding="content"))
                rationale_parts.append("Added separate heuristic verifier node.")

        graph = WorkflowGraph(
            graph_id=uuid4().hex[:12],
            revision=0,
            nodes=nodes,
            edges=edges,
            rationale=" ".join(rationale_parts),
        )
        validate_workflow_graph(
            graph,
            registry=self._registry,
            max_nodes=self._settings.neuroroute_max_graph_nodes,
        )
        return graph
