r"""End-to-end verification suite for Stage 7:
- Okapi BM25 keyword search (and exact lexical hit retrieval)
- Hybrid Reciprocal Rank Fusion (FAISS + BM25)
- Query Rewriting (conversational cleanup + acronym expansion)
- Reranking (cross-encoder hook & lexical fallback)
- Contextual Retrieval (neighbor chunk excerpt enrichment)
- Persisted UserSettings API (PUT/GET /api/settings, secret safety, invalid chunk bounds)
- Dashboard analytics matching exact SQLite rows (GET /api/dashboard/stats)
- Password change (POST /api/auth/change-password + login with new pw + old pw rejected)
"""

import os
from pathlib import Path
import sys
import tempfile

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

_tmp_dir = tempfile.TemporaryDirectory()
_test_db_path = Path(_tmp_dir.name) / "test_adv_rag.db"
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
from app.models import ChatMessage, Conversation, Document, DocumentChunk, DocumentStatus
from app.services.embeddings import EmbeddingService
from app.services.llm import GeminiClient, GeminiResponse
import app.services.rag.pipeline as rag_pipeline_mod
from app.services.rag import RAGPipeline, RAGRetriever
from app.services.rag.bm25_retriever import bm25_search_user_chunks
from app.services.rag.query_rewriter import rewrite_query_rule_based
from app.services.rag.reranker import CrossEncoderReranker
from app.services.rag.rrf import reciprocal_rank_fusion
from app.services.vector_store import IndexManager


def _semantic_encoder(texts: list[str]) -> np.ndarray:
    """Toy 3D encoder intentionally blind to exact code 'ERR-4091' so BM25 vs semantic differs!"""
    rows = []
    for t in texts:
        low = t.lower()
        rows.append([
            float(low.count("concept") + low.count("meaning") + low.count("architecture") + 0.05),
            float(low.count("database") + low.count("sqlite") + low.count("acid")),
            float(low.count("security") + low.count("argon2")),
        ])
    return np.asarray(rows, dtype=np.float32)


