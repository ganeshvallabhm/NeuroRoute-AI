"""Compositional Dynamic DAG Planner and strict pre-execution DAG Validator."""

from collections import deque
import re
from uuid import uuid4

from app.components.registry import ComponentRegistry
from app.core.config import Settings
from app.engine.estimator import ComplexityAnalysisOutput
from app.engine.optimizer import RoutingOptimizer
from app.schemas.infer import (
    InferRequest,
    WorkflowEdge,
    WorkflowGraph,
    WorkflowNodeSpec,
)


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
            and len(re.findall(r"[A-Za-z0-9]+", re.sub(re.escape(analysis.extracted_math_expression), " ", analysis.query, flags=re.IGNORECASE))) <= 3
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
            nodes.append(
                WorkflowNodeSpec(
                    node_id="retrieve_1",
                    component_id="tool.tfidf_retriever",
                    input_params={
                        "query": request.query,
                        "document_ids": request.document_ids,
                        "top_k": 5 if request.optimization_preference != "speed" else 3,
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
            nodes.append(
                WorkflowNodeSpec(
                    node_id="vision_1",
                    component_id="tool.vision_handler",
                    input_params={
                        "prompt": request.query,
                        "image_base64": request.image_base64,
                        "content_type": request.image_content_type,
                        "max_tokens": min(512, request.max_token_budget),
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
            if (
                request.optimization_preference == "reliability"
                or needs_reasoning
                or (needs_doc and needs_math)
                or analysis.complexity_score >= 0.45
            ):
                default_model = "model.advanced"
            if request.optimization_preference in {"speed", "cost_efficiency"} and not needs_reasoning:
                default_model = "model.lightweight"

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
            nodes.append(
                WorkflowNodeSpec(
                    node_id=synth_id,
                    component_id=chosen_model,
                    input_params={
                        "prompt": request.query,
                        "max_tokens": min(
                            1024 if chosen_model == "model.advanced" else 512,
                            request.max_token_budget,
                        ),
                        "temperature": 0.1 if (needs_doc or needs_math) else 0.2,
                    },
                    dependencies=list(synthesis_deps),
                    output_bindings={"content": "candidate_answer"},
                    required_capabilities=["text_generation"],
                    timeout_seconds=min(request.max_execution_seconds, 25.0),
                )
            )
            for dep in synthesis_deps:
                edges.append(WorkflowEdge(source=dep, target=synth_id))

            # 4. Conditional separate verifier node (reliability or high-risk compound reasoning)
            should_verify = (
                request.optimization_preference == "reliability"
                or (
                    analysis.verification_required
                    and request.optimization_preference != "speed"
                    and request.max_model_calls >= 2
                    and (needs_reasoning or (needs_doc and needs_math))
                )
            )
            if should_verify:
                nodes.append(
                    WorkflowNodeSpec(
                        node_id="verify_1",
                        component_id="model.verifier",
                        input_params={
                            "query": request.query,
                            "candidate_answer": "$synth_1.content",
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
