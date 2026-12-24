r"""End-to-end verification suite for Stage 5 manual RAG pipeline & POST /api/rag/query.

Tests relevant queries, irrelevant/missing context, deduplication, metadata/document filtering,
context budget limits, source attribution, user isolation, and Gemini error/retry/timeout handling.
"""

import asyncio
import os
from pathlib import Path
import sys
import tempfile

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

_tmp_dir = tempfile.TemporaryDirectory()
_test_db_path = Path(_tmp_dir.name) / "test_rag.db"
_test_index_dir = Path(_tmp_dir.name) / "faiss_index"
os.environ["DATABASE_URL"] = f"sqlite:///{_test_db_path.as_posix()}"
os.environ["FAISS_INDEX_DIR"] = str(_test_index_dir)

from app.core.config import get_settings

get_settings.cache_clear()

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.session import engine, get_db
from app.main import app
from app.models import Document, DocumentChunk, DocumentStatus, User
from app.services.embeddings import EmbeddingService
from app.services.llm import (
    GeminiClient,
    GeminiConfigError,
    GeminiGenerationError,
    GeminiRateLimitError,
    GeminiResponse,
    GeminiTimeoutError,
)
import app.services.rag.pipeline as rag_pipeline_mod
from app.services.rag import (
    INSUFFICIENT_CONTEXT_ANSWER,
    RAGPipeline,
    RAGRetriever,
    RetrievedChunk,
    build_rag_context,
    deduplicate_and_rank_hits,
)
from app.services.vector_store import IndexManager, SearchResult


def _topic_encoder(texts: list[str]) -> np.ndarray:
    """Deterministic semantic encoder: [rag/faiss, sqlite/db, quantum/physics]."""
    groups = [
        ("rag", "faiss", "vector", "embedding", "citation", "chunk", "retrieval"),
        ("sqlite", "database", "wal", "alembic", "migration", "table", "acid"),
        ("quantum", "entanglement", "qubit", "superposition", "photon"),
    ]
    rows = []
    for t in texts:
        low = t.lower()
        vec = [float(sum(low.count(k) for k in g)) for g in groups]
        if sum(vec) == 0:
            vec = [0.0, 0.0, 0.0]
        rows.append(vec)
    return np.asarray(rows, dtype=np.float32)


def _test_sdk_import() -> None:
    from google import genai
    from google.genai import types

    assert hasattr(genai, "Client")
    assert hasattr(types, "GenerateContentConfig")
    print("  [OK] Official google-genai SDK imports cleanly")


def _test_context_builder_and_dedup() -> None:
    hits = [
        SearchResult(0.91, 1, "u", "d1", "c1", 1, "FAISS enables exact cosine similarity search."),
        SearchResult(0.89, 2, "u", "d1", "c1", 1, "FAISS enables exact cosine similarity search."),  # dup ID
        SearchResult(0.85, 3, "u", "d2", "c2", 2, "  faiss enables   exact cosine similarity search. "),  # dup text
        SearchResult(0.80, 4, "u", "d2", "c3", 3, "SQLite uses WAL mode for concurrent reads and durability."),
    ]
    deduped = deduplicate_and_rank_hits(hits)
    assert [h.chunk_id for h in deduped] == ["c1", "c3"], deduped

    chunks = [
        RetrievedChunk(0.91, 1, "u", "d1", "rag.pdf", "c1", 0, 1, 1, 1, "FAISS vector search with citations. " * 10),
        RetrievedChunk(0.85, 2, "u", "d1", "rag.pdf", "c2", 1, 2, 2, 2, "FAISS vector search with citations."),  # subsumed
        RetrievedChunk(0.70, 3, "u", "d2", "db.pdf", "c3", 0, 4, 4, 4, "SQLite WAL mode details. " * 20),
    ]
    built = build_rag_context(chunks, max_context_chars=520)
    assert built.total_chars <= 520, built.total_chars
    assert built.dropped_redundant == 1
    assert built.dropped_for_budget >= 1
    assert len(built.sources) == 1 and built.sources[0].document_name == "rag.pdf"
    assert "[Source 1]" in built.formatted_context
    print("  [OK] Deduplication, ranking, redundancy drop & context budget verified")


