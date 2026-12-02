"""Tests for PDF/TXT document ingestion, validation, TF-IDF retrieval, and isolation."""

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _build_minimal_pdf(pages: list[str]) -> bytes:
    """Construct a valid minimal multi-page PDF-1.4 byte stream in pure Python."""
    objects: list[bytes] = []
    num_pages = len(pages)
    kids_refs = " ".join(f"{4 + 2 * i} 0 R" for i in range(num_pages))

    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objects.append(f"2 0 obj\n<< /Type /Pages /Kids [{kids_refs}] /Count {num_pages} >>\nendobj\n".encode("ascii"))
    objects.append(
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    )

    for i, text in enumerate(pages):
        page_num = 4 + 2 * i
        stream_num = 5 + 2 * i
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream_body = f"BT\n/F1 12 Tf\n72 720 Td\n({escaped}) Tj\nET\n".encode("latin-1")
        page_obj = (
            f"{page_num} 0 obj\n"
            f"<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 3 0 R >> >> "
            f"/MediaBox [0 0 612 792] /Contents {stream_num} 0 R >>\nendobj\n"
        ).encode("ascii")
        stream_obj = (
            f"{stream_num} 0 obj\n<< /Length {len(stream_body)} >>\nstream\n".encode("ascii")
            + stream_body
            + b"endstream\nendobj\n"
        )
        objects.append(page_obj)
        objects.append(stream_obj)

    header = b"%PDF-1.4\n"
    offsets = [0]
    body = bytearray(header)
    for obj in objects:
        offsets.append(len(body))
        body.extend(obj)

    xref_pos = len(body)
    body.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        body.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    body.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(body)


def _client(**setting_overrides: object) -> TestClient:
    setting_overrides.setdefault("neuroroute_database_url", "sqlite:///:memory:")
    app = create_app(settings=Settings(_env_file=None, **setting_overrides))  # type: ignore[arg-type]
    return TestClient(app)


def test_txt_and_pdf_upload_listing_and_chunk_persistence() -> None:
    client = _client()

    txt_content = (
        b"NeuroRoute AI routes simple factual queries to lightweight models "
        b"while reserving reasoning models and verification passes for complex tasks."
    )
    txt_resp = client.post(
        "/api/v1/documents/upload",
        files={"file": ("../../etc/notes_guide.txt", txt_content, "text/plain")},
    )
    assert txt_resp.status_code == 201
    txt_data = txt_resp.json()
    assert txt_data["filename"] == "notes_guide.txt"
    assert txt_data["content_type"] == "text/plain"
    assert txt_data["page_count"] == 1
    assert txt_data["chunk_count"] >= 1

    pdf_bytes = _build_minimal_pdf(
        [
            "Page one discusses adaptive DAG scheduling and token budgets.",
            "Page two explains safe AST deterministic arithmetic evaluation.",
        ]
    )
    pdf_resp = client.post(
        "/api/v1/documents/upload",
        files={"file": ("architecture_overview.pdf", pdf_bytes, "application/pdf")},
    )
    assert pdf_resp.status_code == 201
    pdf_data = pdf_resp.json()
    assert pdf_data["content_type"] == "application/pdf"
    assert pdf_data["page_count"] == 2
    assert pdf_data["chunk_count"] == 2

    list_resp = client.get("/api/v1/documents")
    assert list_resp.status_code == 200
    assert list_resp.json()["total_count"] == 2

    detail_resp = client.get(f"/api/v1/documents/{pdf_data['document_id']}")
    assert detail_resp.status_code == 200
    chunks = detail_resp.json()["chunks"]
    assert chunks[0]["page_number"] == 1
    assert chunks[1]["page_number"] == 2


