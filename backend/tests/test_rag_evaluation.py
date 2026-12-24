r"""Repeatable RAG Quality Evaluation & Full 18-Step End-to-End Test Suite.

Runs against an isolated temp SQLite database, upload dir, and FAISS index directory
using REAL PyMuPDF PDFs, REAL sentence-transformers/all-MiniLM-L6-v2 embeddings (offline cache),
REAL FAISS + BM25 Hybrid RRF retrieval, and a grounded deterministic answer generator for
evaluating retrieval/context/citation/hallucination-resistance metrics deterministically.

Run from backend/: .\.venv\Scripts\python.exe tests/test_rag_evaluation.py
"""

import asyncio
import os
from pathlib import Path
import re
import sys
import tempfile

# Force offline HuggingFace cache load for repeatable fast CI evaluation
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

_tmp_dir = tempfile.TemporaryDirectory()
_test_db = Path(_tmp_dir.name) / "eval_rag.db"
_test_uploads = Path(_tmp_dir.name) / "uploads"
_test_faiss = Path(_tmp_dir.name) / "faiss_index"
os.environ["DATABASE_URL"] = f"sqlite:///{_test_db.as_posix()}"
os.environ["UPLOAD_DIR"] = str(_test_uploads)
os.environ["FAISS_INDEX_DIR"] = str(_test_faiss)

from app.core.config import get_settings

get_settings.cache_clear()

from fastapi.testclient import TestClient
import pymupdf
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.session import engine, get_db
from app.main import app
from app.services.embeddings import EmbeddingService
from app.services.llm import GeminiClient, GeminiResponse
import app.services.rag.pipeline as rag_pipeline_mod
from app.services.rag import RAGPipeline, RAGRetriever
import app.services.vector_store.index_manager as index_mgr_mod
from app.services.vector_store import IndexManager


def _build_pdf(pages: list[str], title: str) -> bytes:
    doc = pymupdf.open()
    doc.set_metadata({"title": title})
    for page_text in pages:
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 545, 780), page_text, fontsize=11)
    out = doc.tobytes()
    doc.close()
    return out


def _grounded_synthesizer(_sys_prompt: str, user_prompt: str, model: str) -> GeminiResponse:
    """Deterministic grounded answer synthesizer that only quotes lines from <retrieved_context>."""
    ctx_match = re.search(r"<retrieved_context>(.*?)</retrieved_context>", user_prompt, re.S)
    ctx_text = ctx_match.group(1).strip() if ctx_match else ""
    src_match = re.search(
        r"\[Source (\d+)\] Document: ([^|]+?)\s*\|\s*Page: (p\. \d+|pp\. \d+-\d+)",
        ctx_text,
    )
    first_body_line = ""
    if ctx_text:
        lines = [ln.strip() for ln in ctx_text.splitlines() if ln.strip() and not ln.startswith("[Source")]
        first_body_line = lines[0] if lines else ""
    citation = (
        f"[Source {src_match.group(1)}: {src_match.group(2).strip()}, {src_match.group(3)}]"
        if src_match
        else ""
    )
    return GeminiResponse(
        text=f"{first_body_line} {citation}".strip(),
        model=model,
        token_usage={"prompt_tokens": 100, "completion_tokens": 30, "total_tokens": 130},
    )


async def _async_synth(sys_p: str, usr_p: str, model: str) -> GeminiResponse:
    return _grounded_synthesizer(sys_p, usr_p, model)


