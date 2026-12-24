"""High-level index manager enforcing per-user FAISS isolation and SQLite synchronization."""

from dataclasses import dataclass, field
import json
import logging
from pathlib import Path
import threading
from typing import Any, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.document import Document, DocumentStatus
from app.models.document_chunk import DocumentChunk
from app.services.embeddings.embedding_service import (
    EmbeddingService,
    get_embedding_service,
)
from app.services.vector_store.metadata_manager import (
    MetadataManager,
    VectorMetadataEntry,
)
from app.services.vector_store.vector_store import FAISSVectorStore

logger = logging.getLogger(__name__)


@dataclass
class SearchResult:
    score: float
    vector_id: int
    user_id: str
    document_id: str
    chunk_id: str
    page_number: int | None
    chunk_text: str
    chunk_index: int | None = None
    embedding_model: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class _UserIndexBundle:
    """In-memory handle pairing a single user's FAISS index and metadata catalog."""

    def __init__(self, user_dir: Path) -> None:
        self.user_dir = user_dir
        self.index_path = user_dir / "index.faiss"
        self.metadata_path = user_dir / "metadata.json"
        self.vector_store = FAISSVectorStore(self.index_path)
        self.metadata_manager = MetadataManager(self.metadata_path)
        self.lock = threading.RLock()


