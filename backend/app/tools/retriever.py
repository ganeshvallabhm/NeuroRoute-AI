"""Lightweight pure-Python lexical TF-IDF retrieval engine over SQLite document chunks."""

from collections import Counter
import math
import re
import time
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.components.base import BaseComponent
from app.db.models import DocumentChunk, DocumentRecord

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize_lexical(text: str) -> list[str]:
    """Tokenize text into lowercase alphanumeric lexical tokens."""
    return _TOKEN_RE.findall(text.lower())


class RetrievalHit(BaseModel):
    """A single ranked passage returned by lexical TF-IDF search."""

    chunk_id: str
    document_id: str
    source_filename: str
    page_number: int | None
    chunk_index: int
    score: float
    excerpt: str
    matched_terms: list[str]


class RetrievalInput(BaseModel):
    """Input schema for lexical TF-IDF passage retrieval."""

    query: str = Field(min_length=1, max_length=2000)
    document_ids: list[str] | None = Field(default=None, max_length=50)
    top_k: int = Field(default=5, ge=1, le=20)
    min_score: float = Field(default=0.05, ge=0.0, le=1.0)


class RetrievalOutput(BaseModel):
    """Output schema explicitly identifying lexical TF-IDF retrieval results."""

    query: str
    retrieval_method: str = "lexical_tfidf"
    is_semantic_embedding: bool = False
    corpus_chunks_searched: int
    matched_count: int
    hits: list[RetrievalHit]
    empty_reason: str | None = None
    duration_ms: float


def retrieve_tfidf_passages(
    session_factory: sessionmaker[Session],
    *,
    query: str,
    document_ids: list[str] | None = None,
    top_k: int = 5,
    min_score: float = 0.05,
) -> RetrievalOutput:
    """Score persisted document chunks against query using L2-normalized TF-IDF cosine similarity."""
    start = time.monotonic()
    query_tokens = tokenize_lexical(query)

    with session_factory() as session:
        stmt = select(DocumentChunk, DocumentRecord.original_filename).join(
            DocumentRecord, DocumentChunk.document_id == DocumentRecord.id
        )
        if document_ids is not None:
            if not document_ids:
                elapsed_ms = round((time.monotonic() - start) * 1000.0, 2)
                return RetrievalOutput(
                    query=query,
                    corpus_chunks_searched=0,
                    matched_count=0,
                    hits=[],
                    empty_reason="Empty document_ids filter provided.",
                    duration_ms=elapsed_ms,
                )
            stmt = stmt.where(DocumentChunk.document_id.in_(document_ids))

        rows = list(session.execute(stmt).all())

    if not rows:
        elapsed_ms = round((time.monotonic() - start) * 1000.0, 2)
        return RetrievalOutput(
            query=query,
            corpus_chunks_searched=0,
            matched_count=0,
            hits=[],
            empty_reason="No indexed document chunks found for the requested document scope.",
            duration_ms=elapsed_ms,
        )

    if not query_tokens:
        elapsed_ms = round((time.monotonic() - start) * 1000.0, 2)
        return RetrievalOutput(
            query=query,
            corpus_chunks_searched=len(rows),
            matched_count=0,
            hits=[],
            empty_reason="Query contains no indexable alphanumeric terms.",
            duration_ms=elapsed_ms,
        )

    chunk_token_counts: list[Counter[str]] = []
    doc_freq: Counter[str] = Counter()
    for chunk, _filename in rows:
        counts = Counter(tokenize_lexical(chunk.content))
        chunk_token_counts.append(counts)
        for term in counts:
            doc_freq[term] += 1

    num_docs = len(rows)
    idf: dict[str, float] = {
        term: math.log((1.0 + num_docs) / (1.0 + df)) + 1.0
        for term, df in doc_freq.items()
    }

    query_tf = Counter(query_tokens)
    query_vec: dict[str, float] = {}
    for term, count in query_tf.items():
        if term in idf:
            query_vec[term] = (1.0 + math.log(count)) * idf[term]

    if not query_vec:
        elapsed_ms = round((time.monotonic() - start) * 1000.0, 2)
        return RetrievalOutput(
            query=query,
            corpus_chunks_searched=num_docs,
            matched_count=0,
            hits=[],
            empty_reason="No lexical TF-IDF term overlap found between query and indexed chunks.",
            duration_ms=elapsed_ms,
        )

    query_norm = math.sqrt(sum(w * w for w in query_vec.values()))

    scored_hits: list[RetrievalHit] = []
    for (chunk, filename), counts in zip(rows, chunk_token_counts):
        if not counts:
            continue
        doc_norm_sq = 0.0
        dot = 0.0
        matched: list[str] = []
        for term, count in counts.items():
            weight = (1.0 + math.log(count)) * idf[term]
            doc_norm_sq += weight * weight
            if term in query_vec:
                dot += weight * query_vec[term]
                matched.append(term)
        if dot <= 0.0 or doc_norm_sq <= 0.0:
            continue
        score = round(dot / (query_norm * math.sqrt(doc_norm_sq)), 4)
        if score < min_score:
            continue
        scored_hits.append(
            RetrievalHit(
                chunk_id=chunk.id,
                document_id=chunk.document_id,
                source_filename=filename,
                page_number=chunk.page_number,
                chunk_index=chunk.chunk_index,
                score=score,
                excerpt=chunk.content,
                matched_terms=sorted(matched),
            )
        )

    scored_hits.sort(key=lambda h: (-h.score, h.chunk_index))
    top_hits = scored_hits[:top_k]
    elapsed_ms = round((time.monotonic() - start) * 1000.0, 2)

    return RetrievalOutput(
        query=query,
        corpus_chunks_searched=num_docs,
        matched_count=len(top_hits),
        hits=top_hits,
        empty_reason=(
            None
            if top_hits
            else f"No passages met the minimum lexical relevance threshold ({min_score})."
        ),
        duration_ms=elapsed_ms,
    )


class TfidfRetrieverComponent(BaseComponent):
    """Allowlisted lexical TF-IDF document retrieval component."""

    component_id = "tool.tfidf_retriever"
    category = "retrieval"
    name = "Lexical TF-IDF Document Retriever"
    description = (
        "Ranks indexed PDF/TXT chunks using pure-Python lexical TF-IDF cosine similarity "
        "(lexical retrieval, not semantic embeddings) with document filtering and page citations."
    )
    capabilities = ["lexical_retrieval", "document_grounding", "no_llm"]
    input_model = RetrievalInput
    output_model = RetrievalOutput
    uses_llm = False

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        timeout_seconds: float = 5.0,
    ) -> None:
        super().__init__(timeout_seconds=timeout_seconds)
        self._session_factory = session_factory

    async def _run(self, parsed_input: BaseModel) -> tuple[BaseModel, dict[str, Any]]:
        assert isinstance(parsed_input, RetrievalInput)
        output = retrieve_tfidf_passages(
            self._session_factory,
            query=parsed_input.query,
            document_ids=parsed_input.document_ids,
            top_k=parsed_input.top_k,
            min_score=parsed_input.min_score,
        )
        return output, {"is_model_call": False}
