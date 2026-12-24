r"""End-to-end verification suite for Stage 6 Chat & Conversation Management APIs.

Tests:
- POST /api/chat/ask (auto-creates conversation, persists user & assistant messages + sources)
- Follow-up question appends to existing conversation
- GET /api/chat/conversations (listing, message counts, preview, search)
- GET /api/chat/conversations/{id} (loads persisted ordered messages & parsed sources)
- PATCH /api/chat/conversations/{id} (rename & scope update)
- DELETE /api/chat/conversations/{id} (cascades ChatMessage rows)
- Strict cross-user isolation (404 on foreign conversations)
- Validation & error handling (401 unauth, 422 empty question, 429 rate limit)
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
_test_db_path = Path(_tmp_dir.name) / "test_chat.db"
_test_index_dir = Path(_tmp_dir.name) / "faiss_index"
os.environ["DATABASE_URL"] = f"sqlite:///{_test_db_path.as_posix()}"
os.environ["FAISS_INDEX_DIR"] = str(_test_index_dir)

from app.core.config import get_settings

get_settings.cache_clear()

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.session import engine, get_db
from app.main import app
from app.models import ChatMessage, Document, DocumentChunk, DocumentStatus
from app.services.embeddings import EmbeddingService
from app.services.llm import GeminiClient, GeminiRateLimitError, GeminiResponse
import app.services.rag.pipeline as rag_pipeline_mod
from app.services.rag import RAGPipeline, RAGRetriever
from app.services.vector_store import IndexManager


def _encoder(texts: list[str]) -> np.ndarray:
    rows = []
    for t in texts:
        low = t.lower()
        rows.append([
            float(low.count("rag") + low.count("faiss") + low.count("vector") + low.count("pdf") + 0.1),
            float(low.count("python") + low.count("fastapi") + 0.1),
            float(low.count("quantum") + low.count("photon")),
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

    embed_svc = EmbeddingService(model_name="test-chat-3d", encoder_fn=_encoder)
    index_mgr = IndexManager(index_root_dir=_test_index_dir, embedding_service=embed_svc)
    retriever = RAGRetriever(index_manager=index_mgr)

    async def fake_gemini(_sys, _usr, model):
        return GeminiResponse(
            text="## Summary\n\nFastAPI serves the **RAG pipeline** using FAISS [Source 1: platform.pdf, p. 1].",
            model=model,
            token_usage={"prompt_tokens": 80, "completion_tokens": 20, "total_tokens": 100},
        )

    rag_pipeline_mod._default_pipeline = RAGPipeline(
        retriever=retriever,
        gemini_client=GeminiClient(api_key="test", model="gemini-2.0-flash", generate_fn=fake_gemini),
    )

    client = TestClient(app)
    reg_a = client.post(
        "/api/auth/register",
        json={"full_name": "Alice Chat", "email": "alice.chat@example.com", "password": "Password123"},
    )
    reg_b = client.post(
        "/api/auth/register",
        json={"full_name": "Bob Chat", "email": "bob.chat@example.com", "password": "Password123"},
    )
    headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}
    alice_id = reg_a.json()["user"]["id"]

    # Seed & index a PDF document for Alice
    with TestSession() as db:
        doc = Document(
            user_id=alice_id, filename="p.pdf", original_filename="platform.pdf",
            file_path=f"{alice_id}/p.pdf", mime_type="application/pdf",
            file_size_bytes=512, file_hash="f" * 64, status=DocumentStatus.PROCESSED.value,
            page_count=2, chunk_count=1,
        )
        db.add(doc)
        db.flush()
        db.add(DocumentChunk(
            document_id=doc.id, chunk_index=0, page_number=1,
            content="FastAPI hosts the custom RAG PDF vector pipeline powered by FAISS.",
            char_count=66, token_count=10,
        ))
        db.commit()
        index_mgr.index_document(db, doc.id)

    # 1. Auth & empty validation
    assert client.post("/api/chat/ask", json={"question": "hi"}).status_code == 401
    assert client.post("/api/chat/ask", headers=headers_a, json={"question": "   "}).status_code == 422

    # 2. First turn auto-creates conversation & persists user + assistant messages + citations
    ask1 = client.post(
        "/api/chat/ask",
        headers=headers_a,
        json={"question": "How does FastAPI serve the RAG PDF vector pipeline?", "top_k": 3},
    )
    assert ask1.status_code == 200, ask1.text
    a1 = ask1.json()
    conv_id = a1["conversation"]["id"]
    assert a1["sufficient_context"] is True
    assert a1["conversation"]["message_count"] == 2
    assert a1["sources"][0]["document_name"] == "platform.pdf"
    assert a1["sources"][0]["page_number"] == 1
    assert a1["assistant_message"]["token_usage"]["total_tokens"] == 100
    assert len(a1["assistant_message"]["sources"]) == 1

    # 3. Follow-up turn appends to same conversation
    ask2 = client.post(
        "/api/chat/ask",
        headers=headers_a,
        json={"conversation_id": conv_id, "question": "Tell me more about FAISS vectors."},
    )
    assert ask2.status_code == 200, ask2.text
    assert ask2.json()["conversation"]["id"] == conv_id
    assert ask2.json()["conversation"]["message_count"] == 4

    # 4. List & search conversations
    listed = client.get("/api/chat/conversations", headers=headers_a).json()
    assert len(listed) == 1 and listed[0]["message_count"] == 4
    assert listed[0]["last_message_preview"] is not None
    assert len(client.get("/api/chat/conversations?search=FastAPI", headers=headers_a).json()) == 1
    assert client.get("/api/chat/conversations?search=nonexistent", headers=headers_a).json() == []

    # 5. Get conversation detail with ordered message history & parsed sources
    detail = client.get(f"/api/chat/conversations/{conv_id}", headers=headers_a).json()
    assert len(detail["messages"]) == 4
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant", "user", "assistant"]
    assert detail["messages"][1]["sources"][0]["document_name"] == "platform.pdf"

    # 6. Rename conversation via PATCH
    renamed = client.patch(
        f"/api/chat/conversations/{conv_id}",
        headers=headers_a,
        json={"title": "RAG Architecture Q&A"},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["title"] == "RAG Architecture Q&A"

    # 7. User B cannot view, ask into, rename, or delete Alice's conversation
    assert client.get("/api/chat/conversations", headers=headers_b).json() == []
    assert client.get(f"/api/chat/conversations/{conv_id}", headers=headers_b).status_code == 404
    assert client.patch(f"/api/chat/conversations/{conv_id}", headers=headers_b, json={"title": "Hack"}).status_code == 404
    assert client.delete(f"/api/chat/conversations/{conv_id}", headers=headers_b).status_code == 404
    assert client.post("/api/chat/ask", headers=headers_b, json={"conversation_id": conv_id, "question": "Leak?"}).status_code == 404

    # 8. Rate-limit error returns clean 429 JSON envelope
    async def fail_rl(_s, _u, _m):
        raise GeminiRateLimitError("Rate limit hit.")

    rag_pipeline_mod._default_pipeline = RAGPipeline(
        retriever=retriever,
        gemini_client=GeminiClient(api_key="test", max_retries=1, generate_fn=fail_rl),
    )
    rl_res = client.post("/api/chat/ask", headers=headers_a, json={"conversation_id": conv_id, "question": "Retry FAISS?"})
    assert rl_res.status_code == 429 and rl_res.json()["error"]["code"] == "GEMINI_RATE_LIMITED"

    # 9. Delete conversation cascades all ChatMessage rows
    del_res = client.delete(f"/api/chat/conversations/{conv_id}", headers=headers_a)
    assert del_res.status_code == 200, del_res.text
    assert client.get(f"/api/chat/conversations/{conv_id}", headers=headers_a).status_code == 404

    with TestSession() as db:
        leftover = db.execute(select(ChatMessage).where(ChatMessage.conversation_id == conv_id)).scalars().all()
        assert leftover == [], "ChatMessage rows must cascade delete"

    # 10. Verify /api/v1/chat alias works too
    assert client.get("/api/v1/chat/conversations", headers=headers_a).status_code == 200

    app.dependency_overrides.clear()
    engine.dispose()
    _tmp_dir.cleanup()
    print("ALL STAGE 6 CHAT API, PERSISTENCE, CITATION & ISOLATION TESTS PASSED!")


if __name__ == "__main__":
    run_tests()
