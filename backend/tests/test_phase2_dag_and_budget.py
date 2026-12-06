"""Tests for Phase 2 dynamic DAG planner, validator, async executor, and budget controller."""

import asyncio

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.engine.budget import BudgetController, BudgetExceededError
from app.engine.dag import DAGValidationError, WorkflowPlanner, validate_workflow_graph
from app.engine.estimator import ComplexityAnalysisInput, analyze_request_complexity
from app.engine.executor import AsyncDAGExecutor
from app.engine.verification import run_task_verifications
from app.main import create_app
from app.schemas.infer import InferRequest, WorkflowEdge, WorkflowGraph, WorkflowNodeSpec


def _app():
    return create_app(
        settings=Settings(_env_file=None, neuroroute_database_url="sqlite:///:memory:")
    )


def test_infer_request_schema_validation() -> None:
    for invalid_query in ("", " ", "   ", "\t\n  ", "\r\n\t"):
        with pytest.raises(ValidationError):
            InferRequest(query=invalid_query)
    with pytest.raises(ValidationError):
        InferRequest(query="hi", max_model_calls=99)
    req = InferRequest(query="What is 2+2?", optimization_preference="speed")
    assert req.optimization_preference == "speed"
    math_req = InferRequest(query="Calculate 247 * 36")
    assert math_req.query == "Calculate 247 * 36"


def test_dynamic_graph_composition_and_compound_planning() -> None:
    app = _app()
    planner: WorkflowPlanner = app.state.orchestrator._planner

    # 1. Pure arithmetic -> calculator only, no LLM
    math_req = InferRequest(query="Calculate 247 * 36")
    math_analysis = analyze_request_complexity(ComplexityAnalysisInput(query=math_req.query))
    math_graph = planner.plan_initial_graph(request=math_req, analysis=math_analysis)
    assert [n.component_id for n in math_graph.nodes] == ["tool.calculator"]

    # 2. Simple factual -> lightweight model
    simple_req = InferRequest(query="What is the capital of France?")
    simple_analysis = analyze_request_complexity(ComplexityAnalysisInput(query=simple_req.query))
    simple_graph = planner.plan_initial_graph(request=simple_req, analysis=simple_analysis)
    assert [n.component_id for n in simple_graph.nodes] == ["model.lightweight"]

    # 3. Compound doc + math -> parallel retrieve || calc -> synth -> verify
    comp_req = InferRequest(
        query="Based on the uploaded document, calculate 247 * 36 and compare the budget.",
        optimization_preference="reliability",
    )
    comp_analysis = analyze_request_complexity(
        ComplexityAnalysisInput(query=comp_req.query, available_document_count=1)
    )
    comp_graph = planner.plan_initial_graph(request=comp_req, analysis=comp_analysis)
    comp_ids = [n.component_id for n in comp_graph.nodes]
    assert "tool.tfidf_retriever" in comp_ids
    assert "tool.calculator" in comp_ids
    assert "model.advanced" in comp_ids
    assert "model.verifier" in comp_ids
    # Parallel branches have empty dependencies
    ret_node = next(n for n in comp_graph.nodes if n.component_id == "tool.tfidf_retriever")
    calc_node = next(n for n in comp_graph.nodes if n.component_id == "tool.calculator")
    assert ret_node.dependencies == []
    assert calc_node.dependencies == []


def test_dag_validator_rejects_cycles_and_unknown_components() -> None:
    app = _app()
    registry = app.state.component_registry

    cyclic = WorkflowGraph(
        graph_id="cyc1",
        nodes=[
            WorkflowNodeSpec(node_id="a", component_id="tool.calculator", dependencies=["b"]),
            WorkflowNodeSpec(node_id="b", component_id="tool.calculator", dependencies=["a"]),
        ],
        edges=[WorkflowEdge(source="a", target="b"), WorkflowEdge(source="b", target="a")],
        rationale="cycle test",
    )
    with pytest.raises(DAGValidationError, match="cycle"):
        validate_workflow_graph(cyclic, registry=registry, max_nodes=10)

    unknown = WorkflowGraph(
        graph_id="unk1",
        nodes=[
            WorkflowNodeSpec(node_id="a", component_id="tool.shell_exec", dependencies=[]),
        ],
        edges=[],
        rationale="unknown test",
    )
    with pytest.raises(DAGValidationError, match="allowlisted"):
        validate_workflow_graph(unknown, registry=registry, max_nodes=10)