def _test_gemini_retries_timeout_and_errors() -> None:
    async def _run():
        # 1. Missing API key fails fast with GeminiConfigError
        no_key_client = GeminiClient(api_key="", max_retries=1)
        try:
            await no_key_client.generate(system_prompt="sys", user_prompt="hi")
            raise AssertionError("Expected GeminiConfigError")
        except GeminiConfigError:
            pass

        # 2. Transient 503 recovers cleanly on attempt 2
        attempts = {"count": 0}

        async def flaky_503(_sys, _usr, model):
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise RuntimeError("503 UNAVAILABLE temporary glitch")
            return GeminiResponse(text="Recovered answer.", model=model, token_usage={"total_tokens": 42})

        retry_client = GeminiClient(api_key="x", max_retries=3, timeout_seconds=5.0, generate_fn=flaky_503)
        res = await retry_client.generate(system_prompt="sys", user_prompt="hi")
        assert res.text == "Recovered answer." and attempts["count"] == 2

        # 3. Rate limit (429) retries then raises GeminiRateLimitError
        async def always_429(_sys, _usr, _model):
            raise RuntimeError("429 RESOURCE_EXHAUSTED quota exceeded")

        rl_client = GeminiClient(api_key="x", max_retries=2, timeout_seconds=5.0, generate_fn=always_429)
        try:
            await rl_client.generate(system_prompt="sys", user_prompt="hi")
            raise AssertionError("Expected GeminiRateLimitError")
        except GeminiRateLimitError:
            pass

        # 4. Timeout raises GeminiTimeoutError
        async def slow_call(_sys, _usr, _model):
            await asyncio.sleep(2.0)
            return GeminiResponse(text="Too late", model=_model)

        to_client = GeminiClient(api_key="x", max_retries=1, timeout_seconds=0.1, generate_fn=slow_call)
        try:
            await to_client.generate(system_prompt="sys", user_prompt="hi")
            raise AssertionError("Expected GeminiTimeoutError")
        except GeminiTimeoutError:
            pass

    asyncio.run(_run())
    print("  [OK] Gemini config guard, transient retry, 429 rate-limit & timeout handling")