class IndexManager:
    """Manages isolated per-user FAISS indexes synchronized with SQLite document_chunks."""

    def __init__(
        self,
        index_root_dir: Path | None = None,
        embedding_service: EmbeddingService | None = None,
    ) -> None:
        self.index_root_dir = Path(index_root_dir or settings.resolved_faiss_index_dir).resolve()
        self._embedding_service = embedding_service
        self._bundles: dict[str, _UserIndexBundle] = {}
        self._registry_lock = threading.RLock()

    @property
    def embedding_service(self) -> EmbeddingService:
        if self._embedding_service is None:
            self._embedding_service = get_embedding_service()
        return self._embedding_service

    def _get_user_dir(self, user_id: str) -> Path:
        safe_user_id = str(user_id).strip()
        if not safe_user_id or "/" in safe_user_id or "\\" in safe_user_id or ".." in safe_user_id:
            raise ValueError("Invalid user_id for FAISS index namespace.")
        users_root = (self.index_root_dir / "users").resolve()
        user_dir = (users_root / safe_user_id).resolve()
        if users_root not in user_dir.parents:
            raise ValueError("Resolved user FAISS directory escapes index root.")
        return user_dir

    def _get_bundle(self, user_id: str, *, force_reload: bool = False) -> _UserIndexBundle:
        with self._registry_lock:
            if not force_reload and user_id in self._bundles:
                return self._bundles[user_id]
            user_dir = self._get_user_dir(user_id)
            bundle = _UserIndexBundle(user_dir)
            self._bundles[user_id] = bundle
            return bundle

    def reload_user_index(self, user_id: str) -> dict[str, Any]:
        """Force reload a user's FAISS index and metadata strictly from disk."""
        self._get_bundle(user_id, force_reload=True)
        return self.get_user_index_stats(user_id)

    def index_document(
        self,
        db: Session,
        document_id: str,
        *,
        batch_size: int = 32,
    ) -> int:
        """Embed all chunks for a document, update the owner's FAISS index, and sync SQLite."""
        doc = db.get(Document, document_id)
        if doc is None:
            raise ValueError(f"Document '{document_id}' not found.")

        chunks = db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == doc.id)
            .order_by(DocumentChunk.chunk_index.asc())
        ).scalars().all()
        if not chunks:
            raise ValueError(f"Document '{document_id}' has no extracted chunks to index.")

        texts = [c.content for c in chunks]
        vectors = self.embedding_service.embed_texts(texts, batch_size=batch_size, normalize=True)
        dim = int(vectors.shape[1])
        model_name = self.embedding_service.model_name

        bundle = self._get_bundle(doc.user_id)
        with bundle.lock:
            # Remove any stale vectors for this document before inserting updated ones
            stale_ids = bundle.metadata_manager.remove_document(doc.id, user_id=doc.user_id)
            if stale_ids:
                bundle.vector_store.remove_ids(stale_ids)

            if (
                bundle.metadata_manager.dimension is not None
                and bundle.metadata_manager.dimension != dim
            ):
                raise ValueError(
                    f"Embedding dimension mismatch for user index: "
                    f"existing={bundle.metadata_manager.dimension}, new={dim}."
                )

            vector_ids = bundle.metadata_manager.allocate_ids(len(chunks))
            bundle.vector_store.add_vectors(vectors, vector_ids)

            metadata_entries: list[VectorMetadataEntry] = []
            for chunk, vid in zip(chunks, vector_ids):
                parsed_extra: dict[str, Any] = {}
                if chunk.metadata_json:
                    try:
                        parsed_extra = json.loads(chunk.metadata_json)
                    except json.JSONDecodeError:
                        parsed_extra = {}

                metadata_entries.append(
                    VectorMetadataEntry(
                        vector_id=vid,
                        user_id=doc.user_id,
                        document_id=doc.id,
                        chunk_id=chunk.id,
                        page_number=chunk.page_number,
                        chunk_text=chunk.content,
                        chunk_index=chunk.chunk_index,
                        embedding_model=model_name,
                        extra=parsed_extra,
                    )
                )
                chunk.faiss_vector_id = vid
                chunk.embedding_model = model_name

            bundle.metadata_manager.add_entries(metadata_entries)
            bundle.metadata_manager.dimension = dim
            bundle.metadata_manager.embedding_model = model_name

            # Persist FAISS + metadata atomically before committing SQLite status
            bundle.vector_store.save()
            bundle.metadata_manager.save()

        doc.embedding_model = model_name
        doc.status = DocumentStatus.INDEXED.value
        doc.error_message = None
        db.commit()
        db.refresh(doc)

        logger.info(
            "Indexed document=%s (user=%s): %d vectors persisted (dim=%d, model=%s)",
            doc.id,
            doc.user_id,
            len(vector_ids),
            dim,
            model_name,
        )
        return len(vector_ids)

    def update_document_index(
        self, db: Session, document_id: str, *, batch_size: int = 32
    ) -> int:
        """Re-embed and replace an existing document's vectors cleanly."""
        return self.index_document(db, document_id, batch_size=batch_size)

    def delete_document_vectors(self, user_id: str, document_id: str) -> int:
        """Remove all FAISS vectors and metadata belonging to a user's document and persist."""
        user_dir = self._get_user_dir(user_id)
        if not user_dir.exists() and user_id not in self._bundles:
            return 0

        bundle = self._get_bundle(user_id)
        with bundle.lock:
            removed_ids = bundle.metadata_manager.remove_document(document_id, user_id=user_id)
            if not removed_ids:
                return 0
            bundle.vector_store.remove_ids(removed_ids)
            bundle.vector_store.save()
            bundle.metadata_manager.save()
            logger.info(
                "Removed %d FAISS vectors for document=%s (user=%s)",
                len(removed_ids),
                document_id,
                user_id,
            )
            return len(removed_ids)

    def search_user_vectors(
        self,
        user_id: str,
        query: str,
        *,
        top_k: int = 5,
        document_ids: Sequence[str] | None = None,
        min_score: float | None = None,
    ) -> list[SearchResult]:
        """Semantic top-K search strictly isolated to user_id and optional document_ids."""
        user_dir = self._get_user_dir(user_id)
        if not user_dir.exists() and user_id not in self._bundles:
            return []

        bundle = self._get_bundle(user_id)
        if bundle.vector_store.ntotal == 0:
            return []

        query_vec = self.embedding_service.embed_query(query, normalize=True)

        with bundle.lock:
            allowed_ids: set[int] | None = None
            if document_ids is not None:
                allowed_ids = set()
                for doc_id in document_ids:
                    allowed_ids.update(
                        bundle.metadata_manager.get_vector_ids_for_document(
                            str(doc_id), user_id=user_id
                        )
                    )
                if not allowed_ids:
                    return []

            raw_hits = bundle.vector_store.search(
                query_vec,
                top_k=top_k,
                allowed_ids=allowed_ids,
            )

            results: list[SearchResult] = []
            for vid, score in raw_hits:
                if min_score is not None and score < min_score:
                    continue
                entry = bundle.metadata_manager.get(vid)
                # Defense-in-depth ownership verification
                if entry is None or entry.user_id != user_id:
                    continue
                results.append(
                    SearchResult(
                        score=score,
                        vector_id=vid,
                        user_id=entry.user_id,
                        document_id=entry.document_id,
                        chunk_id=entry.chunk_id,
                        page_number=entry.page_number,
                        chunk_text=entry.chunk_text,
                        chunk_index=entry.chunk_index,
                        embedding_model=entry.embedding_model,
                        metadata=entry.extra,
                    )
                )
            return results

    def get_user_index_stats(self, user_id: str) -> dict[str, Any]:
        """Return health, persistence, and sync diagnostics for a user's FAISS index."""
        user_dir = self._get_user_dir(user_id)
        if not user_dir.exists() and user_id not in self._bundles:
            return {
                "user_id": user_id,
                "exists": False,
                "vector_count": 0,
                "document_count": 0,
                "dimension": None,
                "embedding_model": self.embedding_service.model_name,
                "persisted": False,
                "sync": {
                    "in_sync": True,
                    "metadata_count": 0,
                    "faiss_count": 0,
                    "missing_in_metadata": [],
                    "missing_in_faiss": [],
                },
            }

        bundle = self._get_bundle(user_id)
        with bundle.lock:
            faiss_ids = bundle.vector_store.get_all_ids()
            sync = bundle.metadata_manager.verify_sync(faiss_ids)
            return {
                "user_id": user_id,
                "exists": True,
                "vector_count": bundle.vector_store.ntotal,
                "document_count": len(bundle.metadata_manager.document_ids()),
                "dimension": bundle.vector_store.dimension,
                "embedding_model": bundle.metadata_manager.embedding_model
                or self.embedding_service.model_name,
                "persisted": bundle.index_path.exists() and bundle.metadata_path.exists(),
                "sync": sync,
            }


_default_index_manager: IndexManager | None = None
_manager_lock = threading.Lock()


def get_index_manager() -> IndexManager:
    """Return the shared IndexManager singleton."""
    global _default_index_manager
    if _default_index_manager is None:
        with _manager_lock:
            if _default_index_manager is None:
                _default_index_manager = IndexManager()
    return _default_index_manager