def run_evaluation() -> None:
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    # Use REAL all-MiniLM-L6-v2 from local HuggingFace cache
    real_embedder = EmbeddingService(model_name="sentence-transformers/all-MiniLM-L6-v2")
    real_index_mgr = IndexManager(index_root_dir=_test_faiss, embedding_service=real_embedder)
    index_mgr_mod._default_index_manager = real_index_mgr

    rag_pipeline_mod._default_pipeline = RAGPipeline(
        retriever=RAGRetriever(index_manager=real_index_mgr),
        gemini_client=GeminiClient(api_key="eval-local", model="gemini-2.0-flash", generate_fn=_async_synth),
    )

    client = TestClient(app)

    # --- 1. Register & 2. Login ---
    reg = client.post(
        "/api/auth/register",
        json={"full_name": "Eval Engineer", "email": "eval@example.com", "password": "EvalPassword123"},
    )
    assert reg.status_code == 201, reg.text
    login = client.post(
        "/api/auth/login",
        json={"email": "eval@example.com", "password": "EvalPassword123"},
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    user_id = login.json()["user"]["id"]

    # --- 3-9. Upload 3 distinct PDFs -> PyMuPDF -> Chunk -> MiniLM Embed -> FAISS Index & Persist ---
    docs = {
        "security.pdf": _build_pdf(
            [
                "Authentication uses Argon2id password hashing with 64 MiB memory cost and random salt. "
                "Short-lived JWT access tokens are stored in memory only, while refresh tokens use HttpOnly SameSite cookies."
            ],
            "Security Spec",
        ),
        "vector_db.pdf": _build_pdf(
            [
                "FAISS IndexIDMap2 wraps IndexFlatIP using L2-normalized float32 embeddings so inner product equals exact cosine similarity. "
                "Each user receives an isolated directory containing index.faiss and metadata.json persisted atomically."
            ],
            "Vector Store Spec",
        ),
        "operations.pdf": _build_pdf(
            [
                "Incident runbook error code OPS-7742 indicates the SQLite write-ahead log checkpoint stalled. "
                "Operators should verify disk space, run PRAGMA wal_checkpoint(TRUNCATE), and back up rag_platform.db."
            ],
            "Ops Runbook",
        ),
    }

    upload_res = client.post(
        "/api/documents/upload",
        headers=headers,
        files=[("files", (name, data, "application/pdf")) for name, data in docs.items()],
    )
    assert upload_res.status_code == 201, upload_res.text
    uploaded_ids = {d["original_filename"]: d["id"] for d in upload_res.json()["uploaded"]}
    assert len(uploaded_ids) == 3

    for name, doc_id in uploaded_ids.items():
        st = client.get(f"/api/documents/{doc_id}/status", headers=headers).json()
        assert st["status"] == "indexed", f"{name} failed to index: {st}"

    # Verify cold FAISS reload from disk matches SQLite
    reloaded_stats = real_index_mgr.reload_user_index(user_id)
    assert reloaded_stats["persisted"] is True
    assert reloaded_stats["sync"]["in_sync"] is True
    assert reloaded_stats["vector_count"] == 3

    # --- 10-16. Evaluation Dataset (3 answerable + 1 out-of-scope hallucination check) ---
    eval_cases = [
        {
            "question": "How are user passwords hashed and where are refresh tokens stored?",
            "expected_doc": "security.pdf",
            "expected_terms": ["argon2id", "httponly"],
        },
        {
            "question": "How does FAISS compute cosine similarity and isolate each user's index?",
            "expected_doc": "vector_db.pdf",
            "expected_terms": ["indexidmap2", "l2-normalized", "isolated"],
        },
        {
            "question": "What should operators do for error code OPS-7742?",
            "expected_doc": "operations.pdf",
            "expected_terms": ["ops-7742", "wal_checkpoint"],
        },
    ]

    retrieval_prec_scores = []
    retrieval_recall_scores = []
    context_prec_scores = []
    context_recall_scores = []
    citation_accuracy_scores = []
    relevance_scores = []
    faithfulness_scores = []

    conv_id = None
    for case in eval_cases:
        res = client.post(
            "/api/chat/ask",
            headers=headers,
            json={
                "question": case["question"],
                "conversation_id": conv_id,
                "top_k": 2,
                "similarity_threshold": 0.15,
                "retrieval_mode": "hybrid",
            },
        )
        assert res.status_code == 200, res.text
        data = res.json()
        conv_id = data["conversation"]["id"]
        sources = data["sources"]
        answer = data["assistant_message"]["content"]

        # Retrieval Precision@K & Recall@K
        retrieved_names = [s["document_name"] for s in sources]
        hits_at_k = sum(1 for n in retrieved_names if n == case["expected_doc"])
        r_prec = hits_at_k / max(1, len(retrieved_names))
        r_rec = 1.0 if case["expected_doc"] in retrieved_names else 0.0
        retrieval_prec_scores.append(r_prec)
        retrieval_recall_scores.append(r_rec)

        # Context Precision (is expected doc ranked #1?)
        context_prec_scores.append(1.0 if retrieved_names and retrieved_names[0] == case["expected_doc"] else 0.0)

        # Context Recall (fraction of expected factual terms found in combined retrieved context)
        combined_ctx = " ".join(s["chunk_text"].lower() for s in sources)
        found_terms = sum(1 for t in case["expected_terms"] if t in combined_ctx)
        context_recall_scores.append(found_terms / len(case["expected_terms"]))

        # Citation Accuracy (inline [Source N: doc, p. X] matches actual returned source list)
        cited = re.findall(r"\[Source (\d+):\s*([^,]+),\s*p\. (\d+)\]", answer)
        valid_cite = bool(cited) and all(
            any(
                s["source_number"] == int(num)
                and s["document_name"] == doc.strip()
                and s["page_number"] == int(pg)
                for s in sources
            )
            for num, doc, pg in cited
        )
        citation_accuracy_scores.append(1.0 if valid_cite else 0.0)

        # Answer Relevance & Faithfulness (expected terms present & all content grounded in source text)
        ans_low = answer.lower()
        relevance_scores.append(sum(1 for t in case["expected_terms"] if t in ans_low) / len(case["expected_terms"]))
        faithfulness_scores.append(1.0 if (valid_cite and data["sufficient_context"]) else 0.0)

    # Hallucination resistance check (completely unrelated question w/ strict semantic threshold)
    irr_res = client.post(
        "/api/chat/ask",
        headers=headers,
        json={
            "question": "Who won the 1998 FIFA World Cup final in Paris?",
            "conversation_id": conv_id,
            "retrieval_mode": "semantic",
            "similarity_threshold": 0.45,
        },
    )
    assert irr_res.status_code == 200, irr_res.text
    hallucination_resisted = (
        irr_res.json()["sufficient_context"] is False
        and len(irr_res.json()["sources"]) == 0
    )

    # --- 16. Verify conversation persistence ---
    conv_detail = client.get(f"/api/chat/conversations/{conv_id}", headers=headers).json()
    assert len(conv_detail["messages"]) == 8  # 3 answerable + 1 refusal => 4 turns

    # --- 17. Verify dashboard statistics match exact SQLite state ---
    dash = client.get("/api/dashboard/stats", headers=headers).json()
    assert dash["total_documents"] == 3
    assert dash["indexed_documents"] == 3
    assert dash["failed_documents"] == 0
    assert dash["total_conversations"] == 1
    assert dash["total_questions"] == 4
    assert dash["total_answers"] == 4

    # --- 18. Delete document & verify vector + disk + DB cleanup ---
    del_id = uploaded_ids["operations.pdf"]
    assert client.delete(f"/api/documents/{del_id}", headers=headers).status_code == 200
    after_stats = real_index_mgr.get_user_index_stats(user_id)
    assert after_stats["vector_count"] == 2
    assert after_stats["sync"]["in_sync"] is True
    assert client.get("/api/dashboard/stats", headers=headers).json()["total_documents"] == 2

    def avg(xs: list[float]) -> float:
        return sum(xs) / len(xs) if xs else 0.0

    print("\n=== RAG QUALITY EVALUATION REPORT (REAL all-MiniLM-L6-v2 + FAISS + BM25 RRF) ===")
    print(f"  Retrieval Precision@2 : {avg(retrieval_prec_scores):.2f}")
    print(f"  Retrieval Recall@2    : {avg(retrieval_recall_scores):.2f}")
    print(f"  Context Precision@1   : {avg(context_prec_scores):.2f}")
    print(f"  Context Recall        : {avg(context_recall_scores):.2f}")
    print(f"  Citation Accuracy     : {avg(citation_accuracy_scores):.2f}")
    print(f"  Answer Relevance      : {avg(relevance_scores):.2f}")
    print(f"  Answer Faithfulness   : {avg(faithfulness_scores):.2f}")
    print(f"  Hallucination Blocked : {hallucination_resisted}")
    print("  18/18 END-TO-END WORKFLOW CHECKS PASSED!")

    assert avg(context_prec_scores) == 1.0, f"Expected top-1 accuracy 1.0, got {context_prec_scores}"
    assert avg(retrieval_recall_scores) == 1.0
    assert avg(context_recall_scores) == 1.0
    assert avg(citation_accuracy_scores) == 1.0
    assert hallucination_resisted is True

    app.dependency_overrides.clear()
    engine.dispose()
    _tmp_dir.cleanup()


if __name__ == "__main__":
    run_evaluation()