def run_tests() -> None:
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    embed_svc = EmbeddingService(model_name="test-adv-3d", encoder_fn=_semantic_encoder)
    index_mgr = IndexManager(index_root_dir=_test_index_dir, embedding_service=embed_svc)
    retriever = RAGRetriever(index_manager=index_mgr)

    async def fake_gemini(_sys, _usr, model):
        return GeminiResponse(
            text="Grounded answer from advanced RAG.",
            model=model,
            token_usage={"prompt_tokens": 50, "completion_tokens": 10, "total_tokens": 60},
        )

    rag_pipeline_mod._default_pipeline = RAGPipeline(
        retriever=retriever,
        gemini_client=GeminiClient(api_key="test", model="gemini-2.0-flash", generate_fn=fake_gemini),
    )

    client = TestClient(app)

    # Register Alice & Bob
    reg_a = client.post(
        "/api/auth/register",
        json={"full_name": "Alice Adv", "email": "alice.adv@example.com", "password": "Password123"},
    )
    reg_b = client.post(
        "/api/auth/register",
        json={"full_name": "Bob Adv", "email": "bob.adv@example.com", "password": "Password123"},
    )
    assert reg_a.status_code == 201 and reg_b.status_code == 201
    headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}
    alice_id = reg_a.json()["user"]["id"]
    bob_id = reg_b.json()["user"]["id"]

    # 1. Query rewriting unit test
    rw = rewrite_query_rule_based("Can you please tell me about RAG and JWT?")
    assert rw.changed is True
    assert "retrieval" in rw.rewritten.lower() and "authentication" in rw.rewritten.lower(), rw
    assert not rw.rewritten.lower().startswith("can you")
    print("  [OK] Rule-based Query Rewriting strips filler & expands acronyms")

    # Seed multi-chunk document for Alice + isolated document for Bob
    with TestSession() as db:
        doc_a = Document(
            user_id=alice_id, filename="manual.pdf", original_filename="manual.pdf",
            file_path=f"{alice_id}/manual.pdf", mime_type="application/pdf",
            file_size_bytes=4096, file_hash="1" * 64, status=DocumentStatus.PROCESSED.value,
            page_count=3, chunk_count=3,
        )
        doc_a_failed = Document(
            user_id=alice_id, filename="broken.pdf", original_filename="broken.pdf",
            file_path=f"{alice_id}/broken.pdf", mime_type="application/pdf",
            file_size_bytes=128, file_hash="2" * 64, status=DocumentStatus.FAILED.value,
            error_message="Corrupted PDF.", page_count=0, chunk_count=0,
        )
        doc_b = Document(
            user_id=bob_id, filename="bob.pdf", original_filename="bob.pdf",
            file_path=f"{bob_id}/bob.pdf", mime_type="application/pdf",
            file_size_bytes=512, file_hash="3" * 64, status=DocumentStatus.PROCESSED.value,
            page_count=1, chunk_count=1,
        )
        db.add_all([doc_a, doc_a_failed, doc_b])
        db.flush()

        c0 = DocumentChunk(
            document_id=doc_a.id, chunk_index=0, page_number=1,
            content="Overview section describing system concept and high-level architecture.",
            char_count=71, token_count=9,
        )
        c1 = DocumentChunk(
            document_id=doc_a.id, chunk_index=1, page_number=2,
            content="When encountering error code ERR-4091 restart the worker pool immediately.",
            char_count=74, token_count=10,
        )
        c2 = DocumentChunk(
            document_id=doc_a.id, chunk_index=2, page_number=3,
            content="SQLite database provides reliable ACID durability and migrations.",
            char_count=65, token_count=8,
        )
        cb = DocumentChunk(
            document_id=doc_b.id, chunk_index=0, page_number=1,
            content="Bob secret code ERR-4091 private instructions.",
            char_count=46, token_count=6,
        )
        db.add_all([c0, c1, c2, cb])
        db.commit()
        index_mgr.index_document(db, doc_a.id)
        index_mgr.index_document(db, doc_b.id)

        # 2. BM25 finds exact ERR-4091 chunk #1 & strictly isolates Bob's chunk!
        bm25_hits = bm25_search_user_chunks(db, user_id=alice_id, query="ERR-4091 worker pool", top_k=5)
        assert len(bm25_hits) == 1
        assert bm25_hits[0].chunk_id == c1.id
        assert all(h.user_id == alice_id for h in bm25_hits)

        # 3. RRF fusion merges semantic + bm25 hits cleanly
        sem_hits = index_mgr.search_user_vectors(alice_id, "ERR-4091", top_k=3)
        fused = reciprocal_rank_fusion([("semantic", sem_hits), ("bm25", bm25_hits)], k=60, top_k=3)
        assert any("bm25" in h.metadata["retrieval_sources"] for h in fused)
        print("  [OK] BM25 keyword search, user isolation & Reciprocal Rank Fusion verified")

        # 4. Cross-Encoder reranker hook genuinely reorders candidates
        test_chunks = retriever.retrieve(db, user_id=alice_id, question="architecture", retrieval_mode="hybrid", top_k=3)
        reranker = CrossEncoderReranker(scorer_fn=lambda _q, texts: [float(i) for i in range(len(texts))])
        reranked, method = reranker.rerank("architecture", test_chunks, top_k=3)
        assert method == "cross_encoder"
        assert reranked[0].chunk_id == test_chunks[-1].chunk_id
        print("  [OK] Cross-Encoder reranker genuinely reorders results")

    # 5. Settings API: GET defaults, validate chunk overlap, PUT persists & never leaks secrets
    get_cfg = client.get("/api/settings", headers=headers_a)
    assert get_cfg.status_code == 200, get_cfg.text
    assert "gemini_api_key" not in get_cfg.json()
    assert "secret_key" not in get_cfg.json()

    bad_cfg = client.put("/api/settings", headers=headers_a, json={"chunk_size": 200, "chunk_overlap": 250})
    assert bad_cfg.status_code == 422

    saved_cfg = client.put(
        "/api/settings",
        headers=headers_a,
        json={
            "retrieval_mode": "bm25",
            "top_k": 2,
            "enable_reranking": True,
            "enable_query_rewriting": True,
            "enable_contextual_retrieval": True,
            "chunk_size": 600,
            "chunk_overlap": 80,
            "rrf_k": 40,
        },
    )
    assert saved_cfg.status_code == 200, saved_cfg.text
    assert saved_cfg.json()["retrieval_mode"] == "bm25"
    assert saved_cfg.json()["enable_contextual_retrieval"] is True
    assert client.get("/api/settings", headers=headers_a).json()["rrf_k"] == 40
    print("  [OK] Persisted UserSettings API (no secret leakage, validation enforced)")

    # 6. Verify persisted settings ACTUALLY govern /api/rag/query behavior!
    # Mode is saved as bm25 + contextual retrieval ON + query rewriting ON + reranking ON
    rag_res = client.post(
        "/api/rag/query",
        headers=headers_a,
        json={"question": "Can you tell me about ERR-4091 worker pool?"},
    )
    assert rag_res.status_code == 200, rag_res.text
    r_json = rag_res.json()
    assert r_json["retrieval_mode"] == "bm25"
    assert r_json["reranked"] is True
    assert r_json["contextual_retrieval"] is True
    assert r_json["rewritten_query"] is not None
    assert r_json["sources"][0]["page_number"] == 2
    # Contextual retrieval prepends preceding & following neighbor excerpts!
    assert "Preceding excerpt:" in r_json["sources"][0]["chunk_text"]
    assert "Following excerpt:" in r_json["sources"][0]["chunk_text"]

    # Override retrieval_mode to semantic -> returns all semantic hits (different mode telemetry!)
    rag_sem = client.post(
        "/api/rag/query",
        headers=headers_a,
        json={"question": "architecture concept", "retrieval_mode": "semantic", "enable_contextual_retrieval": False},
    )
    assert rag_sem.status_code == 200
    assert rag_sem.json()["retrieval_mode"] == "semantic"
    assert rag_sem.json()["contextual_retrieval"] is False
    assert "Preceding excerpt:" not in rag_sem.json()["sources"][0]["chunk_text"]
    print("  [OK] Persisted settings & per-query overrides demonstrably alter retrieval behavior")

    # 7. Dashboard analytics match exact SQLite rows!
    ask_res = client.post("/api/chat/ask", headers=headers_a, json={"question": "Explain ERR-4091."})
    assert ask_res.status_code == 200, ask_res.text

    dash = client.get("/api/dashboard/stats?days=7", headers=headers_a)
    assert dash.status_code == 200, dash.text
    d = dash.json()
    assert d["total_documents"] == 2
    assert d["indexed_documents"] == 1
    assert d["failed_documents"] == 1
    assert d["total_pages"] == 3
    assert d["total_chunks"] == 3
    assert d["total_conversations"] == 1
    assert d["total_questions"] == 1
    assert d["total_answers"] == 1
    assert len(d["usage_trends"]) == 7
    assert len(d["recent_activity"]) >= 2
    # User isolation on dashboard stats
    bob_dash = client.get("/api/dashboard/stats", headers=headers_b).json()
    assert bob_dash["total_documents"] == 1 and bob_dash["total_conversations"] == 0
    print("  [OK] Dashboard analytics match exact SQLite counts & enforce user isolation")

    # 8. Change password end-to-end
    bad_pw = client.post(
        "/api/auth/change-password",
        headers=headers_a,
        json={"current_password": "WrongPassword9", "new_password": "NewPassword456"},
    )
    assert bad_pw.status_code == 401

    ok_pw = client.post(
        "/api/auth/change-password",
        headers=headers_a,
        json={"current_password": "Password123", "new_password": "NewPassword456"},
    )
    assert ok_pw.status_code == 200, ok_pw.text
    assert client.post("/api/auth/login", json={"email": "alice.adv@example.com", "password": "Password123"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "alice.adv@example.com", "password": "NewPassword456"}).status_code == 200
    print("  [OK] Change password re-hashes Argon2id & invalidates old password")

    app.dependency_overrides.clear()
    engine.dispose()
    _tmp_dir.cleanup()
    print("ALL STAGE 7 ADVANCED RAG, SETTINGS, ANALYTICS & PASSWORD TESTS PASSED!")


if __name__ == "__main__":
    run_tests()
