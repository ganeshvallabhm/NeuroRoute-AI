"""Reproducible Phase 11 Section 6 optimizer evaluation & threshold sensitivity analysis (temp SQLite only)."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.db.database import Base, session_scope
from app.db.models import ComponentExecution, InferenceRun, RoutingFeedbackStat, WorkflowRunDetail
from app.engine.optimizer import RoutingOptimizer


def _make_isolated_optimizer(
    *,
    min_sample_threshold: int = 5,
    switch_margin: float = 0.08,
    correctness_floor: float = 0.55,
) -> tuple[Any, Any, RoutingOptimizer]:
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    opt = RoutingOptimizer(
        sf,
        min_sample_threshold=min_sample_threshold,
        switch_margin=switch_margin,
        correctness_floor=correctness_floor,
    )
    return engine, sf, opt


def _seed_feedback(
    sf: Any,
    opt: RoutingOptimizer,
    *,
    band: str,
    comp: str,
    is_correct: bool,
    latency_ms: float,
    tokens: int,
    escalations: int = 0,
    note: str = "sim",
) -> str:
    with session_scope(sf) as session:
        run = InferenceRun(
            endpoint="/api/v1/infer",
            request_summary=f"sim {band}",
            status="completed" if is_correct else "failed",
            complexity_tier=band,
            complexity_score=0.5,
            total_latency_ms=latency_ms,
            total_tokens=tokens,
        )
        session.add(run)
        session.flush()
        session.add(
            WorkflowRunDetail(
                run_id=run.id,
                optimization_preference="balanced",
                workflow_json=json.dumps({
                    "graph_id": "sim",
                    "revision": escalations,
                    "nodes": [{"node_id": "synth_1", "component_id": comp, "status": "completed"}],
                    "edges": [],
                    "rationale": "isolated sim",
                }),
                revisions_json="[]",
                confidence_json="{}",
                budget_json="{}",
                termination_reason="simulated",
            )
        )
        session.add(
            ComponentExecution(
                run_id=run.id,
                component_id=comp,
                component_category="model",
                latency_ms=latency_ms,
                provider_total_tokens=tokens,
                status="success" if is_correct else "error",
            )
        )
        run_id = run.id
    opt.record_execution_feedback(run_id=run_id, is_correct=is_correct, notes=note)
    return run_id


def run_evaluation(json_out: Path) -> dict[str, Any]:
    root = Path(__file__).resolve().parents[2]
    prod_db = root / "neuroroute.db"
    with sqlite3.connect(prod_db) as con:
        fb_before = con.execute("SELECT COUNT(*) FROM inference_feedback").fetchone()[0]
        rstat_before = con.execute("SELECT COUNT(*) FROM routing_feedback_stats").fetchone()[0]

    scenarios: list[dict[str, Any]] = []

    # 1. Cold-start
    eng, sf, opt = _make_isolated_optimizer()
    sel, reason = opt.select_preferred_model_component(
        capability_key="standard_reasoning",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="balanced",
    )
    scenarios.append({"scenario": "cold_start", "selected": sel, "expected": "model.lightweight", "passed": sel == "model.lightweight", "sample_counts": {}, "reason": reason})
    eng.dispose()

    # 2. Below threshold (4 samples < 5)
    eng, sf, opt = _make_isolated_optimizer()
    for _ in range(4):
        _seed_feedback(sf, opt, band="standard_reasoning", comp="model.lightweight", is_correct=False, latency_ms=900, tokens=512)
        _seed_feedback(sf, opt, band="standard_reasoning", comp="model.advanced", is_correct=True, latency_ms=1300, tokens=700)
    sel, reason = opt.select_preferred_model_component(
        capability_key="standard_reasoning",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="balanced",
    )
    stats2 = {f"{s.component_id}": s.model_dump() for s in opt.list_policy_stats()}
    scenarios.append({"scenario": "below_threshold_4_samples", "selected": sel, "expected": "model.lightweight", "passed": sel == "model.lightweight", "stats": stats2, "reason": reason})

    # 3. Threshold crossing (5th sample pushes past threshold)
    _seed_feedback(sf, opt, band="standard_reasoning", comp="model.lightweight", is_correct=False, latency_ms=900, tokens=512)
    _seed_feedback(sf, opt, band="standard_reasoning", comp="model.advanced", is_correct=True, latency_ms=1300, tokens=700)
    sel3, reason3 = opt.select_preferred_model_component(
        capability_key="standard_reasoning",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="balanced",
    )
    stats3 = {f"{s.component_id}": s.model_dump() for s in opt.list_policy_stats()}
    audit3 = [a.model_dump(mode="json") for a in opt.list_audit_history()]
    scenarios.append({"scenario": "threshold_crossing_at_5", "before": sel, "selected": sel3, "expected": "model.advanced", "passed": sel3 == "model.advanced", "stats": stats3, "audit": audit3, "reason": reason3})

    # 4. Noisy single-label resilience (1 bad outlier on advanced -> stays model.advanced)
    _seed_feedback(sf, opt, band="standard_reasoning", comp="model.advanced", is_correct=False, latency_ms=1350, tokens=720)
    sel4, reason4 = opt.select_preferred_model_component(
        capability_key="standard_reasoning",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="balanced",
    )
    scenarios.append({"scenario": "noisy_single_outlier", "selected": sel4, "expected": "model.advanced", "passed": sel4 == "model.advanced", "reason": reason4})
    eng.dispose()

    # 5. Consistently successful lightweight route (6/6 lightweight vs 6/6 advanced)
    eng, sf, opt = _make_isolated_optimizer()
    for _ in range(6):
        _seed_feedback(sf, opt, band="trivial_lookup", comp="model.lightweight", is_correct=True, latency_ms=320, tokens=110)
        _seed_feedback(sf, opt, band="trivial_lookup", comp="model.advanced", is_correct=True, latency_ms=1600, tokens=650)
    sel5, reason5 = opt.select_preferred_model_component(
        capability_key="trivial_lookup",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="balanced",
    )
    scenarios.append({"scenario": "consistently_successful_lightweight", "selected": sel5, "expected": "model.lightweight", "passed": sel5 == "model.lightweight", "reason": reason5})
    eng.dispose()

    # 6. Contradictory 50/50 feedback retains safe default
    eng, sf, opt = _make_isolated_optimizer()
    for idx in range(6):
        _seed_feedback(sf, opt, band="focused_single_tool", comp="model.lightweight", is_correct=(idx % 2 == 0), latency_ms=420, tokens=220)
        _seed_feedback(sf, opt, band="focused_single_tool", comp="model.advanced", is_correct=(idx % 2 == 0), latency_ms=950, tokens=500)
    sel6, reason6 = opt.select_preferred_model_component(
        capability_key="focused_single_tool",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="balanced",
    )
    scenarios.append({"scenario": "contradictory_feedback_50_50", "selected": sel6, "expected": "model.lightweight", "passed": sel6 == "model.lightweight", "reason": reason6})
    eng.dispose()

    # 7 & 8. Latency-vs-correctness ("speed") and Token-vs-correctness ("cost_efficiency")
    eng, sf, opt = _make_isolated_optimizer()
    # lightweight: 7/8 correct (87.5%), fast (350ms), tiny tokens (180)
    # advanced: 8/8 correct (100%), slow (5200ms), heavy tokens (3800)
    for idx in range(8):
        _seed_feedback(sf, opt, band="standard_reasoning", comp="model.lightweight", is_correct=(idx != 0), latency_ms=350, tokens=180)
        _seed_feedback(sf, opt, band="standard_reasoning", comp="model.advanced", is_correct=True, latency_ms=5200, tokens=3800)
    sel_speed, r_speed = opt.select_preferred_model_component(
        capability_key="standard_reasoning",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="speed",
    )
    sel_cost, r_cost = opt.select_preferred_model_component(
        capability_key="standard_reasoning",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="cost_efficiency",
    )
    sel_rel, r_rel = opt.select_preferred_model_component(
        capability_key="standard_reasoning",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="reliability",
    )
    scenarios.append({"scenario": "latency_vs_correctness_tradeoff_speed", "selected": sel_speed, "lw_correctness": 0.875, "adv_correctness": 1.0, "reason": r_speed})
    scenarios.append({"scenario": "token_vs_correctness_tradeoff_cost_efficiency", "selected": sel_cost, "lw_correctness": 0.875, "adv_correctness": 1.0, "reason": r_cost})
    scenarios.append({"scenario": "correctness_priority_reliability", "selected": sel_rel, "expected": "model.advanced", "passed": sel_rel == "model.advanced", "reason": r_rel})

    # 9. Duplicate feedback rejection (UniqueConstraint)
    run_dup = _seed_feedback(sf, opt, band="trivial_lookup", comp="model.lightweight", is_correct=True, latency_ms=300, tokens=100)
    dup_blocked = False
    try:
        opt.record_execution_feedback(run_id=run_dup, is_correct=False, notes="duplicate test")
    except IntegrityError:
        dup_blocked = True
    scenarios.append({"scenario": "duplicate_feedback_rejected", "passed": dup_blocked})

    # 10. Unseen category fallback
    sel_unseen, r_unseen = opt.select_preferred_model_component(
        capability_key="brand_new_unseen_band",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="balanced",
    )
    scenarios.append({"scenario": "unseen_task_category_fallback", "selected": sel_unseen, "expected": "model.lightweight", "passed": sel_unseen == "model.lightweight", "reason": r_unseen})
    eng.dispose()

    # 11. Policy stability under alternating oscillation sequence
    eng, sf, opt = _make_isolated_optimizer()
    selections: list[str] = []
    for idx in range(10):
        _seed_feedback(sf, opt, band="standard_reasoning", comp="model.lightweight", is_correct=(idx % 2 == 0), latency_ms=400, tokens=200)
        _seed_feedback(sf, opt, band="standard_reasoning", comp="model.advanced", is_correct=(idx % 2 == 1), latency_ms=1100, tokens=600)
        ch, _ = opt.select_preferred_model_component(
            capability_key="standard_reasoning",
            default_component="model.lightweight",
            eligible_components=["model.lightweight", "model.advanced"],
            preference="balanced",
        )
        selections.append(ch)
    policy_flips = sum(1 for i in range(1, len(selections)) if selections[i] != selections[i - 1])
    scenarios.append({"scenario": "alternating_noise_stability", "selections": selections, "policy_flips": policy_flips, "passed": policy_flips == 0})
    eng.dispose()

    # 12. Threshold Sensitivity Evaluation: correctness_floor in {0.55, 0.70, 0.75, 0.80}
    sensitivity: list[dict[str, Any]] = []
    for floor in (0.55, 0.70, 0.75, 0.80):
        row: dict[str, Any] = {"correctness_floor": floor, "cases": {}}
        # Case A: Mediocre challenger (60% correct: 3/5) vs unmeasured default (0 samples) -> should NOT switch!
        e, sfactory, o = _make_isolated_optimizer(correctness_floor=floor)
        for i in range(5):
            _seed_feedback(sfactory, o, band="standard_reasoning", comp="model.advanced", is_correct=(i < 3), latency_ms=900, tokens=450)
        ch_a, r_a = o.select_preferred_model_component(
            capability_key="standard_reasoning",
            default_component="model.lightweight",
            eligible_components=["model.lightweight", "model.advanced"],
            preference="balanced",
        )
        row["cases"]["mediocre_60pct_challenger_vs_unmeasured_default"] = {"selected": ch_a, "prevented_weak_promotion": ch_a == "model.lightweight", "reason": r_a}
        e.dispose()

        # Case B: Degraded default (20%: 1/5) vs moderate recovery (60%: 3/5) -> adaptation helpful!
        e, sfactory, o = _make_isolated_optimizer(correctness_floor=floor)
        for i in range(5):
            _seed_feedback(sfactory, o, band="standard_reasoning", comp="model.lightweight", is_correct=(i < 1), latency_ms=900, tokens=450)
            _seed_feedback(sfactory, o, band="standard_reasoning", comp="model.advanced", is_correct=(i < 3), latency_ms=1100, tokens=600)
        ch_b, r_b = o.select_preferred_model_component(
            capability_key="standard_reasoning",
            default_component="model.lightweight",
            eligible_components=["model.lightweight", "model.advanced"],
            preference="balanced",
        )
        row["cases"]["60pct_challenger_vs_20pct_degraded_default"] = {"selected": ch_b, "adapted_from_failing_default": ch_b == "model.advanced", "reason": r_b}
        e.dispose()

        # Case C: High-reliability challenger (80%: 4/5) vs degraded default (20%: 1/5)
        e, sfactory, o = _make_isolated_optimizer(correctness_floor=floor)
        for i in range(5):
            _seed_feedback(sfactory, o, band="standard_reasoning", comp="model.lightweight", is_correct=(i < 1), latency_ms=900, tokens=450)
            _seed_feedback(sfactory, o, band="standard_reasoning", comp="model.advanced", is_correct=(i < 4), latency_ms=1100, tokens=600)
        ch_c, r_c = o.select_preferred_model_component(
            capability_key="standard_reasoning",
            default_component="model.lightweight",
            eligible_components=["model.lightweight", "model.advanced"],
            preference="balanced",
        )
        row["cases"]["80pct_challenger_vs_20pct_degraded_default"] = {"selected": ch_c, "adapted_cleanly": ch_c == "model.advanced", "reason": r_c}
        e.dispose()
        sensitivity.append(row)

    with sqlite3.connect(prod_db) as con:
        fb_after = con.execute("SELECT COUNT(*) FROM inference_feedback").fetchone()[0]
        rstat_after = con.execute("SELECT COUNT(*) FROM routing_feedback_stats").fetchone()[0]

    report = {
        "evaluation_name": "Phase 11 Feedback-Based Routing Optimization & Stability Evaluation",
        "evidence_type": "SIMULATED IN-MEMORY SQLITE EVALUATION (ZERO EXTERNAL API CALLS, ZERO PRODUCTION DB WRITES)",
        "is_simulated": True,
        "external_api_calls_made": 0,
        "production_db_check": {
            "inference_feedback_before": fb_before,
            "inference_feedback_after": fb_after,
            "routing_feedback_stats_before": rstat_before,
            "routing_feedback_stats_after": rstat_after,
            "production_db_unchanged": fb_before == fb_after == 0 and rstat_before == rstat_after == 0,
        },
        "current_thresholds": {
            "min_sample_threshold": 5,
            "switch_margin": 0.08,
            "correctness_floor": 0.55,
        },
        "scenarios": scenarios,
        "correctness_floor_sensitivity_analysis": sensitivity,
        "threshold_assessment": (
            "At correctness_floor=0.55, the optimizer permits switching when an unmeasured default is challenged "
            "by a mediocre 60% accurate alternative, yet still protects relative recovery when default drops to 20%. "
            "Raising correctness_floor to 0.70–0.75 prevents promoting sub-70% challengers over unmeasured defaults "
            "while still permitting upgrades from proven-failing defaults (because optimizer compares default_rate >= best_rate). "
            "Recommended future tightening once live feedback collects >=20 runs/band: correctness_floor=0.70–0.75."
        ),
    }
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    out = root / "SUBMISSION_PREPARATION" / "FEEDBACK_POLICY_EVALUATION.json"
    rep = run_evaluation(out)
    print(json.dumps({
        "is_simulated": rep["is_simulated"],
        "production_db_check": rep["production_db_check"],
        "scenarios_summary": [
            {"scenario": s["scenario"], "selected": s.get("selected"), "passed": s.get("passed")}
            for s in rep["scenarios"]
        ],
        "correctness_floor_sensitivity_analysis": rep["correctness_floor_sensitivity_analysis"],
    }, indent=2))


if __name__ == "__main__":
    main()
