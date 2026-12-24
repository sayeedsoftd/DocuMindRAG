r"""End-to-end verification suite for Stage 3 PDF ingestion, chunking, and management APIs.

Generates real valid, empty, and corrupted PDF bytes using PyMuPDF and executes
against an isolated temporary SQLite DB and temporary upload directory.
"""

import json
import os
from pathlib import Path
import sys
import tempfile

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Isolate DB, uploads, and FAISS indexes in a temp directory
_tmp_dir = tempfile.TemporaryDirectory()
_test_db_path = Path(_tmp_dir.name) / "test_docs.db"
_test_upload_dir = Path(_tmp_dir.name) / "uploads"
_test_faiss_dir = Path(_tmp_dir.name) / "faiss_index"
os.environ["DATABASE_URL"] = f"sqlite:///{_test_db_path.as_posix()}"
os.environ["UPLOAD_DIR"] = str(_test_upload_dir)
os.environ["FAISS_INDEX_DIR"] = str(_test_faiss_dir)

from app.core.config import get_settings

get_settings.cache_clear()

from fastapi.testclient import TestClient
import numpy as np
import pymupdf
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.session import engine, get_db
from app.main import app
from app.models import DocumentChunk
from app.services.embeddings import EmbeddingService
import app.services.vector_store.index_manager as index_manager_mod
from app.services.ingestion import ExtractedPage, chunk_pages, normalize_text


def _fast_encoder(texts: list[str]) -> np.ndarray:
    """Deterministic lightweight encoder for isolated PDF pipeline integration testing."""
    rows = []
    for t in texts:
        low = t.lower()
        rows.append([
            float(low.count("rag") + low.count("vector") + low.count("retrieval")),
            float(low.count("sqlite") + low.count("wal") + low.count("chunk")),
            float(low.count("page") + low.count("pymupdf") + 0.1),
            0.1,
        ])
    return np.asarray(rows, dtype=np.float32)


# Swap shared IndexManager singleton with isolated temp-dir instance + deterministic encoder
index_manager_mod._default_index_manager = index_manager_mod.IndexManager(
    index_root_dir=_test_faiss_dir,
    embedding_service=EmbeddingService(model_name="test-fast-4d", encoder_fn=_fast_encoder),
)


def _make_pdf_bytes(pages: list[str], title: str = "Test Document") -> bytes:
    """Create a real multi-page PDF in memory using PyMuPDF."""
    doc = pymupdf.open()
    doc.set_metadata({"title": title, "author": "RAG Test Suite"})
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_textbox(pymupdf.Rect(50, 50, 545, 780), text, fontsize=11)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _test_normalization_and_chunking() -> None:
    raw = "Intro-\r\nduction   to\tRAG.\x00\n\n\nSecond\u00a0paragraph  here.   \nNext line."
    norm = normalize_text(raw)
    assert "Introduction to RAG." in norm, norm
    assert "Second paragraph here. Next line." in norm, norm
    assert "\x00" not in norm
    assert "\n\n\n" not in norm

    # Sentence-aware + overlap + abbreviation preservation
    long_text = (
        "Dr. Smith studied retrieval systems carefully. "
        "Semantic search encodes passages into dense vectors using transformer encoders. "
        "FAISS indexes those vectors for sub-millisecond similarity lookup at scale. "
        "Chunk overlap ensures boundary context is preserved across adjacent passages. "
        "This design avoids heavy frameworks like LangChain completely and stays transparent."
    )
    pages = [
        ExtractedPage(page_number=1, text=long_text, char_count=len(long_text)),
        ExtractedPage(page_number=2, text="Page two summarizes evaluation metrics.", char_count=39),
    ]
    chunks = chunk_pages(pages, chunk_size=180, chunk_overlap=35)
    assert len(chunks) >= 3, chunks
    assert all(c.char_count <= 180 for c in chunks), [(c.chunk_index, c.char_count) for c in chunks]
    assert chunks[0].page_number == 1
    assert any(2 in c.metadata["source_pages"] for c in chunks)
    # Dr. Smith should not be split right after "Dr."
    assert not any(c.content.endswith("Dr.") for c in chunks)
    print("  [OK] Normalization & custom paragraph/sentence chunker unit checks")


