"""Reproducible Phase 11 Section 5 controlled fault-injection escalation evaluation vs v1.1.0."""

from __future__ import annotations

import argparse
import base64
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any

SCENARIO_SPECS = [
    {"scenario_id": "fr-01", "name": "MAX_TOKENS followed by recovery", "expected_category": "truncated_response", "recoverable": True},
    {"scenario_id": "fr-02", "name": "Repeated MAX_TOKENS bounded stop", "expected_category": "truncated_response", "recoverable": False, "recovery_eligible_design": True, "exhausted_by_fault": True},
    {"scenario_id": "fr-03", "name": "Invalid JSON followed by corrected JSON", "expected_category": "invalid_json", "recoverable": True},
    {"scenario_id": "fr-04", "name": "Missing document evidence + calc reuse", "expected_category": "missing_document_evidence", "recoverable": True},
    {"scenario_id": "fr-05", "name": "Low confidence / verifier fail recovery", "expected_category": "low_confidence", "recoverable": True},
    {"scenario_id": "fr-06", "name": "Unsupported modality (GIF upload)", "expected_category": "unsupported_modality", "recoverable": False},
    {"scenario_id": "fr-07", "name": "Provider timeout fallback", "expected_category": "timeout", "recoverable": True},
    {"scenario_id": "fr-08", "name": "Authentication failure (HTTP 401)", "expected_category": "auth_error", "recoverable": False},
    {"scenario_id": "fr-09", "name": "Rate limit (HTTP 429)", "expected_category": "rate_limited", "recoverable": False},
    {"scenario_id": "fr-10", "name": "Invalid input (corrupt base64)", "expected_category": "invalid_input", "recoverable": False},
    {"scenario_id": "fr-11", "name": "Budget exhaustion (max_model_calls=0)", "expected_category": "budget_exhausted", "recoverable": False},
    {"scenario_id": "fr-12", "name": "Provider content filtering (SAFETY)", "expected_category": "content_filtered", "recoverable": False},
]


