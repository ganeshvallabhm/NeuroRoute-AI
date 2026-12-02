"""Lightweight PDF and TXT document ingestion, validation, chunking, and SQLite storage."""

from dataclasses import dataclass
import base64
import hashlib
import io
from pathlib import Path
import re
import time
from typing import Any

from pydantic import BaseModel, Field
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.components.base import BaseComponent, ComponentError
from app.core.config import Settings
from app.db.database import session_scope
from app.db.models import DocumentChunk, DocumentRecord

ALLOWED_EXTENSIONS = {".txt", ".pdf"}
ALLOWED_CONTENT_TYPES = {
    ".txt": {"text/plain", "application/octet-stream", ""},
    ".pdf": {"application/pdf", "application/octet-stream", ""},
}


class DocumentValidationError(ValueError):
    """Raised when an uploaded file fails type, size, page, or parsing validation."""


@dataclass(frozen=True)
class PageText:
    """Extracted text for a single page of a document."""

    page_number: int
    text: str


@dataclass(frozen=True)
class ChunkDraft:
    """Intermediate chunk slice prior to database persistence."""

    chunk_index: int
    page_number: int
    content: str
    char_start: int
    char_end: int
    token_count: int


def sanitize_filename(filename: str | None) -> str:
    """Return a safe basename stripped of directory traversal and special characters."""
    raw = Path(filename or "uploaded_document.txt").name.strip()
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", raw)
    cleaned = cleaned.lstrip(".")
    return (cleaned or "uploaded_document.txt")[:100]


def chunk_pages(
    pages: list[PageText],
    *,
    chunk_size: int = 700,
    chunk_overlap: int = 100,
) -> list[ChunkDraft]:
    """Split extracted page texts into overlapping word-aligned chunks."""
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")

    drafts: list[ChunkDraft] = []
    chunk_idx = 0
    step = chunk_size - chunk_overlap

    for page in pages:
        normalized = re.sub(r"\s+", " ", page.text).strip()
        if not normalized:
            continue
        length = len(normalized)
        cursor = 0
        while cursor < length:
            end = min(cursor + chunk_size, length)
            if end < length:
                split_at = normalized.rfind(" ", cursor + int(chunk_size * 0.6), end)
                if split_at > cursor:
                    end = split_at
            snippet = normalized[cursor:end].strip()
            if snippet:
                drafts.append(
                    ChunkDraft(
                        chunk_index=chunk_idx,
                        page_number=page.page_number,
                        content=snippet,
                        char_start=cursor,
                        char_end=end,
                        token_count=len(snippet.split()),
                    )
                )
                chunk_idx += 1
            if end >= length:
                break
            next_cursor = max(cursor + 1, end - chunk_overlap)
            if next_cursor <= cursor:
                next_cursor = cursor + step
            cursor = next_cursor

    return drafts


def _extract_txt_pages(raw_bytes: bytes) -> list[PageText]:
    if b"\x00" in raw_bytes:
        raise DocumentValidationError("TXT upload contains binary null bytes and was rejected.")
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DocumentValidationError(
            "TXT upload must be valid UTF-8 encoded plain text."
        ) from exc
    if not text.strip():
        raise DocumentValidationError("TXT upload contains no extractable text.")
    return [PageText(page_number=1, text=text)]


def _extract_pdf_pages(raw_bytes: bytes, *, max_pages: int) -> list[PageText]:
    if not raw_bytes.startswith(b"%PDF-"):
        raise DocumentValidationError("File does not have a valid %PDF- header.")
    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
    except (PdfReadError, Exception) as exc:
        raise DocumentValidationError(f"Malformed PDF file: {exc}") from exc

    total_pages = len(reader.pages)
    if total_pages == 0:
        raise DocumentValidationError("PDF contains zero pages.")
    if total_pages > max_pages:
        raise DocumentValidationError(
            f"PDF page count ({total_pages}) exceeds maximum allowed ({max_pages})."
        )

    pages: list[PageText] = []
    for idx, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception as exc:
            raise DocumentValidationError(
                f"Failed extracting text from PDF page {idx}: {exc}"
            ) from exc
        if text.strip():
            pages.append(PageText(page_number=idx, text=text))

    if not pages:
        raise DocumentValidationError(
            "PDF contains no extractable text (OCR is not enabled in Phase 1)."
        )
    return pages


