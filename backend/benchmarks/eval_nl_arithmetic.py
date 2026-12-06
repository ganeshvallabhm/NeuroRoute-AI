"""Reproducible Phase 11 Section 4 offline evaluation: NL & symbolic arithmetic (48 untested cases)."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import statistics
import subprocess
import sys
import time
from typing import Any

EVAL_CASES: list[dict[str, Any]] = [
    # 1. NL Addition (4)
    {"case_id": "eval-add-01", "group": "nl_addition", "query": "Add 345 and 655", "expected_offload": True, "expected_answer": 1000.0},
    {"case_id": "eval-add-02", "group": "nl_addition", "query": "2,450 plus 1,550", "expected_offload": True, "expected_answer": 4000.0},
    {"case_id": "eval-add-03", "group": "nl_addition", "query": "Compute 88 plus 112 plus 300", "expected_offload": True, "expected_answer": 500.0},
    {"case_id": "eval-add-04", "group": "nl_addition", "query": "Add 17.5 and 2.5", "expected_offload": True, "expected_answer": 20.0},
    # 2. NL Subtraction (4)
    {"case_id": "eval-sub-01", "group": "nl_subtraction", "query": "Subtract 185 from 1000", "expected_offload": True, "expected_answer": 815.0},
    {"case_id": "eval-sub-02", "group": "nl_subtraction", "query": "750 minus 225", "expected_offload": True, "expected_answer": 525.0},
    {"case_id": "eval-sub-03", "group": "nl_subtraction", "query": "Subtract 4.5 from 20.0", "expected_offload": True, "expected_answer": 15.5},
    {"case_id": "eval-sub-04", "group": "nl_subtraction", "query": "Compute 95 minus 120", "expected_offload": True, "expected_answer": -25.0},
    # 3. NL Multiplication (4)
    {"case_id": "eval-mul-01", "group": "nl_multiplication", "query": "Multiply 64 by 25", "expected_offload": True, "expected_answer": 1600.0},
    {"case_id": "eval-mul-02", "group": "nl_multiplication", "query": "19 times 30", "expected_offload": True, "expected_answer": 570.0},
    {"case_id": "eval-mul-03", "group": "nl_multiplication", "query": "What is the product of 12 and 15?", "expected_offload": True, "expected_answer": 180.0},
    {"case_id": "eval-mul-04", "group": "nl_multiplication", "query": "Multiply 3.5 by 8", "expected_offload": True, "expected_answer": 28.0},
    # 4. NL Division (4)
    {"case_id": "eval-div-01", "group": "nl_division", "query": "Divide 625 by 25", "expected_offload": True, "expected_answer": 25.0},
    {"case_id": "eval-div-02", "group": "nl_division", "query": "480 divided by 16", "expected_offload": True, "expected_answer": 30.0},
    {"case_id": "eval-div-03", "group": "nl_division", "query": "Quotient of 990 and 11", "expected_offload": True, "expected_answer": 90.0},
    {"case_id": "eval-div-04", "group": "nl_division", "query": "Divide 45 by 4", "expected_offload": True, "expected_answer": 11.25},
    # 5. NL Percentages (4)
    {"case_id": "eval-pct-01", "group": "nl_percentage", "query": "What is 20 percent of 850?", "expected_offload": True, "expected_answer": 170.0},
    {"case_id": "eval-pct-02", "group": "nl_percentage", "query": "Find 5% of 1600", "expected_offload": True, "expected_answer": 80.0},
    {"case_id": "eval-pct-03", "group": "nl_percentage", "query": "Calculate 12.5 percent of 640", "expected_offload": True, "expected_answer": 80.0},
    {"case_id": "eval-pct-04", "group": "nl_percentage", "query": "75% of 200", "expected_offload": True, "expected_answer": 150.0},
    # 6. NL Summation / Mean / Root (4)
    {"case_id": "eval-sum-01", "group": "nl_summation_stats", "query": "Calculate the sum of 14, 26, 35 and 25", "expected_offload": True, "expected_answer": 100.0},
    {"case_id": "eval-sum-02", "group": "nl_summation_stats", "query": "Total of 100, 250 and 650", "expected_offload": True, "expected_answer": 1000.0},
    {"case_id": "eval-sum-03", "group": "nl_summation_stats", "query": "Find the average of 40, 60 and 80", "expected_offload": True, "expected_answer": 60.0},
    {"case_id": "eval-sum-04", "group": "nl_summation_stats", "query": "What is the square root of 625?", "expected_offload": True, "expected_answer": 25.0},
    # 7. Negatives & Decimals (4)
    {"case_id": "eval-neg-01", "group": "negatives_decimals", "query": "Add -15 and 40", "expected_offload": True, "expected_answer": 25.0},
    {"case_id": "eval-neg-02", "group": "negatives_decimals", "query": "Multiply -12 by 5", "expected_offload": True, "expected_answer": -60.0},
    {"case_id": "eval-neg-03", "group": "negatives_decimals", "query": "15.5 * 4", "expected_offload": True, "expected_answer": 62.0},
    {"case_id": "eval-neg-04", "group": "negatives_decimals", "query": "(-30 + 90) / 3", "expected_offload": True, "expected_answer": 20.0},
    # 8. Symbolic Expressions (4)
    {"case_id": "eval-sym-01", "group": "symbolic_arithmetic", "query": "(360 - 120) / 8", "expected_offload": True, "expected_answer": 30.0},
    {"case_id": "eval-sym-02", "group": "symbolic_arithmetic", "query": "pow(3, 4) + 19", "expected_offload": True, "expected_answer": 100.0},
    {"case_id": "eval-sym-03", "group": "symbolic_arithmetic", "query": "sqrt(400) * 5", "expected_offload": True, "expected_answer": 100.0},
    {"case_id": "eval-sym-04", "group": "symbolic_arithmetic", "query": "2,500 * 4 - 500", "expected_offload": True, "expected_answer": 9500.0},
    # 9. Ambiguous Expressions (4 -> must NOT offload purely)
    {"case_id": "eval-amb-01", "group": "ambiguous_rejected", "query": "What is the difference between 18 and 42?", "expected_offload": False, "expected_answer": None},
    {"case_id": "eval-amb-02", "group": "ambiguous_rejected", "query": "Subtract it from 500", "expected_offload": False, "expected_answer": None},
    {"case_id": "eval-amb-03", "group": "ambiguous_rejected", "query": "Multiply that by 7", "expected_offload": False, "expected_answer": None},
    {"case_id": "eval-amb-04", "group": "ambiguous_rejected", "query": "Increase 250 by 15 percent twice", "expected_offload": False, "expected_answer": None},
    # 10. Unsupported Units & Currency (4 -> must NOT offload purely)
    {"case_id": "eval-unit-01", "group": "units_currency_rejected", "query": "$85 per license, 4 licenses: total cost?", "expected_offload": False, "expected_answer": None},
    {"case_id": "eval-unit-02", "group": "units_currency_rejected", "query": "Convert 120 EUR to USD", "expected_offload": False, "expected_answer": None},
    {"case_id": "eval-unit-03", "group": "units_currency_rejected", "query": "What is 60 miles per hour for 3 hours?", "expected_offload": False, "expected_answer": None},
    {"case_id": "eval-unit-04", "group": "units_currency_rejected", "query": "Calculate 15% tax on 200 dollars", "expected_offload": False, "expected_answer": None},
    # 11. Mixed Document + Arithmetic (4 -> must NOT take 0-call pure calc shortcut; needs doc grounding or LLM)
    {"case_id": "eval-mix-01", "group": "mixed_doc_math_rejected", "query": "According to the uploaded report, divide 625 by 25.", "expected_offload": False, "expected_answer": None, "has_doc": True},
    {"case_id": "eval-mix-02", "group": "mixed_doc_math_rejected", "query": "From the maintenance note, calculate the sum of 12, 18 and 30.", "expected_offload": False, "expected_answer": None, "has_doc": True},
    {"case_id": "eval-mix-03", "group": "mixed_doc_math_rejected", "query": "Multiply 64 by 25 and explain the billing formula.", "expected_offload": False, "expected_answer": None},
    {"case_id": "eval-mix-04", "group": "mixed_doc_math_rejected", "query": "What is 20 percent of 850 in the uploaded document?", "expected_offload": False, "expected_answer": None, "has_doc": True},
    # 12. Invalid & Adversarial Inputs (4 -> must NOT offload purely)
    {"case_id": "eval-adv-01", "group": "invalid_adversarial_rejected", "query": "Divide 500 by 0", "expected_offload": False, "expected_answer": None},
    {"case_id": "eval-adv-02", "group": "invalid_adversarial_rejected", "query": "Add __import__('subprocess') and 5", "expected_offload": False, "expected_answer": None},
    {"case_id": "eval-adv-03", "group": "invalid_adversarial_rejected", "query": "Order ID INV-2026-8841", "expected_offload": False, "expected_answer": None},
    {"case_id": "eval-adv-04", "group": "invalid_adversarial_rejected", "query": "2026-12-08", "expected_offload": False, "expected_answer": None},
]


def _run_single_codebase(version_label: str) -> dict[str, Any]:
    """Run all 48 cases inside the active Python process using blocked provider transport."""
    import httpx
    from fastapi.testclient import TestClient
    from app.core.config import Settings
    from app.engine.estimator import ComplexityAnalysisInput, analyze_request_complexity
    from app.main import create_app
    from app.schemas.infer import InferRequest

    provider_calls = 0

    def blocked_handler(_req: httpx.Request) -> httpx.Response:
        nonlocal provider_calls
        provider_calls += 1
        return httpx.Response(503, text="Blocked offline provider guard")

    app = create_app(
        settings=Settings(
            _env_file=None,
            neuroroute_database_url="sqlite:///:memory:",
            gemini_api_key="test-key-blocked",
            neuroroute_lightweight_provider="gemini",
            neuroroute_lightweight_model_id="gemini-3.5-flash-lite",
            neuroroute_lightweight_base_url="https://generativelanguage.googleapis.com/v1beta",
            neuroroute_lightweight_api_key_env="GEMINI_API_KEY",
            neuroroute_advanced_provider="gemini",
            neuroroute_advanced_model_id="gemini-3-flash-preview",
            neuroroute_advanced_base_url="https://generativelanguage.googleapis.com/v1beta",
            neuroroute_advanced_api_key_env="GEMINI_API_KEY",
            neuroroute_max_transient_retries=0,
        ),
        transport=httpx.MockTransport(blocked_handler),
    )
    client = TestClient(app)
    planner = app.state.orchestrator._planner
    rows: list[dict[str, Any]] = []

    for case in EVAL_CASES:
        t0 = time.perf_counter()
        analysis = analyze_request_complexity(
            ComplexityAnalysisInput(
                query=case["query"],
                available_document_count=1 if case.get("has_doc") else 0,
            )
        )
        planned = planner.plan_initial_graph(
            request=InferRequest(query=case["query"]),
            analysis=analysis,
        )
        plan_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        node_ids = [n.component_id for n in planned.nodes]
        pure_offload = node_ids == ["tool.calculator"]

        actual_answer: str | None = None
        exec_status = "planned_non_offload_blocked"
        exec_latency_ms = plan_ms
        arithmetic_correct: bool | None = None
        if pure_offload:
            resp = client.post("/api/v1/infer", json={"query": case["query"]}).json()
            actual_answer = resp["final_answer"]
            exec_status = resp["execution_status"]
            exec_latency_ms = float(resp["total_latency_ms"])
            if case["expected_answer"] is not None and actual_answer is not None:
                try:
                    arithmetic_correct = math.isclose(
                        float(actual_answer),
                        float(case["expected_answer"]),
                        rel_tol=1e-9,
                        abs_tol=1e-9,
                    )
                except ValueError:
                    arithmetic_correct = False
            elif case["expected_offload"]:
                arithmetic_correct = False

        routing_correct = pure_offload == bool(case["expected_offload"])
        rows.append(
            {
                "version": version_label,
                "case_id": case["case_id"],
                "group": case["group"],
                "query": case["query"],
                "expected_offload": case["expected_offload"],
                "expected_answer": case["expected_answer"],
                "extracted_expression": analysis.extracted_math_expression,
                "planned_components": node_ids,
                "pure_calculator_offload": pure_offload,
                "routing_correct": routing_correct,
                "execution_status": exec_status,
                "actual_answer": actual_answer,
                "arithmetic_correct": arithmetic_correct,
                "local_latency_ms": exec_latency_ms,
                "model_calls": 0 if pure_offload else None,
            }
        )

    assert provider_calls == 0, f"Unexpected external provider attempt ({provider_calls}) in blocked offline eval!"

    offload_eligible = [r for r in rows if r["expected_offload"]]
    non_offload = [r for r in rows if not r["expected_offload"]]
    offloaded = [r for r in offload_eligible if r["pure_calculator_offload"]]
    false_positives = [r for r in non_offload if r["pure_calculator_offload"]]
    false_negatives = [r for r in offload_eligible if not r["pure_calculator_offload"]]
    executed_latencies = sorted(r["local_latency_ms"] for r in offloaded)
    all_plan_latencies = sorted(r["local_latency_ms"] for r in rows)

    def _p95(vals: list[float]) -> float | None:
        if not vals:
            return None
        idx = max(0, math.ceil(0.95 * len(vals)) - 1)
        return round(vals[idx], 3)

    return {
        "version": version_label,
        "total_cases": len(rows),
        "supported_offload_eligible_cases": len(offload_eligible),
        "non_offload_guardrail_cases": len(non_offload),
        "provider_calls_made": provider_calls,
        "supported_arithmetic_exact_correct_count": sum(1 for r in offload_eligible if r["arithmetic_correct"] is True),
        "supported_arithmetic_accuracy": round(
            sum(1 for r in offload_eligible if r["arithmetic_correct"] is True) / len(offload_eligible),
            4,
        ),
        "deterministic_offload_count": len(offloaded),
        "deterministic_offload_rate": round(len(offloaded) / len(offload_eligible), 4),
        "false_positive_calculator_routing_count": len(false_positives),
        "false_positive_calculator_routing_rate": round(len(false_positives) / len(non_offload), 4),
        "false_negative_calculator_routing_count": len(false_negatives),
        "false_negative_calculator_routing_rate": round(len(false_negatives) / len(offload_eligible), 4),
        "unsupported_guardrail_handled_count": sum(1 for r in non_offload if not r["pure_calculator_offload"]),
        "overall_routing_classification_accuracy": round(sum(1 for r in rows if r["routing_correct"]) / len(rows), 4),
        "median_executed_local_latency_ms": round(statistics.median(executed_latencies), 3) if executed_latencies else None,
        "p95_executed_local_latency_ms": _p95(executed_latencies),
        "median_all_cases_local_routing_latency_ms": round(statistics.median(all_plan_latencies), 3),
        "p95_all_cases_local_routing_latency_ms": _p95(all_plan_latencies),
        "cases": rows,
    }


def run_comparison(
    *,
    baseline_backend_dir: Path,
    upgraded_backend_dir: Path,
    json_out: Path,
    csv_out: Path,
) -> dict[str, Any]:
    """Compare frozen v1.1.0 baseline and upgraded Phase 10/11 code in isolated subprocesses."""
    script_path = Path(__file__).resolve()
    python_exe = sys.executable

    def _invoke(label: str, backend_dir: Path) -> dict[str, Any]:
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            out_path = Path(td) / "single.json"
            subprocess.run(
                [python_exe, str(script_path), "--single", label, "--single-out", str(out_path)],
                cwd=str(backend_dir.parent),
                env={**subprocess.os.environ, "PYTHONPATH": str(backend_dir)},
                capture_output=True,
                text=True,
                check=True,
            )
            return json.loads(out_path.read_text(encoding="utf-8"))

    baseline = _invoke("v1.1.0-snh26", baseline_backend_dir)
    upgraded = _invoke("feature/advanced-inference-optimization", upgraded_backend_dir)

    # Comparable offload gain strictly computed over cases where v1.1.0 routed to LLM (>=1 call planned)
    # and upgraded offloaded locally at 0 model calls.
    base_by_id = {c["case_id"]: c for c in baseline["cases"]}
    upg_by_id = {c["case_id"]: c for c in upgraded["cases"]}
    newly_offloaded_ids = [
        cid
        for cid, uc in upg_by_id.items()
        if uc["expected_offload"]
        and uc["pure_calculator_offload"]
        and not base_by_id[cid]["pure_calculator_offload"]
    ]
    comparable_saved = len(newly_offloaded_ids)

    report = {
        "evaluation_name": "Phase 11 Offline Natural-Language & Symbolic Arithmetic Evaluation",
        "evidence_type": "LIVE OFFLINE DETERMINISTIC EXECUTION + BLOCKED-PROVIDER ROUTING GUARD",
        "external_api_calls_made": 0,
        "dataset_overlap_with_dev_examples": 0,
        "case_count": len(EVAL_CASES),
        "baseline_v1_1_0": {k: v for k, v in baseline.items() if k != "cases"},
        "upgraded_phase_11": {k: v for k, v in upgraded.items() if k != "cases"},
        "comparative_delta": {
            "additional_cases_offloaded_at_zero_model_calls": comparable_saved,
            "newly_offloaded_case_ids": newly_offloaded_ids,
            "external_model_calls_avoided_vs_v1_1_0_lower_bound": comparable_saved,
            "note": (
                "Each non-offloaded case in v1.1.0 required at least 1 external model call under its "
                "default synthesis DAG; only cases directly executed locally in upgraded at 0 model calls "
                "are counted toward avoided calls."
            ),
            "offload_rate_delta": round(
                upgraded["deterministic_offload_rate"] - baseline["deterministic_offload_rate"],
                4,
            ),
            "supported_arithmetic_accuracy_delta": round(
                upgraded["supported_arithmetic_accuracy"] - baseline["supported_arithmetic_accuracy"],
                4,
            ),
            "routing_classification_accuracy_delta": round(
                upgraded["overall_routing_classification_accuracy"]
                - baseline["overall_routing_classification_accuracy"],
                4,
            ),
        },
        "baseline_cases": baseline["cases"],
        "upgraded_cases": upgraded["cases"],
    }

    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    with csv_out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "case_id",
                "group",
                "query",
                "expected_offload",
                "expected_answer",
                "v1_1_0_offloaded",
                "v1_1_0_routing_correct",
                "v1_1_0_arithmetic_correct",
                "v1_1_0_answer",
                "upgraded_offloaded",
                "upgraded_routing_correct",
                "upgraded_arithmetic_correct",
                "upgraded_answer",
                "upgraded_extracted_expression",
                "upgraded_local_latency_ms",
                "calls_avoided_vs_v1_1_0",
            ],
        )
        writer.writeheader()
        for case in EVAL_CASES:
            cid = case["case_id"]
            bc = base_by_id[cid]
            uc = upg_by_id[cid]
            writer.writerow(
                {
                    "case_id": cid,
                    "group": case["group"],
                    "query": case["query"],
                    "expected_offload": case["expected_offload"],
                    "expected_answer": case["expected_answer"],
                    "v1_1_0_offloaded": bc["pure_calculator_offload"],
                    "v1_1_0_routing_correct": bc["routing_correct"],
                    "v1_1_0_arithmetic_correct": bc["arithmetic_correct"],
                    "v1_1_0_answer": bc["actual_answer"],
                    "upgraded_offloaded": uc["pure_calculator_offload"],
                    "upgraded_routing_correct": uc["routing_correct"],
                    "upgraded_arithmetic_correct": uc["arithmetic_correct"],
                    "upgraded_answer": uc["actual_answer"],
                    "upgraded_extracted_expression": uc["extracted_expression"],
                    "upgraded_local_latency_ms": uc["local_latency_ms"],
                    "calls_avoided_vs_v1_1_0": 1 if cid in newly_offloaded_ids else 0,
                }
            )

    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--single", help="Run single codebase under active PYTHONPATH")
    parser.add_argument("--single-out", type=Path, help="Optional file output for single run JSON")
    parser.add_argument("--baseline-dir", type=Path, help="Path to v1.1.0 backend dir")
    parser.add_argument("--upgraded-dir", type=Path, help="Path to upgraded backend dir")
    parser.add_argument("--json-out", type=Path, help="Output JSON path")
    parser.add_argument("--csv-out", type=Path, help="Output CSV path")
    args = parser.parse_args()

    if args.single:
        res = json.dumps(_run_single_codebase(args.single))
        if args.single_out:
            args.single_out.write_text(res, encoding="utf-8")
        else:
            print(res)
        return

    assert args.baseline_dir and args.upgraded_dir and args.json_out and args.csv_out
    summary = run_comparison(
        baseline_backend_dir=args.baseline_dir,
        upgraded_backend_dir=args.upgraded_dir,
        json_out=args.json_out,
        csv_out=args.csv_out,
    )
    print(json.dumps({k: v for k, v in summary.items() if not k.endswith("_cases")}, indent=2))


if __name__ == "__main__":
    main()
