"""Versioned benchmark dataset, execution-session, progress, and export endpoints."""

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.api.dependencies import get_adapter_registry, get_app_settings, get_benchmark_runner
from app.adapters.registry import AdapterRegistry
from app.core.config import Settings
from app.benchmark.schemas import (
    BenchmarkConfiguration,
    BenchmarkDatasetSummary,
    BenchmarkDryRunResponse,
    BenchmarkResultResponse,
    BenchmarkResumeRequest,
    BenchmarkSessionListResponse,
    BenchmarkSessionResponse,
)
from app.benchmark.service import (
    BenchmarkNotFound,
    BenchmarkRunner,
    BenchmarkSessionConflict,
    BenchmarkStateError,
)
from app.benchmark.v2 import (
    CATEGORY_EVALUATION_MODE,
    UpgradedDatasetSummary,
    UpgradedDryRunResponse,
    dry_run_v2_plan,
    load_v2_dataset,
)
from app.benchmark.v2_runner import (
    Phase11EvidenceBundle,
    UpgradedEvidenceStatusResponse,
    UpgradedLiveExecutionPlansResponse,
    UpgradedRunRequest,
    UpgradedRunResponse,
    build_v2_live_execution_plans,
    load_latest_v2_evidence,
    load_phase11_evidence_bundle,
    run_v2_bounded_benchmark,
)
from collections import Counter
from typing import Literal

router = APIRouter(prefix="/benchmarks", tags=["benchmarks"])


def _not_found(exc: BenchmarkNotFound) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Benchmark session '{exc.args[0]}' not found.",
    )


@router.get("/datasets", response_model=list[BenchmarkDatasetSummary])
async def list_benchmark_datasets(
    runner: BenchmarkRunner = Depends(get_benchmark_runner),
) -> list[BenchmarkDatasetSummary]:
    """List validated versioned datasets without revealing their answer keys."""
    return runner.list_datasets()


