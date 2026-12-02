"""Unit and API tests for the safe AST-validated deterministic calculator."""

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.main import create_app
from app.tools.calculator import CalculatorValidationError, evaluate_expression


def _isolated_client() -> TestClient:
    app = create_app(
        settings=Settings(_env_file=None, neuroroute_database_url="sqlite:///:memory:")
    )
    return TestClient(app)


def test_valid_deterministic_expressions_without_llm() -> None:
    val, duration = evaluate_expression("247 * 36")
    assert val == 8892
    assert duration >= 0.0

    assert evaluate_expression("(10 + 5) * 3 - 7 % 4")[0] == 42
    assert evaluate_expression("2 ** 10")[0] == 1024
    assert evaluate_expression("sqrt(144) + round(3.14159, 2)")[0] == pytest.approx(15.14)
    assert evaluate_expression("min(12, 4, 9) + max(1, 8)")[0] == 12


@pytest.mark.parametrize(
    "unsafe_expr",
    [
        "__import__('os').system('echo pwned')",
        "eval('1+1')",
        "open('secret.txt').read()",
        "(1).__class__.__mro__",
        "math.sqrt(9)",
        "unknown_var + 1",
        "round(3.14, ndigits=1)",
        "True + 1",
        "'abc' + 'def'",
        "1 / 0",
        "5 % 0",
        "10 // 0",
        "1 +",
        "",
        "   ",
        "lambda x: x",
        "[1, 2, 3][0]",
    ],
)
def test_unsafe_and_malformed_expressions_rejected(unsafe_expr: str) -> None:
    with pytest.raises(CalculatorValidationError):
        evaluate_expression(unsafe_expr)


def test_calculator_resource_limits_enforced() -> None:
    # Oversized expression (>300 chars)
    long_expr = " + ".join(["1"] * 120)
    with pytest.raises(CalculatorValidationError, match="length"):
        evaluate_expression(long_expr)

    # Excessive nesting (>12 depth)
    deep_expr = "abs(" * 15 + "1" + ")" * 15
    with pytest.raises(CalculatorValidationError, match="depth"):
        evaluate_expression(deep_expr)

    # Excessive AST node count (>64 nodes within shallow depth and <300 chars)
    many_nodes = "min(" + ",".join(["1+2"] * 25) + ")"
    with pytest.raises(CalculatorValidationError, match="node count"):
        evaluate_expression(many_nodes)

    # Unbounded exponentiation blocked before CPU/RAM spike
    with pytest.raises(CalculatorValidationError):
        evaluate_expression("9 ** 9 ** 9")
    with pytest.raises(CalculatorValidationError):
        evaluate_expression("2 ** 5000")
    with pytest.raises(CalculatorValidationError):
        evaluate_expression("1e80 ** 2")


def test_calculator_api_endpoint_persists_success_and_rejection_telemetry() -> None:
    client = _isolated_client()

    ok_resp = client.post("/api/v1/tools/calculator/execute", json={"expression": "247 * 36"})
    assert ok_resp.status_code == 200
    ok_body = ok_resp.json()
    assert ok_body["result"] == 8892
    assert ok_body["formatted_result"] == "8892"
    assert ok_body["evaluated_without_llm"] is True
    assert ok_body["duration_ms"] >= 0.0

    run_detail = client.get(f"/api/v1/telemetry/runs/{ok_body['run_id']}")
    assert run_detail.status_code == 200
    detail_body = run_detail.json()
    assert detail_body["status"] == "success"
    assert detail_body["executions"][0]["component_id"] == "tool.calculator"
    assert detail_body["executions"][0]["cost_status"] == "not_applicable"

    bad_resp = client.post(
        "/api/v1/tools/calculator/execute",
        json={"expression": "__import__('os').listdir('.')"},
    )
    assert bad_resp.status_code == 400

    runs = client.get("/api/v1/telemetry/runs").json()
    assert runs["total_count"] == 2
    assert runs["runs"][0]["status"] == "rejected"
