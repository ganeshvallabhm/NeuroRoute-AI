"""Document upload, listing, inspection, and lexical TF-IDF retrieval endpoints."""

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from app.api.dependencies import (
    get_app_settings,
    get_component_registry,
    get_ingestion_service,
    get_telemetry_service,
)
from app.components.registry import ComponentRegistry
from app.core.config import Settings
from app.schemas.phase1 import (
    DocumentChunkItem,
    DocumentDetailResponse,
    DocumentRetrieveRequest,
    DocumentRetrieveResponse,
    DocumentsListResponse,
    DocumentSummaryItem,
    DocumentUploadResponse,
)
from app.services.telemetry import ComponentTelemetryInput, TelemetryService
from app.tools.ingestion import DocumentIngestionService, DocumentValidationError
from app.tools.retriever import RetrievalOutput

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and index a PDF or TXT document",
)
async def upload_document(
    file: UploadFile = File(...),
    settings: Settings = Depends(get_app_settings),
    ingestion: DocumentIngestionService = Depends(get_ingestion_service),
    telemetry: TelemetryService = Depends(get_telemetry_service),
) -> DocumentUploadResponse:
    """Validate, parse, chunk, and persist a PDF or TXT upload into SQLite."""
    raw_bytes = await file.read(settings.neuroroute_max_upload_bytes + 1)
    if len(raw_bytes) > settings.neuroroute_max_upload_bytes:
        telemetry.record_run(
            endpoint="/api/v1/documents/upload",
            request_summary=f"upload rejected oversize ({len(raw_bytes)} bytes)",
            status="rejected",
            total_latency_ms=0.0,
            error_category="invalid_input",
            error_message="Uploaded file exceeds max allowed size.",
            components=[
                ComponentTelemetryInput(
                    component_id="tool.document_ingestion",
                    component_category="retrieval",
                    latency_ms=0.0,
                    status="rejected",
                    is_model_call=False,
                    error_category="invalid_input",
                    error_message="Uploaded file exceeds max allowed size.",
                )
            ],
        )
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds max allowed size of {settings.neuroroute_max_upload_bytes} bytes.",
        )

    try:
        record, duration_ms = ingestion.ingest_bytes(
            filename=file.filename,
            content_type=file.content_type,
            raw_bytes=raw_bytes,
        )
    except DocumentValidationError as exc:
        telemetry.record_run(
            endpoint="/api/v1/documents/upload",
            request_summary=f"upload rejected: {(file.filename or 'unknown')[:100]}",
            status="rejected",
            total_latency_ms=0.0,
            error_category="invalid_input",
            error_message=str(exc),
            components=[
                ComponentTelemetryInput(
                    component_id="tool.document_ingestion",
                    component_category="retrieval",
                    latency_ms=0.0,
                    status="rejected",
                    is_model_call=False,
                    error_category="invalid_input",
                    error_message=str(exc),
                )
            ],
        )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    run_id = telemetry.record_run(
        endpoint="/api/v1/documents/upload",
        request_summary=f"upload: {record.original_filename} ({record.chunk_count} chunks)",
        status="success",
        total_latency_ms=duration_ms,
        components=[
            ComponentTelemetryInput(
                component_id="tool.document_ingestion",
                component_category="retrieval",
                latency_ms=duration_ms,
                status="success",
                is_model_call=False,
                metadata={"document_id": record.id, "chunk_count": record.chunk_count},
            )
        ],
    )

    return DocumentUploadResponse(
        run_id=run_id,
        document_id=record.id,
        filename=record.original_filename,
        content_type=record.content_type,
        file_size_bytes=record.file_size_bytes,
        sha256_hash=record.sha256_hash,
        page_count=record.page_count,
        chunk_count=record.chunk_count,
        character_count=record.character_count,
        status=record.status,
        duration_ms=duration_ms,
        created_at=record.created_at,
    )


@router.get("", response_model=DocumentsListResponse, summary="List uploaded documents")
async def list_documents(
    ingestion: DocumentIngestionService = Depends(get_ingestion_service),
) -> DocumentsListResponse:
    """List metadata for all uploaded and indexed documents."""
    records = ingestion.list_documents()
    items = [
        DocumentSummaryItem(
            document_id=r.id,
            filename=r.original_filename,
            content_type=r.content_type,
            file_size_bytes=r.file_size_bytes,
            page_count=r.page_count,
            chunk_count=r.chunk_count,
            character_count=r.character_count,
            status=r.status,
            created_at=r.created_at,
        )
        for r in records
    ]
    return DocumentsListResponse(documents=items, total_count=len(items))


@router.get(
    "/{document_id}",
    response_model=DocumentDetailResponse,
    summary="Inspect document metadata and chunks",
)
async def get_document(
    document_id: str,
    ingestion: DocumentIngestionService = Depends(get_ingestion_service),
) -> DocumentDetailResponse:
    """Return document metadata and ordered chunks for the requested document_id."""
    doc, chunks = ingestion.get_document_with_chunks(document_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found.",
        )
    return DocumentDetailResponse(
        document_id=doc.id,
        filename=doc.original_filename,
        content_type=doc.content_type,
        file_size_bytes=doc.file_size_bytes,
        sha256_hash=doc.sha256_hash,
        page_count=doc.page_count,
        chunk_count=doc.chunk_count,
        character_count=doc.character_count,
        status=doc.status,
        created_at=doc.created_at,
        chunks=[
            DocumentChunkItem(
                chunk_id=c.id,
                chunk_index=c.chunk_index,
                page_number=c.page_number,
                content=c.content,
                token_count=c.token_count,
            )
            for c in chunks
        ],
    )


@router.post(
    "/retrieve",
    response_model=DocumentRetrieveResponse,
    summary="Retrieve relevant passages via lexical TF-IDF",
)
async def retrieve_documents(
    payload: DocumentRetrieveRequest,
    registry: ComponentRegistry = Depends(get_component_registry),
    telemetry: TelemetryService = Depends(get_telemetry_service),
) -> DocumentRetrieveResponse:
    """Rank indexed chunks using lexical TF-IDF cosine similarity and persist telemetry."""
    component = registry.get("tool.tfidf_retriever")
    result = await component.execute(payload.model_dump())

    run_id = telemetry.record_run(
        endpoint="/api/v1/documents/retrieve",
        request_summary=f"retrieve: {payload.query[:200]}",
        status=result.status,
        total_latency_ms=result.latency_ms,
        error_category=result.error_category,
        error_message=result.error_message,
        components=[
            ComponentTelemetryInput(
                component_id=result.component_id,
                component_category=result.category,
                latency_ms=result.latency_ms,
                status=result.status,
                is_model_call=False,
                error_category=result.error_category,
                error_message=result.error_message,
                metadata={
                    "matched_count": result.output.get("matched_count") if result.output else 0
                },
            )
        ],
    )

    if result.status != "success" or result.output is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result.error_message or "Retrieval failed.",
        )

    return DocumentRetrieveResponse(
        run_id=run_id,
        retrieval=RetrievalOutput.model_validate(result.output),
    )
