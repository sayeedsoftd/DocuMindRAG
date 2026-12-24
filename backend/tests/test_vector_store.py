r"""Comprehensive tests for Sentence Transformers embeddings, FAISS vector store,
metadata sync, persistence/reload, updates, deletion, and user/document isolation.

Run from backend/: .\.venv\Scripts\python.exe tests/test_vector_store.py
Pass --with-model to also execute a live test with sentence-transformers/all-MiniLM-L6-v2.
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
_test_db_path = Path(_tmp_dir.name) / "test_vectors.db"
_test_index_dir = Path(_tmp_dir.name) / "faiss_index"
os.environ["DATABASE_URL"] = f"sqlite:///{_test_db_path.as_posix()}"
os.environ["FAISS_INDEX_DIR"] = str(_test_index_dir)

from app.core.config import get_settings

get_settings.cache_clear()

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.session import engine
from app.models import Document, DocumentChunk, DocumentStatus, User
from app.services.embeddings import EmbeddingService, EmbeddingServiceError
from app.services.vector_store import (
    FAISSVectorStore,
    IndexManager,
    MetadataManager,
    VectorMetadataEntry,
    VectorStoreError,
)


def _topic_encoder(texts: list[str]) -> np.ndarray:
    """Deterministic 4-D semantic toy encoder for fast repeatable FAISS math tests.

    Axes: [ml/rag/vector, database/sql/sqlite, security/auth/jwt, cooking/recipe/pasta]
    """
    keywords = [
        ("rag", "vector", "faiss", "embedding", "semantic", "transformer"),
        ("sql", "sqlite", "database", "table", "alembic", "migration"),
        ("auth", "jwt", "argon2", "password", "cookie", "security"),
        ("pasta", "tomato", "recipe", "cooking", "garlic", "bake"),
    ]
    rows: list[list[float]] = []
    for text in texts:
        low = text.lower()
        vec = [float(sum(low.count(kw) for kw in group)) for group in keywords]
        if sum(vec) == 0:
            vec = [0.1, 0.1, 0.1, 0.1]
        rows.append(vec)
    return np.asarray(rows, dtype=np.float32)


def test_embedding_validation_and_normalization() -> None:
    svc = EmbeddingService(model_name="test-4d-encoder", encoder_fn=_topic_encoder)
    vecs = svc.embed_texts(
        ["FAISS vector similarity search", "SQLite database migration"],
        batch_size=1,
        normalize=True,
    )
    assert vecs.shape == (2, 4)
    assert vecs.dtype == np.float32
    norms = np.linalg.norm(vecs, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-5), norms

    q = svc.embed_query("How does vector search work?", normalize=True)
    assert q.shape == (1, 4)
    assert np.isclose(np.linalg.norm(q[0]), 1.0, atol=1e-5)

    # Error handling for invalid inputs
    for bad_call in (
        lambda: svc.embed_texts([]),
        lambda: svc.embed_texts(["valid", "   "]),
        lambda: svc.embed_query("   "),
    ):
        try:
            bad_call()
            raise AssertionError("Expected EmbeddingServiceError")
        except EmbeddingServiceError:
            pass
    print("  [OK] Embedding batch generation, L2 normalization & error handling")


def test_faiss_core_insert_search_persist_reload_delete() -> None:
    idx_path = Path(_tmp_dir.name) / "core_test" / "index.faiss"
    meta_path = Path(_tmp_dir.name) / "core_test" / "metadata.json"

    store = FAISSVectorStore(idx_path, dimension=4)
    meta = MetadataManager(meta_path)

    vecs = np.asarray(
        [
            [1.0, 0.0, 0.0, 0.0],
            [0.9, 0.1, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ],
        dtype=np.float32,
    )
    ids = meta.allocate_ids(4)
    store.add_vectors(vecs, ids)
    for vid, text in zip(ids, ["rag 1", "rag 2", "sql 1", "pasta 1"]):
        meta.add_entries(
            [
                VectorMetadataEntry(
                    vector_id=vid,
                    user_id="user-1",
                    document_id="doc-1" if vid <= 2 else "doc-2",
                    chunk_id=f"chunk-{vid}",
                    page_number=vid,
                    chunk_text=text,
                )
            ]
        )

    assert store.ntotal == 4
    assert meta.verify_sync(store.get_all_ids())["in_sync"] is True

    # Cosine similarity top-k retrieval
    hits = store.search(np.asarray([1.0, 0.0, 0.0, 0.0], dtype=np.float32), top_k=2)
    assert len(hits) == 2
    assert hits[0][0] == ids[0] and np.isclose(hits[0][1], 1.0, atol=1e-5)
    assert hits[1][0] == ids[1] and hits[1][1] > 0.9

    # Dimension mismatch rejected cleanly
    try:
        store.add_vectors(np.ones((1, 8), dtype=np.float32), [99])
        raise AssertionError("Expected VectorStoreError on dim mismatch")
    except VectorStoreError:
        pass

    # Persist & cold reload from disk
    store.save()
    meta.save()
    reloaded_store = FAISSVectorStore(idx_path)
    reloaded_meta = MetadataManager(meta_path)
    assert reloaded_store.ntotal == 4
    assert reloaded_meta.count() == 4
    assert reloaded_meta.verify_sync(reloaded_store.get_all_ids())["in_sync"] is True

    # Delete doc-1 and confirm remaining IDs stay synchronized
    removed_ids = reloaded_meta.remove_document("doc-1")
    assert removed_ids == ids[:2]
    assert reloaded_store.remove_ids(removed_ids) == 2
    reloaded_store.save()
    reloaded_meta.save()
    assert reloaded_store.ntotal == 2
    assert reloaded_meta.verify_sync(reloaded_store.get_all_ids())["in_sync"] is True
    hits_after = reloaded_store.search(np.asarray([1.0, 0.0, 0.0, 0.0], dtype=np.float32), top_k=2)
    assert all(vid not in removed_ids for vid, _ in hits_after)
    print("  [OK] FAISS core insertion, cosine top-k, persistence, reload & deletion")


def test_index_manager_sqlite_sync_and_isolation() -> None:
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    svc = EmbeddingService(model_name="test-4d-encoder", encoder_fn=_topic_encoder)
    manager = IndexManager(index_root_dir=_test_index_dir, embedding_service=svc)

    with Session() as db:
        alice = User(email="alice.vec@example.com", full_name="Alice", password_hash="x")
        bob = User(email="bob.vec@example.com", full_name="Bob", password_hash="x")
        db.add_all([alice, bob])
        db.flush()

        doc_a1 = Document(
            user_id=alice.id,
            filename="a1.pdf",
            original_filename="rag_guide.pdf",
            file_path=f"{alice.id}/a1.pdf",
            mime_type="application/pdf",
            file_size_bytes=500,
            file_hash="1" * 64,
            status=DocumentStatus.PROCESSED.value,
            page_count=2,
            chunk_count=2,
        )
        doc_a2 = Document(
            user_id=alice.id,
            filename="a2.pdf",
            original_filename="sqlite_guide.pdf",
            file_path=f"{alice.id}/a2.pdf",
            mime_type="application/pdf",
            file_size_bytes=500,
            file_hash="2" * 64,
            status=DocumentStatus.PROCESSED.value,
            page_count=1,
            chunk_count=1,
        )
        doc_b1 = Document(
            user_id=bob.id,
            filename="b1.pdf",
            original_filename="secret_recipe.pdf",
            file_path=f"{bob.id}/b1.pdf",
            mime_type="application/pdf",
            file_size_bytes=500,
            file_hash="3" * 64,
            status=DocumentStatus.PROCESSED.value,
            page_count=1,
            chunk_count=1,
        )
        db.add_all([doc_a1, doc_a2, doc_b1])
        db.flush()

        db.add_all(
            [
                DocumentChunk(
                    document_id=doc_a1.id,
                    chunk_index=0,
                    content="FAISS vector embedding enables fast semantic RAG search.",
                    char_count=56,
                    token_count=8,
                    page_number=1,
                ),
                DocumentChunk(
                    document_id=doc_a1.id,
                    chunk_index=1,
                    content="JWT authentication with Argon2 password hashing protects API cookies.",
                    char_count=69,
                    token_count=9,
                    page_number=2,
                ),
                DocumentChunk(
                    document_id=doc_a2.id,
                    chunk_index=0,
                    content="SQLite database tables managed via Alembic SQL migrations.",
                    char_count=58,
                    token_count=8,
                    page_number=1,
                ),
                DocumentChunk(
                    document_id=doc_b1.id,
                    chunk_index=0,
                    content="Secret pasta recipe cooking with garlic and tomato sauce.",
                    char_count=57,
                    token_count=9,
                    page_number=1,
                ),
            ]
        )
        db.commit()

        # Index all three documents
        assert manager.index_document(db, doc_a1.id) == 2
        assert manager.index_document(db, doc_a2.id) == 1
        assert manager.index_document(db, doc_b1.id) == 1

        # Verify SQLite Document & DocumentChunk synchronized
        db.refresh(doc_a1)
        assert doc_a1.status == DocumentStatus.INDEXED.value
        assert doc_a1.embedding_model == "test-4d-encoder"
        a1_chunks = db.execute(
            select(DocumentChunk).where(DocumentChunk.document_id == doc_a1.id)
        ).scalars().all()
        assert all(c.faiss_vector_id is not None for c in a1_chunks)

        # User isolation: Alice searching for Bob's pasta recipe never returns Bob's chunk!
        alice_pasta = manager.search_user_vectors(alice.id, "tomato garlic pasta recipe", top_k=5)
        assert all(hit.user_id == alice.id for hit in alice_pasta)
        assert all("pasta" not in hit.chunk_text.lower() for hit in alice_pasta)

        # Bob searching for Alice's FAISS doc never returns Alice's chunk!
        bob_rag = manager.search_user_vectors(bob.id, "FAISS semantic RAG vector", top_k=5)
        assert all(hit.user_id == bob.id for hit in bob_rag)
        assert all("faiss" not in hit.chunk_text.lower() for hit in bob_rag)

        # Document-level isolation inside Alice's namespace
        scoped = manager.search_user_vectors(
            alice.id, "FAISS vector search", top_k=5, document_ids=[doc_a2.id]
        )
        assert len(scoped) == 1 and scoped[0].document_id == doc_a2.id

        # Simulate backend restart with a brand-new IndexManager instance reading strictly from disk
        fresh_manager = IndexManager(index_root_dir=_test_index_dir, embedding_service=svc)
        reloaded_hits = fresh_manager.search_user_vectors(alice.id, "SQLite migration table", top_k=1)
        assert len(reloaded_hits) == 1
        assert reloaded_hits[0].document_id == doc_a2.id
        assert reloaded_hits[0].page_number == 1

        # Update document index replaces stale vectors cleanly (no orphan IDs!)
        old_vids = [c.faiss_vector_id for c in a1_chunks]
        a1_chunks[0].content = "Updated SQLite database schema and Alembic migration guide."
        db.commit()
        assert fresh_manager.update_document_index(db, doc_a1.id) == 2
        stats_after_update = fresh_manager.get_user_index_stats(alice.id)
        assert stats_after_update["vector_count"] == 3
        assert stats_after_update["sync"]["in_sync"] is True
        db.refresh(a1_chunks[0])
        assert a1_chunks[0].faiss_vector_id not in old_vids

        # Delete document vectors removes from FAISS + metadata and persists
        assert fresh_manager.delete_document_vectors(alice.id, doc_a1.id) == 2
        final_stats = fresh_manager.get_user_index_stats(alice.id)
        assert final_stats["vector_count"] == 1
        assert final_stats["document_count"] == 1
        assert final_stats["sync"]["in_sync"] is True

        # Cross-user document_ids filter cannot leak Bob's doc to Alice
        cross_filter = fresh_manager.search_user_vectors(
            alice.id, "pasta recipe", top_k=5, document_ids=[doc_b1.id]
        )
        assert cross_filter == []

    print("  [OK] IndexManager SQLite sync, restart reload, update, delete & user/doc isolation")


def test_real_sentence_transformers_model() -> None:
    """Live end-to-end check with default sentence-transformers/all-MiniLM-L6-v2."""
    real_svc = EmbeddingService(model_name="sentence-transformers/all-MiniLM-L6-v2")
    corpus = [
        "FAISS performs fast approximate and exact nearest neighbor search on dense vectors.",
        "SQLite provides embedded relational ACID storage in a single local file.",
        "Fresh basil, garlic, and ripe tomatoes make a classic Italian pasta sauce.",
    ]
    vecs = real_svc.embed_texts(corpus, batch_size=2, normalize=True)
    assert vecs.shape == (3, 384), vecs.shape
    assert np.allclose(np.linalg.norm(vecs, axis=1), 1.0, atol=1e-4)

    store = FAISSVectorStore(Path(_tmp_dir.name) / "real_minilm.faiss", dimension=384)
    store.add_vectors(vecs, [10, 20, 30])
    q = real_svc.embed_query("How do I search vector embeddings quickly?", normalize=True)
    hits = store.search(q, top_k=3)
    assert hits[0][0] == 10, f"Expected FAISS doc (10) first, got {hits}"
    assert hits[0][1] > hits[1][1]
    print(f"  [OK] Live all-MiniLM-L6-v2 (dim=384) + FAISS top-1={hits[0]} > top-2={hits[1]}")


def main() -> None:
    test_embedding_validation_and_normalization()
    test_faiss_core_insert_search_persist_reload_delete()
    test_index_manager_sqlite_sync_and_isolation()
    if "--with-model" in sys.argv:
        test_real_sentence_transformers_model()
    else:
        print("  [SKIP] Live all-MiniLM-L6-v2 download check (pass --with-model to run)")
    engine.dispose()
    _tmp_dir.cleanup()
    print("ALL STAGE 4 VECTOR STORE & EMBEDDING TESTS PASSED!")


if __name__ == "__main__":
    main()