@router.post("/dry-run", response_model=BenchmarkDryRunResponse)
async def dry_run_benchmark(
    payload: BenchmarkConfiguration,
    runner: BenchmarkRunner = Depends(get_benchmark_runner),
) -> BenchmarkDryRunResponse:
    """Estimate pipeline model calls and enforceable resource limits without inference."""
    try:
        return runner.dry_run(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/sessions",
    response_model=BenchmarkSessionResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_benchmark(
    payload: BenchmarkConfiguration,
    runner: BenchmarkRunner = Depends(get_benchmark_runner),
) -> BenchmarkSessionResponse:
    """Start an explicitly requested sequential benchmark session."""
    try:
        return await runner.start(payload)
    except BenchmarkSessionConflict as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/sessions", response_model=BenchmarkSessionListResponse)
async def list_benchmark_sessions(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    runner: BenchmarkRunner = Depends(get_benchmark_runner),
) -> BenchmarkSessionListResponse:
    """List previously persisted benchmark sessions."""
    return runner.list_sessions(limit=limit, offset=offset)


@router.get("/sessions/{session_id}", response_model=BenchmarkSessionResponse)
async def get_benchmark_session(
    session_id: str,
    runner: BenchmarkRunner = Depends(get_benchmark_runner),
) -> BenchmarkSessionResponse:
    """Inspect benchmark lifecycle state and incremental pipeline aggregates."""
    try:
        return runner.get_session(session_id)
    except BenchmarkNotFound as exc:
        raise _not_found(exc) from exc


@router.get("/sessions/{session_id}/results", response_model=list[BenchmarkResultResponse])
async def get_benchmark_results(
    session_id: str,
    runner: BenchmarkRunner = Depends(get_benchmark_runner),
) -> list[BenchmarkResultResponse]:
    """Return persisted per-case and per-pipeline results."""
    try:
        return runner.get_results(session_id)
    except BenchmarkNotFound as exc:
        raise _not_found(exc) from exc


@router.post("/sessions/{session_id}/cancel", response_model=BenchmarkSessionResponse)
async def cancel_benchmark(
    session_id: str,
    runner: BenchmarkRunner = Depends(get_benchmark_runner),
) -> BenchmarkSessionResponse:
    """Request safe cancellation after the current bounded case/pipeline pair."""
    try:
        return await runner.cancel(session_id)
    except BenchmarkNotFound as exc:
        raise _not_found(exc) from exc
    except BenchmarkStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/resume", response_model=BenchmarkSessionResponse)
async def resume_benchmark(
    session_id: str,
    payload: BenchmarkResumeRequest | None = None,
    runner: BenchmarkRunner = Depends(get_benchmark_runner),
) -> BenchmarkSessionResponse:
    """Resume a partial non-quota session without rerunning persisted result pairs."""
    try:
        return await runner.resume(session_id, payload)
    except BenchmarkNotFound as exc:
        raise _not_found(exc) from exc
    except BenchmarkSessionConflict as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except BenchmarkStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("/sessions/{session_id}/export.json")
async def export_benchmark_json(
    session_id: str,
    runner: BenchmarkRunner = Depends(get_benchmark_runner),
) -> Response:
    """Download a JSON export of stored metadata, aggregates, and measured results."""
    try:
        data = runner.export_json(session_id)
    except BenchmarkNotFound as exc:
        raise _not_found(exc) from exc
    return Response(
        content=json.dumps(data, indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="benchmark-{session_id}.json"'},
    )


@router.get("/sessions/{session_id}/export.csv")
async def export_benchmark_csv(
    session_id: str,
    runner: BenchmarkRunner = Depends(get_benchmark_runner),
) -> Response:
    """Download per-case results as CSV without credentials or prompts."""
    try:
        data = runner.export_csv(session_id)
    except BenchmarkNotFound as exc:
        raise _not_found(exc) from exc
    return Response(
        content=data,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="benchmark-{session_id}.csv"'},
    )


@router.get("/v2/dataset", response_model=UpgradedDatasetSummary)
async def get_v2_benchmark_dataset() -> UpgradedDatasetSummary:
    """Return validated metadata for the upgraded 11-category v2 evaluation suite."""
    dataset = load_v2_dataset()
    return UpgradedDatasetSummary(
        dataset_id=dataset.dataset_id,
        version=dataset.version,
        suite=dataset.suite,
        case_count=len(dataset.cases),
        category_counts=dict(Counter(case.category for case in dataset.cases)),
        evaluation_mode_counts=dict(
            Counter(
                case.evaluation_mode or CATEGORY_EVALUATION_MODE[case.category]
                for case in dataset.cases
            )
        ),
        category_evaluation_modes=dict(CATEGORY_EVALUATION_MODE),
        preserves_v1_suites=True,
    )


@router.post("/v2/dry-run", response_model=UpgradedDryRunResponse)
async def dry_run_v2_benchmark(
    optimization_preference: Literal["speed", "balanced", "cost_efficiency", "reliability"] = Query(
        default="balanced"
    ),
    adapter_registry: AdapterRegistry = Depends(get_adapter_registry),
) -> UpgradedDryRunResponse:
    """Estimate upgraded_v2 model calls across all 11 categories without making provider requests."""
    return dry_run_v2_plan(
        adapter_registry=adapter_registry,
        optimization_preference=optimization_preference,
    )


@router.get("/v2/live-plans", response_model=UpgradedLiveExecutionPlansResponse)
async def get_v2_live_execution_plans(
    adapter_registry: AdapterRegistry = Depends(get_adapter_registry),
) -> UpgradedLiveExecutionPlansResponse:
    """Return Plan A/B/C quota-conscious live evaluation proposals (0 external calls)."""
    return build_v2_live_execution_plans(adapter_registry=adapter_registry)


@router.get("/v2/evidence", response_model=UpgradedEvidenceStatusResponse)
async def get_v2_latest_evidence() -> UpgradedEvidenceStatusResponse:
    """Return the latest persisted V2 evidence artifact or honest pending state."""
    return load_latest_v2_evidence()


@router.get("/phase11-evidence", response_model=Phase11EvidenceBundle)
async def get_phase11_evidence() -> Phase11EvidenceBundle:
    """Return persisted offline, fault-injection, and simulated optimizer evidence cleanly."""
    return load_phase11_evidence_bundle()


@router.post("/v2/run", response_model=UpgradedRunResponse)
async def run_v2_benchmark(
    payload: UpgradedRunRequest,
    adapter_registry: AdapterRegistry = Depends(get_adapter_registry),
    settings: Settings = Depends(get_app_settings),
) -> UpgradedRunResponse:
    """Execute a strictly bounded upgraded_v2 subset (live runs require owner_approved=true)."""
    try:
        return await run_v2_bounded_benchmark(
            request=payload,
            adapter_registry=adapter_registry,
            settings=settings,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