class DocumentIngestionService:
    """Validates, parses, chunks, and persists TXT and PDF documents in SQLite."""

    def __init__(self, session_factory: sessionmaker[Session], settings: Settings) -> None:
        self._session_factory = session_factory
        self._settings = settings

    def ingest_bytes(
        self,
        *,
        filename: str | None,
        content_type: str | None,
        raw_bytes: bytes,
        chunk_size: int = 700,
        chunk_overlap: int = 100,
    ) -> tuple[DocumentRecord, float]:
        """Validate, extract text, chunk, and store document metadata in SQLite."""
        start = time.monotonic()
        safe_name = sanitize_filename(filename)
        ext = Path(safe_name).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise DocumentValidationError(
                f"Unsupported file extension '{ext or 'none'}'. Only .pdf and .txt are allowed."
            )

        normalized_ct = (content_type or "").split(";")[0].strip().lower()
        if normalized_ct not in ALLOWED_CONTENT_TYPES[ext]:
            raise DocumentValidationError(
                f"Content type '{normalized_ct}' does not match extension '{ext}'."
            )

        size_bytes = len(raw_bytes)
        if size_bytes == 0:
            raise DocumentValidationError("Uploaded file is empty.")
        if size_bytes > self._settings.neuroroute_max_upload_bytes:
            raise DocumentValidationError(
                f"File size ({size_bytes} bytes) exceeds limit "
                f"({self._settings.neuroroute_max_upload_bytes} bytes)."
            )

        if ext == ".txt":
            pages = _extract_txt_pages(raw_bytes)
            canonical_ct = "text/plain"
            page_count = 1
        else:
            pages = _extract_pdf_pages(raw_bytes, max_pages=self._settings.neuroroute_max_pdf_pages)
            canonical_ct = "application/pdf"
            page_count = len(PdfReader(io.BytesIO(raw_bytes)).pages)

        chunks = chunk_pages(pages, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        if not chunks:
            raise DocumentValidationError("Document produced zero indexable text chunks.")

        sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
        total_chars = sum(len(c.content) for c in chunks)

        with session_scope(self._session_factory) as session:
            record = DocumentRecord(
                original_filename=safe_name,
                safe_filename=f"{sha256_hex[:12]}_{safe_name}",
                content_type=canonical_ct,
                file_size_bytes=size_bytes,
                sha256_hash=sha256_hex,
                page_count=page_count,
                chunk_count=len(chunks),
                character_count=total_chars,
                status="indexed",
            )
            session.add(record)
            session.flush()

            for draft in chunks:
                session.add(
                    DocumentChunk(
                        document_id=record.id,
                        chunk_index=draft.chunk_index,
                        page_number=draft.page_number,
                        content=draft.content,
                        char_start=draft.char_start,
                        char_end=draft.char_end,
                        token_count=draft.token_count,
                    )
                )

            session.refresh(record)

        elapsed_ms = round((time.monotonic() - start) * 1000.0, 2)
        return record, elapsed_ms

    def list_documents(self) -> list[DocumentRecord]:
        """List all persisted documents newest-first."""
        with self._session_factory() as session:
            stmt = select(DocumentRecord).order_by(DocumentRecord.created_at.desc())
            return list(session.execute(stmt).scalars())

    def get_document_with_chunks(
        self, document_id: str
    ) -> tuple[DocumentRecord | None, list[DocumentChunk]]:
        """Retrieve a single document record and its ordered chunks."""
        with self._session_factory() as session:
            doc = session.get(DocumentRecord, document_id)
            if doc is None:
                return None, []
            chunks = list(
                session.execute(
                    select(DocumentChunk)
                    .where(DocumentChunk.document_id == document_id)
                    .order_by(DocumentChunk.chunk_index.asc())
                ).scalars()
            )
            return doc, chunks


class DocumentIngestionInput(BaseModel):
    """Input schema for registering/invoking document ingestion as a component."""

    filename: str = Field(min_length=1, max_length=255)
    content_type: str | None = None
    content_base64: str = Field(min_length=1)


class DocumentIngestionOutput(BaseModel):
    """Output metadata produced by document ingestion."""

    document_id: str
    filename: str
    content_type: str
    file_size_bytes: int
    page_count: int
    chunk_count: int
    character_count: int
    duration_ms: float


class DocumentIngestionComponent(BaseComponent):
    """Allowlisted PDF/TXT document parsing, chunking, and SQLite persistence component."""

    component_id = "tool.document_ingestion"
    category = "retrieval"
    name = "Document Ingestion & Chunker"
    description = (
        "Validates, extracts text (PDF/TXT without OCR), chunks with page citations, "
        "and persists documents into SQLite."
    )
    capabilities = ["document_parsing", "pdf_txt_ingestion", "chunking", "no_llm"]
    input_model = DocumentIngestionInput
    output_model = DocumentIngestionOutput
    uses_llm = False

    def __init__(
        self,
        ingestion_service: DocumentIngestionService,
        *,
        timeout_seconds: float = 10.0,
    ) -> None:
        super().__init__(timeout_seconds=timeout_seconds)
        self._service = ingestion_service

    async def _run(self, parsed_input: BaseModel) -> tuple[BaseModel, dict[str, Any]]:
        assert isinstance(parsed_input, DocumentIngestionInput)
        try:
            raw = base64.b64decode(parsed_input.content_base64, validate=True)
        except Exception as exc:
            raise ComponentError(
                "Invalid base64 document payload.",
                status="rejected",
                error_category="invalid_input",
            ) from exc

        try:
            record, duration_ms = self._service.ingest_bytes(
                filename=parsed_input.filename,
                content_type=parsed_input.content_type,
                raw_bytes=raw,
            )
        except DocumentValidationError as exc:
            raise ComponentError(
                str(exc),
                status="rejected",
                error_category="invalid_input",
            ) from exc

        output = DocumentIngestionOutput(
            document_id=record.id,
            filename=record.original_filename,
            content_type=record.content_type,
            file_size_bytes=record.file_size_bytes,
            page_count=record.page_count,
            chunk_count=record.chunk_count,
            character_count=record.character_count,
            duration_ms=duration_ms,
        )
        return output, {"is_model_call": False}