def _test_full_api_rag_flow() -> None:
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    embed_svc = EmbeddingService(model_name="test-rag-3d", encoder_fn=_topic_encoder)
    index_mgr = IndexManager(index_root_dir=_test_index_dir, embedding_service=embed_svc)
    retriever = RAGRetriever(index_manager=index_mgr)

    captured_prompts: list[tuple[str, str]] = []
    call_counter = {"count": 0}

    async def fake_gemini(system_prompt: str, user_prompt: str, model: str) -> GeminiResponse:
        call_counter["count"] += 1
        captured_prompts.append((system_prompt, user_prompt))
        return GeminiResponse(
            text="FAISS performs fast similarity retrieval with page citations [Source 1: rag_spec.pdf, p. 2].",
            model=model,
            token_usage={"prompt_tokens": 110, "completion_tokens": 24, "total_tokens": 134},
        )

    fake_client = GeminiClient(
        api_key="test-injected-fn",
        model="gemini-2.0-flash",
        generate_fn=fake_gemini,
    )
    rag_pipeline_mod._default_pipeline = RAGPipeline(
        retriever=retriever,
        gemini_client=fake_client,
    )

    client = TestClient(app)

    # Register Alice & Bob
    reg_a = client.post(
        "/api/auth/register",
        json={"full_name": "Alice RAG", "email": "alice.rag@example.com", "password": "Password123"},
    )
    reg_b = client.post(
        "/api/auth/register",
        json={"full_name": "Bob RAG", "email": "bob.rag@example.com", "password": "Password123"},
    )
    assert reg_a.status_code == 201 and reg_b.status_code == 201
    headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}
    alice_id = reg_a.json()["user"]["id"]
    bob_id = reg_b.json()["user"]["id"]

    # Seed & index documents
    with TestSession() as db:
        doc_a1 = Document(
            user_id=alice_id, filename="a1.pdf", original_filename="rag_spec.pdf",
            file_path=f"{alice_id}/a1.pdf", mime_type="application/pdf",
            file_size_bytes=2048, file_hash="a" * 64, status=DocumentStatus.PROCESSED.value,
            page_count=3, chunk_count=2,
        )
        doc_a2 = Document(
            user_id=alice_id, filename="a2.pdf", original_filename="sqlite_handbook.pdf",
            file_path=f"{alice_id}/a2.pdf", mime_type="application/pdf",
            file_size_bytes=1024, file_hash="b" * 64, status=DocumentStatus.PROCESSED.value,
            page_count=1, chunk_count=1,
        )
        doc_b1 = Document(
            user_id=bob_id, filename="b1.pdf", original_filename="bob_quantum.pdf",
            file_path=f"{bob_id}/b1.pdf", mime_type="application/pdf",
            file_size_bytes=1024, file_hash="c" * 64, status=DocumentStatus.PROCESSED.value,
            page_count=1, chunk_count=1,
        )
        db.add_all([doc_a1, doc_a2, doc_b1])
        db.flush()

        db.add_all([
            DocumentChunk(
                document_id=doc_a1.id, chunk_index=0, page_number=2,
                content="FAISS vector retrieval finds relevant chunks for grounded RAG citation answers.",
                char_count=79, token_count=11,
            ),
            DocumentChunk(
                document_id=doc_a1.id, chunk_index=1, page_number=3,
                content="Embedding normalization converts inner product into exact cosine similarity.",
                char_count=76, token_count=10,
            ),
            DocumentChunk(
                document_id=doc_a2.id, chunk_index=0, page_number=1,
                content="SQLite database WAL mode supports reliable ACID migrations with Alembic.",
                char_count=72, token_count=10,
            ),
            DocumentChunk(
                document_id=doc_b1.id, chunk_index=0, page_number=1,
                content="Quantum entanglement links qubit superposition across photon pairs.",
                char_count=67, token_count=8,
            ),
        ])
        db.commit()
        doc_a1_id, doc_a2_id = doc_a1.id, doc_a2.id
        index_mgr.index_document(db, doc_a1.id)
        index_mgr.index_document(db, doc_a2.id)
        index_mgr.index_document(db, doc_b1.id)

    # 1. Auth & question validation
    assert client.post("/api/rag/query", json={"question": "test?"}).status_code == 401
    assert client.post("/api/rag/query", headers=headers_a, json={"question": " "}).status_code == 422

    # 2. Relevant question returns grounded answer, document names, page numbers & scores
    res = client.post(
        "/api/rag/query",
        headers=headers_a,
        json={"question": "How does FAISS retrieval produce grounded RAG citations?", "top_k": 3},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["sufficient_context"] is True
    assert "rag_spec.pdf" in body["answer"]
    assert body["retrieval_count"] >= 1
    assert body["sources"][0]["document_name"] == "rag_spec.pdf"
    assert body["sources"][0]["page_number"] in (2, 3)
    assert {s["page_number"] for s in body["sources"]} >= {2, 3}
    assert body["sources"][0]["similarity_score"] > 0.5
    assert body["token_usage"]["total_tokens"] == 134
    assert "<retrieved_context>" in captured_prompts[-1][1]
    assert "Never mix general knowledge" in captured_prompts[-1][0]
    print("  [OK] POST /api/rag/query relevant grounded answer + source attribution")

    # 3. Metadata page filter + document filter
    filtered = client.post(
        "/api/rag/query",
        headers=headers_a,
        json={
            "question": "Explain RAG vector embedding.",
            "document_ids": [doc_a1_id],
            "metadata_filters": {"page_numbers": [3]},
        },
    )
    assert filtered.status_code == 200, filtered.text
    f_sources = filtered.json()["sources"]
    assert len(f_sources) == 1 and f_sources[0]["page_number"] == 3

    # 4. Irrelevant question (and Bob's quantum doc!) returns insufficient context w/ 0 Gemini calls
    prev_calls = call_counter["count"]
    irrelevant = client.post(
        "/api/rag/query",
        headers=headers_a,
        json={"question": "How does quantum qubit entanglement work?", "similarity_threshold": 0.4},
    )
    assert irrelevant.status_code == 200, irrelevant.text
    irr_body = irrelevant.json()
    assert irr_body["sufficient_context"] is False
    assert irr_body["sources"] == []
    assert irr_body["answer"] == INSUFFICIENT_CONTEXT_ANSWER
    assert call_counter["count"] == prev_calls, "Gemini must NOT be called when no context matches"
    print("  [OK] Irrelevant/missing context & cross-user isolation skip LLM cleanly")

    # 5. API error HTTP status mapping (503 unconfigured, 429 rate limit, 502 error)
    async def fail_cfg(_s, _u, _m):
        raise GeminiConfigError("GEMINI_API_KEY missing.")

    rag_pipeline_mod._default_pipeline = RAGPipeline(
        retriever=retriever, gemini_client=GeminiClient(api_key="x", max_retries=1, generate_fn=fail_cfg)
    )
    r503 = client.post("/api/rag/query", headers=headers_a, json={"question": "FAISS vector search?"})
    assert r503.status_code == 503 and r503.json()["error"]["code"] == "GEMINI_NOT_CONFIGURED"

    async def fail_rl(_s, _u, _m):
        raise GeminiRateLimitError("Rate limited.")

    rag_pipeline_mod._default_pipeline = RAGPipeline(
        retriever=retriever, gemini_client=GeminiClient(api_key="x", max_retries=1, generate_fn=fail_rl)
    )
    r429 = client.post("/api/rag/query", headers=headers_a, json={"question": "FAISS vector search?"})
    assert r429.status_code == 429 and r429.json()["error"]["code"] == "GEMINI_RATE_LIMITED"

    async def fail_gen(_s, _u, _m):
        raise GeminiGenerationError("Upstream failure.")

    rag_pipeline_mod._default_pipeline = RAGPipeline(
        retriever=retriever, gemini_client=GeminiClient(api_key="x", max_retries=1, generate_fn=fail_gen)
    )
    r502 = client.post("/api/rag/query", headers=headers_a, json={"question": "FAISS vector search?"})
    assert r502.status_code == 502 and r502.json()["error"]["code"] == "GEMINI_ERROR"

    # Canonical /api/v1/rag/query alias also registered
    assert client.post("/api/v1/rag/query", headers=headers_a, json={"question": " "}).status_code == 422
    print("  [OK] HTTP error envelope mapping (503 / 429 / 502) & /api/v1/rag/query verified")

    app.dependency_overrides.clear()
    engine.dispose()
    _tmp_dir.cleanup()


def main() -> None:
    _test_sdk_import()
    _test_context_builder_and_dedup()
    _test_gemini_retries_timeout_and_errors()
    _test_full_api_rag_flow()
    print("ALL STAGE 5 RAG PIPELINE & GEMINI INTEGRATION TESTS PASSED!")


if __name__ == "__main__":
    main()