def _make_gif_base64() -> str:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color=(0, 128, 255)).save(buf, format="GIF")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _run_single_codebase(version_label: str) -> dict[str, Any]:
    import httpx
    from fastapi.testclient import TestClient
    from app.core.config import Settings
    from app.main import create_app

    def make_client(handler) -> TestClient:
        app = create_app(
            settings=Settings(
                _env_file=None,
                neuroroute_database_url="sqlite:///:memory:",
                gemini_api_key="test-gemini-secret-never-leak",
                neuroroute_lightweight_provider="gemini",
                neuroroute_lightweight_model_id="gemini-3.5-flash-lite",
                neuroroute_lightweight_base_url="https://generativelanguage.googleapis.com/v1beta",
                neuroroute_lightweight_api_key_env="GEMINI_API_KEY",
                neuroroute_advanced_provider="gemini",
                neuroroute_advanced_model_id="gemini-3-flash-preview",
                neuroroute_advanced_base_url="https://generativelanguage.googleapis.com/v1beta",
                neuroroute_advanced_api_key_env="GEMINI_API_KEY",
                neuroroute_vision_provider="gemini",
                neuroroute_vision_model_id="gemini-3.5-flash-lite",
                neuroroute_vision_base_url="https://generativelanguage.googleapis.com/v1beta",
                neuroroute_vision_api_key_env="GEMINI_API_KEY",
                neuroroute_verifier_provider="gemini",
                neuroroute_verifier_model_id="gemini-3-flash-preview",
                neuroroute_verifier_base_url="https://generativelanguage.googleapis.com/v1beta",
                neuroroute_verifier_api_key_env="GEMINI_API_KEY",
                neuroroute_max_transient_retries=0,
                neuroroute_retry_backoff_seconds=0.0,
            ),
            transport=httpx.MockTransport(handler),
        )
        return TestClient(app)

    def extract_telemetry(calls_log: list[dict[str, Any]], res: dict[str, Any], spec: dict[str, Any], req_max_calls: int, req_max_esc: int) -> dict[str, Any]:
        nodes = res.get("workflow_graph", {}).get("nodes", [])
        init_synth = next((n for n in nodes if n["node_id"] in {"synth_1", "vision_1"}), None)
        esc_events = res.get("escalation_events", [])
        strategy_transitions = res.get("strategy_transitions", [])
        initial_strategy = (
            f"{init_synth['component_id']}(max_tokens={init_synth.get('input_params', {}).get('max_tokens')}, effort={init_synth.get('input_params', {}).get('reasoning_effort')})"
            if init_synth
            else (nodes[0]["component_id"] if nodes else "none")
        )
        if strategy_transitions:
            recovery_strategy = strategy_transitions[-1]["new_strategy"]
        elif esc_events:
            recovery_strategy = esc_events[-1].get("new_strategy") or esc_events[-1]["action_taken"]
        else:
            recovery_strategy = "none_halted"

        token_allocs = [c["maxOutputTokens"] for c in calls_log]
        efforts = [c["thinkingLevel"] for c in calls_log]
        reused = []
        for ev in esc_events:
            reused.extend(ev.get("reused_node_ids") or [])
        budget_usage = res.get("budget_usage", {})
        status = res.get("execution_status")
        assurance = res.get("assurance_state")
        incomplete_never_verified = not (status != "completed" and assurance == "verified")
        ver_checks = res.get("verification_results", [])
        ver_summary = "; ".join(f"{v['check_name']}={v['passed']}" for v in ver_checks) if ver_checks else "none"

        model_calls_ok = int(budget_usage.get("used_model_calls", 0)) <= req_max_calls
        esc_ok = int(budget_usage.get("used_escalations", 0)) <= req_max_esc
        configs = [(c["url"], c["maxOutputTokens"], c["thinkingLevel"]) for c in calls_log]

        return {
            "version": version_label,
            "scenario_id": spec["scenario_id"],
            "name": spec["name"],
            "expected_failure_category": spec["expected_category"],
            "observed_error_category": res.get("error_category") or (esc_events[0].get("failure_category") if esc_events else None),
            "initial_strategy": initial_strategy,
            "recovery_strategy": recovery_strategy,
            "model_http_attempts": len(calls_log),
            "used_model_calls": budget_usage.get("used_model_calls"),
            "used_escalations": budget_usage.get("used_escalations"),
            "output_token_allocations": token_allocs,
            "reasoning_efforts": efforts,
            "unique_provider_configs": len(set(configs)) == len(configs),
            "reused_tool_outputs": list(dict.fromkeys(reused)),
            "final_execution_status": status,
            "assurance_state": assurance,
            "termination_reason_code": res.get("termination_reason_code"),
            "incomplete_never_verified": incomplete_never_verified,
            "budget_compliance": model_calls_ok and esc_ok,
            "verification_outcome": ver_summary,
        }

    results: list[dict[str, Any]] = []

    def log_call(calls_log: list[dict[str, Any]], request: httpx.Request) -> dict[str, Any]:
        payload = json.loads(request.content.decode("utf-8"))
        cfg = payload.get("generationConfig", {})
        calls_log.append(
            {
                "url": str(request.url),
                "maxOutputTokens": cfg.get("maxOutputTokens"),
                "thinkingLevel": (cfg.get("thinkingConfig") or {}).get("thinkingLevel"),
            }
        )
        return payload

    # 1. MAX_TOKENS followed by successful recovery (fails first call at initial ceiling; recovers only if tokens expand or effort reduces)
    c1_log: list[dict[str, Any]] = []
    def h1(req: httpx.Request) -> httpx.Response:
        p = log_call(c1_log, req)
        txt = p["contents"][-1]["parts"][0]["text"].lower()
        if "verify whether" in txt:
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "PASS: Valid."}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 15, "candidatesTokenCount": 3, "totalTokenCount": 18}})
        if len(c1_log) == 1:
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Step 1..."}]}, "finishReason": "MAX_TOKENS"}], "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 2, "thoughtsTokenCount": 480, "totalTokenCount": 502}})
        # Require strictly adapted config on retry (larger maxOutputTokens OR lower thinkingLevel than initial)
        first = c1_log[0]
        cur = c1_log[-1]
        if cur["maxOutputTokens"] <= first["maxOutputTokens"] and cur["thinkingLevel"] == first["thinkingLevel"]:
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Still truncated..."}]}, "finishReason": "MAX_TOKENS"}], "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 2, "thoughtsTokenCount": 480, "totalTokenCount": 502}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "DAG routing outperforms static chains by matching tools and budgets per query."}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 15, "thoughtsTokenCount": 40, "totalTokenCount": 75}})

    r1 = make_client(h1).post("/api/v1/infer", json={"query": "Compare monolithic inference vs adaptive DAG orchestration with trade-offs.", "optimization_preference": "balanced", "max_escalations": 2}).json()
    results.append(extract_telemetry(c1_log, r1, SCENARIO_SPECS[0], 4, 2))

    # 2. Repeated MAX_TOKENS
    c2_log: list[dict[str, Any]] = []
    def h2(req: httpx.Request) -> httpx.Response:
        log_call(c2_log, req)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Cut off..."}]}, "finishReason": "MAX_TOKENS"}], "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 2, "thoughtsTokenCount": 300, "totalTokenCount": 322}})
    r2 = make_client(h2).post("/api/v1/infer", json={"query": "Design a multi-agent DAG scheduler with fault tolerance.", "optimization_preference": "reliability", "max_escalations": 2, "max_model_calls": 6, "max_token_budget": 10000}).json()
    results.append(extract_telemetry(c2_log, r2, SCENARIO_SPECS[1], 6, 2))

    # 3. Invalid JSON followed by corrected JSON
    c3_log: list[dict[str, Any]] = []
    def h3(req: httpx.Request) -> httpx.Response:
        p = log_call(c3_log, req)
        txt = p["contents"][-1]["parts"][0]["text"].lower()
        if "verify whether" in txt:
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "PASS: Raw JSON."}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 3, "totalTokenCount": 15}})
        ans = '```json\n{"route":"calc"}\n```' if "gemini-3.5-flash-lite" in str(req.url) else '{"route":"calc"}'
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": ans}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 14, "candidatesTokenCount": 6, "totalTokenCount": 20}})
    r3 = make_client(h3).post("/api/v1/infer", json={"query": "Return JSON with key route.", "optimization_preference": "cost_efficiency", "require_structured_output": True, "max_escalations": 2}).json()
    results.append(extract_telemetry(c3_log, r3, SCENARIO_SPECS[2], 4, 2))

    # 4. Missing document evidence + intermediate calc reuse
    c4_log: list[dict[str, Any]] = []
    def h4(req: httpx.Request) -> httpx.Response:
        p = log_call(c4_log, req)
        txt = p["contents"][-1]["parts"][0]["text"].lower()
        if "verify whether" in txt:
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "PASS: Grounded with 600."}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 4, "totalTokenCount": 16}})
        if "gemini-3.5-flash-lite" in str(req.url):
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "The preliminary prose summary lacks exact figures or citations."}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 9, "totalTokenCount": 21}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Quota cap is 600 units total according to the Atlas document (247 + 353 = 600)."}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 22, "candidatesTokenCount": 12, "totalTokenCount": 34}})
    app4 = create_app(
        settings=Settings(
            _env_file=None,
            neuroroute_database_url="sqlite:///:memory:",
            gemini_api_key="test-gemini-secret-never-leak",
            neuroroute_lightweight_provider="gemini",
            neuroroute_lightweight_model_id="gemini-3.5-flash-lite",
            neuroroute_lightweight_base_url="https://generativelanguage.googleapis.com/v1beta",
            neuroroute_lightweight_api_key_env="GEMINI_API_KEY",
            neuroroute_advanced_provider="gemini",
            neuroroute_advanced_model_id="gemini-3-flash-preview",
            neuroroute_advanced_base_url="https://generativelanguage.googleapis.com/v1beta",
            neuroroute_advanced_api_key_env="GEMINI_API_KEY",
            neuroroute_max_transient_retries=0,
            neuroroute_retry_backoff_seconds=0.0,
        ),
        transport=httpx.MockTransport(h4),
    )
    cl4 = TestClient(app4)
    doc = cl4.post("/api/v1/documents/upload", files={"file": ("atlas.txt", b"Atlas quota limit is 600 units total.", "text/plain")}).json()
    r4 = cl4.post("/api/v1/infer", json={"query": "Calculate 247 + 353 and verify it matches the uploaded Atlas document quota limit.", "document_ids": [doc["document_id"]], "optimization_preference": "speed", "max_escalations": 2}).json()
    results.append(extract_telemetry(c4_log, r4, SCENARIO_SPECS[3], 4, 2))

    # 5. Low confidence / verifier fails initially, succeeds on escalation
    c5_log: list[dict[str, Any]] = []
    ver_calls = 0
    def h5(req: httpx.Request) -> httpx.Response:
        nonlocal ver_calls
        p = log_call(c5_log, req)
        txt = p["contents"][-1]["parts"][0]["text"].lower()
        if "verify whether" in txt:
            ver_calls += 1
            verdict = "FAIL: Initial answer lacked detail." if ver_calls == 1 else "PASS: Detailed and verified."
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": verdict}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 14, "candidatesTokenCount": 5, "totalTokenCount": 19}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Caching cuts latency by serving hot entries from memory."}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 16, "candidatesTokenCount": 9, "totalTokenCount": 25}})
    r5 = make_client(h5).post("/api/v1/infer", json={"query": "Explain why response caching reduces tail latency step by step.", "optimization_preference": "reliability", "max_escalations": 2}).json()
    results.append(extract_telemetry(c5_log, r5, SCENARIO_SPECS[4], 4, 2))

    # 6. Unsupported modality (GIF image)
    c6_log: list[dict[str, Any]] = []
    def h6(req: httpx.Request) -> httpx.Response:
        log_call(c6_log, req)
        return httpx.Response(500)
    r6 = make_client(h6).post("/api/v1/infer", json={"query": "Describe this GIF image.", "image_base64": _make_gif_base64(), "image_content_type": "image/gif", "max_escalations": 2}).json()
    results.append(extract_telemetry(c6_log, r6, SCENARIO_SPECS[5], 4, 2))

    # 7. Provider timeout fallback (first call times out, escalated call succeeds)
    c7_log: list[dict[str, Any]] = []
    def h7(req: httpx.Request) -> httpx.Response:
        log_call(c7_log, req)
        if len(c7_log) == 1:
            raise httpx.ReadTimeout("Simulated socket read timeout", request=req)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Tokyo"}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 2, "totalTokenCount": 12}})
    r7 = make_client(h7).post("/api/v1/infer", json={"query": "What is the capital of Japan?", "optimization_preference": "speed", "max_escalations": 2}).json()
    results.append(extract_telemetry(c7_log, r7, SCENARIO_SPECS[6], 4, 2))

    # 8. Auth failure (401 on shared Gemini endpoint)
    c8_log: list[dict[str, Any]] = []
    def h8(req: httpx.Request) -> httpx.Response:
        log_call(c8_log, req)
        return httpx.Response(401, json={"error": {"message": "Invalid API key"}})
    r8 = make_client(h8).post("/api/v1/infer", json={"query": "What is the capital of Italy?", "optimization_preference": "balanced", "max_escalations": 2}).json()
    results.append(extract_telemetry(c8_log, r8, SCENARIO_SPECS[7], 4, 2))

    # 9. Rate limit (429)
    c9_log: list[dict[str, Any]] = []
    def h9(req: httpx.Request) -> httpx.Response:
        log_call(c9_log, req)
        return httpx.Response(429, json={"error": {"message": "Resource exhausted"}})
    r9 = make_client(h9).post("/api/v1/infer", json={"query": "What is the capital of Spain?", "optimization_preference": "balanced", "max_escalations": 2}).json()
    results.append(extract_telemetry(c9_log, r9, SCENARIO_SPECS[8], 4, 2))

    # 10. Invalid input (corrupt base64)
    c10_log: list[dict[str, Any]] = []
    r10 = make_client(lambda req: (log_call(c10_log, req), httpx.Response(500))[1]).post("/api/v1/infer", json={"query": "Describe image.", "image_base64": "!!!not_base64!!!", "max_escalations": 2}).json()
    results.append(extract_telemetry(c10_log, r10, SCENARIO_SPECS[9], 4, 2))

    # 11. Budget exhaustion (max_model_calls=0)
    c11_log: list[dict[str, Any]] = []
    r11 = make_client(lambda req: (log_call(c11_log, req), httpx.Response(500))[1]).post("/api/v1/infer", json={"query": "Explain Raft consensus.", "max_model_calls": 0, "max_escalations": 2}).json()
    results.append(extract_telemetry(c11_log, r11, SCENARIO_SPECS[10], 0, 2))

    # 12. Provider content filtering (SAFETY)
    c12_log: list[dict[str, Any]] = []
    def h12(req: httpx.Request) -> httpx.Response:
        log_call(c12_log, req)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Blocked"}]}, "finishReason": "SAFETY"}], "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 1, "totalTokenCount": 13}})
    r12 = make_client(h12).post("/api/v1/infer", json={"query": "Explain policy filters.", "optimization_preference": "balanced", "max_escalations": 2}).json()
    results.append(extract_telemetry(c12_log, r12, SCENARIO_SPECS[11], 4, 2))

    # Summarize strictly
    recoverable_rows = [r for r, s in zip(results, SCENARIO_SPECS) if s["recoverable"]]
    non_recoverable_halt_rows = [
        r for r, s in zip(results, SCENARIO_SPECS)
        if not s["recoverable"] and not s.get("exhausted_by_fault")
    ]
    rec_rate = round(sum(1 for r in recoverable_rows if r["final_execution_status"] == "completed") / len(recoverable_rows), 4)
    halt_clean_rate = round(
        sum(
            1
            for r in non_recoverable_halt_rows
            if r["final_execution_status"] in {"failed", "budget_exhausted"}
            and r["used_escalations"] == 0
        )
        / len(non_recoverable_halt_rows),
        4,
    )
    return {
        "version": version_label,
        "recoverable_scenarios_count": len(recoverable_rows),
        "recoverable_recovery_success_rate": rec_rate,
        "terminal_non_retryable_halt_count": len(non_recoverable_halt_rows),
        "terminal_zero_escalation_halt_rate": halt_clean_rate,
        "incomplete_never_verified_all": all(r["incomplete_never_verified"] for r in results),
        "budget_compliance_all": all(r["budget_compliance"] for r in results),
        "scenarios": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--single")
    parser.add_argument("--single-out", type=Path)
    parser.add_argument("--baseline-dir", type=Path)
    parser.add_argument("--upgraded-dir", type=Path)
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()

    if args.single:
        res = json.dumps(_run_single_codebase(args.single))
        if args.single_out:
            args.single_out.write_text(res, encoding="utf-8")
        else:
            print(res)
        return

    assert args.baseline_dir and args.upgraded_dir and args.json_out
    script_path = Path(__file__).resolve()
    python_exe = sys.executable

    def _invoke(label: str, backend_dir: Path) -> dict[str, Any]:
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

    baseline = _invoke("v1.1.0-snh26", args.baseline_dir)
    upgraded = _invoke("feature/advanced-inference-optimization", args.upgraded_dir)
    report = {
        "evaluation_name": "Phase 11 Controlled Fault-Injection Failure-Aware Escalation Evaluation",
        "evidence_type": "CONTROLLED FAULT-INJECTION EVALUATION (MOCKED PROVIDER TRANSPORTS — NOT LIVE GEMINI PERFORMANCE)",
        "external_api_calls_made": 0,
        "scenario_count": len(SCENARIO_SPECS),
        "baseline_v1_1_0": {k: v for k, v in baseline.items() if k != "scenarios"},
        "upgraded_phase_11": {k: v for k, v in upgraded.items() if k != "scenarios"},
        "baseline_scenarios": baseline["scenarios"],
        "upgraded_scenarios": upgraded["scenarios"],
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if not k.endswith("_scenarios")}, indent=2))


if __name__ == "__main__":
    main()