def _register_and_headers(client: TestClient, name: str, email: str) -> dict[str, str]:
    res = client.post(
        "/api/auth/register",
        json={"full_name": name, "email": email, "password": "Password123"},
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def run_tests() -> None:
    _test_normalization_and_chunking()

    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    headers_a = _register_and_headers(client, "Alice Researcher", "alice.pdf@example.com")
    headers_b = _register_and_headers(client, "Bob Colleague", "bob.pdf@example.com")

    # Prepare test PDFs
    multi_page_pdf = _make_pdf_bytes(
        [
            (
                "Retrieval-Augmented Generation combines dense vector search with generative language models.\n\n"
                "Dr. Turing noted that clear modular pipelines improve maintainability and auditability. "
                "We extract text page by page using PyMuPDF and normalize whitespace before chunking."
            ),
            (
                "Page two covers vector indexing strategy.\n\n"
                "Each chunk stores its source page number, character count, token estimate, and overlap metadata "
                "so downstream Gemini answers can cite exact passages reliably."
            ),
        ],
        title="RAG Architecture Spec",
    )
    second_pdf = _make_pdf_bytes(["A concise second document about SQLite WAL mode and integrity."])
    empty_pdf = _make_pdf_bytes([""])
    corrupted_pdf = b"%PDF-1.7\nthis-is-corrupted-binary-garbage-not-a-valid-xref-table"
    fake_pdf = b"This is actually plain text pretending to be a PDF."

    # 1. Mixed batch upload: 2 valid + 1 invalid extension + 1 bad magic bytes + 1 duplicate-in-batch
    upload_res = client.post(
        "/api/documents/upload",
        headers=headers_a,
        data={"chunk_size": "220", "chunk_overlap": "40"},
        files=[
            ("files", ("architecture.pdf", multi_page_pdf, "application/pdf")),
            ("files", ("sqlite_notes.pdf", second_pdf, "application/pdf")),
            ("files", ("architecture_copy.pdf", multi_page_pdf, "application/pdf")),
            ("files", ("notes.txt", b"hello", "text/plain")),
            ("files", ("spoofed.pdf", fake_pdf, "application/pdf")),
        ],
    )
    assert upload_res.status_code == 201, upload_res.text
    u_json = upload_res.json()
    assert len(u_json["uploaded"]) == 2, u_json
    assert len(u_json["duplicates"]) == 1, u_json
    assert len(u_json["rejected"]) == 2, u_json

    arch_id = u_json["uploaded"][0]["id"]
    notes_id = u_json["uploaded"][1]["id"]
    print("  [OK] Mixed multi-file upload (valid + duplicate + invalid ext + spoofed signature)")

    # 2. Check status endpoint reports indexed with pages & chunks (extracted + embedded + FAISS!)
    st = client.get(f"/api/documents/{arch_id}/status", headers=headers_a)
    assert st.status_code == 200, st.text
    st_json = st.json()
    assert st_json["status"] == "indexed", st_json
    assert st_json["page_count"] == 2
    assert st_json["chunk_count"] >= 2

    # 3. Check document details & paginated chunk metadata
    detail = client.get(
        f"/api/documents/{arch_id}?chunk_offset=0&chunk_limit=10", headers=headers_a
    )
    assert detail.status_code == 200, detail.text
    d_json = detail.json()
    assert d_json["metadata"]["title"] == "RAG Architecture Spec"
    assert d_json["metadata"]["chunk_size"] == 220
    assert d_json["metadata"]["chunk_overlap"] == 40
    assert len(d_json["chunks"]) == d_json["chunk_count"]
    chunk_pages = [c["page_number"] for c in d_json["chunks"]]
    assert 1 in chunk_pages and 2 in chunk_pages, chunk_pages
    first_meta = json.loads(d_json["chunks"][0]["metadata_json"])
    assert "source_pages" in first_meta and first_meta["strategy"] == "paragraph_sentence_overlap"
    print("  [OK] PyMuPDF extraction, status tracking, metadata & paginated chunks verified")

    # 4. Duplicate re-upload for same user returns 409 Conflict
    dup_res = client.post(
        "/api/documents/upload",
        headers=headers_a,
        files=[("files", ("architecture_again.pdf", multi_page_pdf, "application/pdf"))],
    )
    assert dup_res.status_code == 409, dup_res.text
    assert dup_res.json()["duplicates"][0]["existing_document_id"] == arch_id

    # 5. Same PDF uploaded by User B is allowed (per-user isolation!)
    bob_upload = client.post(
        "/api/documents/upload",
        headers=headers_b,
        files=[("files", ("bobs_copy.pdf", multi_page_pdf, "application/pdf"))],
    )
    assert bob_upload.status_code == 201, bob_upload.text
    print("  [OK] Per-user duplicate detection verified")

    # 6. Empty PDF and Corrupted PDF handled gracefully with status="failed"
    fail_upload = client.post(
        "/api/documents/upload",
        headers=headers_a,
        files=[
            ("files", ("blank.pdf", empty_pdf, "application/pdf")),
            ("files", ("corrupted.pdf", corrupted_pdf, "application/pdf")),
        ],
    )
    assert fail_upload.status_code == 201, fail_upload.text
    empty_id = fail_upload.json()["uploaded"][0]["id"]
    corrupt_id = fail_upload.json()["uploaded"][1]["id"]

    empty_st = client.get(f"/api/documents/{empty_id}/status", headers=headers_a).json()
    corrupt_st = client.get(f"/api/documents/{corrupt_id}/status", headers=headers_a).json()
    assert empty_st["status"] == "failed" and "extractable text" in empty_st["error_message"].lower()
    assert corrupt_st["status"] == "failed" and "corrupted" in corrupt_st["error_message"].lower()
    print("  [OK] Empty & corrupted PDFs gracefully marked failed with diagnostics")

    # 7. Search, status filter, and aggregate stats
    search_res = client.get("/api/documents?search=sqlite", headers=headers_a).json()
    assert len(search_res) == 1 and search_res[0]["id"] == notes_id

    failed_res = client.get("/api/documents?status=failed", headers=headers_a).json()
    assert len(failed_res) == 2

    stats = client.get("/api/documents/stats", headers=headers_a).json()
    assert stats["total_documents"] == 4
    assert stats["indexed_documents"] == 2
    assert stats["failed_documents"] == 2
    assert stats["total_pages"] == 3
    assert stats["total_chunks"] >= 3
    print("  [OK] Search, status filters & aggregate statistics verified")

    # 8. Strict user ownership isolation
    assert client.get(f"/api/documents/{arch_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/documents/{arch_id}/status", headers=headers_b).status_code == 404
    assert client.delete(f"/api/documents/{arch_id}", headers=headers_b).status_code == 404
    print("  [OK] Cross-user ownership isolation verified")

    # 9. Delete document removes DB row, cascades chunks, and deletes PDF from disk
    stored_rel = d_json["user_id"] + "/" + d_json["filename"]
    stored_abs = _test_upload_dir / stored_rel
    assert stored_abs.exists(), f"Expected stored file at {stored_abs}"

    del_res = client.delete(f"/api/documents/{arch_id}", headers=headers_a)
    assert del_res.status_code == 200, del_res.text
    assert not stored_abs.exists(), "Stored PDF should be deleted from disk"
    assert client.get(f"/api/documents/{arch_id}", headers=headers_a).status_code == 404

    with TestSession() as db:
        remaining_chunks = db.execute(
            select(DocumentChunk).where(DocumentChunk.document_id == arch_id)
        ).scalars().all()
        assert remaining_chunks == [], "Chunks must cascade delete"
    print("  [OK] Delete removes DB record, cascades chunks & removes stored PDF file")

    # 10. Unauthenticated access rejected
    assert client.get("/api/documents").status_code == 401
    assert client.get("/api/documents/stats").status_code == 401

    app.dependency_overrides.clear()
    engine.dispose()
    _tmp_dir.cleanup()
    print("ALL STAGE 3 PDF INGESTION, CHUNKING & MANAGEMENT TESTS PASSED!")


if __name__ == "__main__":
    run_tests()