async def test_executor_dependency_skip_and_concurrent_budget_reservation() -> None:
    app = _app()
    executor = AsyncDAGExecutor(registry=app.state.component_registry, max_nodes=10)

    # Failed calc_1 should cause dependent synth_1 to be skipped
    graph = WorkflowGraph(
        graph_id="skip1",
        nodes=[
            WorkflowNodeSpec(
                node_id="calc_1",
                component_id="tool.calculator",
                input_params={"expression": "1 / 0"},
                dependencies=[],
            ),
            WorkflowNodeSpec(
                node_id="synth_1",
                component_id="model.lightweight",
                input_params={"prompt": "Summarize"},
                dependencies=["calc_1"],
            ),
        ],
        edges=[WorkflowEdge(source="calc_1", target="synth_1")],
        rationale="skip test",
    )
    budget = BudgetController(
        max_model_calls=2,
        max_execution_seconds=10.0,
        max_token_budget=1000,
        max_escalations=1,
    )
    await executor.execute_graph(graph=graph, base_query="test", budget=budget)
    assert graph.nodes[0].status == "failed"
    assert graph.nodes[1].status == "skipped"

    # Concurrent budget reservation: only 1 of 3 concurrent callers succeeds when max_model_calls=1
    tight_budget = BudgetController(
        max_model_calls=1,
        max_execution_seconds=10.0,
        max_token_budget=1000,
        max_escalations=0,
    )

    async def _try_reserve() -> bool:
        try:
            await tight_budget.reserve_model_call()
            return True
        except BudgetExceededError:
            return False

    results = await asyncio.gather(_try_reserve(), _try_reserve(), _try_reserve())
    assert sum(1 for r in results if r) == 1


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("(2+3)*4", "(2+3)*4"),
        ("12*(3+4)", "12*(3+4)"),
        ("sqrt(16)+2", "sqrt(16)+2"),
        ("1,000*3", "1000*3"),
    ],
)
def test_phase3_arithmetic_expression_extraction(query: str, expected: str) -> None:
    analysis = analyze_request_complexity(ComplexityAnalysisInput(query=query))
    assert analysis.extracted_math_expression is not None
    assert analysis.extracted_math_expression.replace(",", "") == expected


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("The result is 8,892.", True),
        ("The result is 18892.", False),
        ("The result is 8892.5.", False),
    ],
)
def test_phase3_complete_numeric_verification(answer: str, expected: bool) -> None:
    analysis = analyze_request_complexity(ComplexityAnalysisInput(query="Calculate 247 * 36"))
    checks, _, _ = run_task_verifications(
        analysis=analysis,
        outputs={
            "calc_1": {
                "expression": "247 * 36",
                "formatted_result": "8892",
                "result": 8892,
            }
        },
        final_answer=answer,
    )
    arithmetic = next(c for c in checks if "arithmetic" in c.check_name)
    assert arithmetic.passed is expected


@pytest.mark.parametrize(
    ("query", "expected_math"),
    [
        ("2026-12-02", None),
        ("Call 555-123-4567", None),
        ("ID ABC-123-456", None),
        ("12*3? Also name the capital of France", "12*3"),
        ("$50 per seat, 3 seats: total cost?", None),
    ],
)
def test_phase3_identifier_and_dollar_queries_not_pure_math(query: str, expected_math: str | None) -> None:
    analysis = analyze_request_complexity(ComplexityAnalysisInput(query=query))
    assert analysis.extracted_math_expression == expected_math
    app = _app()
    planner: WorkflowPlanner = app.state.orchestrator._planner
    graph = planner.plan_initial_graph(
        request=InferRequest(query=query),
        analysis=analysis,
    )
    if expected_math is None:
        assert all(node.component_id != "tool.calculator" for node in graph.nodes)


def test_phase3_no_document_source_query_and_structured_non_json() -> None:
    source_analysis = analyze_request_complexity(
        ComplexityAnalysisInput(query="What is the source of the Nile?", available_document_count=0)
    )
    assert "document_grounding" not in source_analysis.detected_task_types

    bullet_analysis = analyze_request_complexity(
        ComplexityAnalysisInput(query="Answer with bullets.")
    )
    table_analysis = analyze_request_complexity(
        ComplexityAnalysisInput(query="Return it as a markdown table.")
    )
    assert bullet_analysis.structured_output_format == "bullets"
    assert table_analysis.structured_output_format == "table"
