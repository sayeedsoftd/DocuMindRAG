"""Local FAISS vector store, metadata catalog, and per-user index manager."""

from app.services.vector_store.index_manager import (
    IndexManager,
    SearchResult,
    get_index_manager,
)
from app.services.vector_store.metadata_manager import (
    MetadataManager,
    MetadataStoreError,
    VectorMetadataEntry,
)
from app.services.vector_store.vector_store import (
    FAISSVectorStore,
    VectorStoreError,
)

__all__ = [
    "FAISSVectorStore",
    "IndexManager",
    "MetadataManager",
    "MetadataStoreError",
    "SearchResult",
    "VectorMetadataEntry",
    "VectorStoreError",
    "get_index_manager",
]