def test_invalid_file_uploads_rejected() -> None:
    client = _client(neuroroute_max_upload_bytes=2048, neuroroute_max_pdf_pages=2)

    # Unsupported extension
    r1 = client.post(
        "/api/v1/documents/upload",
        files={"file": ("script.py", b"print('hi')", "text/plain")},
    )
    assert r1.status_code == 400

    # Empty upload
    r2 = client.post(
        "/api/v1/documents/upload",
        files={"file": ("empty.txt", b"", "text/plain")},
    )
    assert r2.status_code == 400

    # Oversized upload
    r3 = client.post(
        "/api/v1/documents/upload",
        files={"file": ("big.txt", b"a" * 3000, "text/plain")},
    )
    assert r3.status_code == 413

    # Binary null bytes inside .txt
    r4 = client.post(
        "/api/v1/documents/upload",
        files={"file": ("fake.txt", b"hello\x00world", "text/plain")},
    )
    assert r4.status_code == 400

    # Corrupted PDF bytes
    r5 = client.post(
        "/api/v1/documents/upload",
        files={"file": ("broken.pdf", b"%PDF-1.4 broken-data", "application/pdf")},
    )
    assert r5.status_code == 400

    # Page count exceeding limit (3 > 2)
    three_page_pdf = _build_minimal_pdf(["One", "Two", "Three"])
    r6 = client.post(
        "/api/v1/documents/upload",
        files={"file": ("three.pdf", three_page_pdf, "application/pdf")},
    )
    assert r6.status_code == 400
    assert "exceeds maximum allowed" in r6.json()["detail"]

    # Blank text PDF rejected (no OCR)
    blank_pdf = _build_minimal_pdf(["   "])
    r7 = client.post(
        "/api/v1/documents/upload",
        files={"file": ("scanned.pdf", blank_pdf, "application/pdf")},
    )
    assert r7.status_code == 400
    assert "OCR is not enabled" in r7.json()["detail"]


def test_tfidf_retrieval_relevance_isolation_and_empty_results() -> None:
    client = _client()

    # Empty corpus check
    empty_res = client.post(
        "/api/v1/documents/retrieve",
        json={"query": "adaptive token budget", "top_k": 3},
    )
    assert empty_res.status_code == 200
    assert empty_res.json()["retrieval"]["matched_count"] == 0
    assert empty_res.json()["retrieval"]["is_semantic_embedding"] is False
    assert empty_res.json()["retrieval"]["retrieval_method"] == "lexical_tfidf"

    doc_a = client.post(
        "/api/v1/documents/upload",
        files={
            "file": (
                "alpha_policy.txt",
                b"Alpha policy sets unit price at 36 dollars for 247 server licenses.",
                "text/plain",
            )
        },
    ).json()["document_id"]

    doc_b_pdf = _build_minimal_pdf(
        [
            "Beta manual covers cooling fan replacement steps.",
            "Beta page two specifies telemetry budget thresholds and solar battery reserves.",
        ]
    )
    doc_b = client.post(
        "/api/v1/documents/upload",
        files={"file": ("beta_manual.pdf", doc_b_pdf, "application/pdf")},
    ).json()["document_id"]

    # Relevant query over all docs
    hit_resp = client.post(
        "/api/v1/documents/retrieve",
        json={"query": "telemetry budget solar battery", "top_k": 3},
    )
    assert hit_resp.status_code == 200
    retrieval = hit_resp.json()["retrieval"]
    assert retrieval["matched_count"] >= 1
    top_hit = retrieval["hits"][0]
    assert top_hit["document_id"] == doc_b
    assert top_hit["source_filename"] == "beta_manual.pdf"
    assert top_hit["page_number"] == 2
    assert top_hit["score"] > 0.0

    # Strict document isolation: searching for Alpha terms while filtering to Doc B returns 0 matches
    isolated_resp = client.post(
        "/api/v1/documents/retrieve",
        json={
            "query": "Alpha server licenses",
            "document_ids": [doc_b],
            "top_k": 5,
        },
    )
    assert isolated_resp.status_code == 200
    assert isolated_resp.json()["retrieval"]["matched_count"] == 0
    assert isolated_resp.json()["retrieval"]["corpus_chunks_searched"] == 2

    # Unmatched lexical query returns 0 hits cleanly
    irrelevant_resp = client.post(
        "/api/v1/documents/retrieve",
        json={"query": "xylophone quantum submarine", "document_ids": [doc_a, doc_b]},
    )
    assert irrelevant_resp.status_code == 200
    assert irrelevant_resp.json()["retrieval"]["matched_count"] == 0
