"""Local FAISS vector store using IndexIDMap2(IndexFlatIP) for exact cosine similarity."""

import os
from pathlib import Path
import tempfile
import threading
from typing import Iterable, Sequence

import faiss
import numpy as np


class VectorStoreError(Exception):
    """Raised on FAISS index creation, dimension mismatch, search, or persistence errors."""


class FAISSVectorStore:
    """Thread-safe local FAISS index with explicit int64 IDs, deletion, and atomic persistence."""

    def __init__(self, index_path: Path, dimension: int | None = None) -> None:
        self.index_path = Path(index_path)
        self._lock = threading.RLock()
        self._index: faiss.IndexIDMap2 | None = None
        self._dimension: int | None = int(dimension) if dimension else None

        if self.index_path.exists():
            self.load()
        elif self._dimension is not None:
            self._create_empty(self._dimension)

    @property
    def is_initialized(self) -> bool:
        return self._index is not None

    @property
    def dimension(self) -> int | None:
        with self._lock:
            return self._dimension

    @property
    def ntotal(self) -> int:
        with self._lock:
            return int(self._index.ntotal) if self._index is not None else 0

    def _create_empty(self, dimension: int) -> None:
        if dimension <= 0:
            raise VectorStoreError(f"Vector dimension must be positive, got {dimension}.")
        base_index = faiss.IndexFlatIP(dimension)
        self._index = faiss.IndexIDMap2(base_index)
        self._dimension = int(dimension)

    @staticmethod
    def _prepare_vectors(vectors: np.ndarray) -> np.ndarray:
        arr = np.asarray(vectors, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)
        if arr.ndim != 2 or arr.shape[0] == 0 or arr.shape[1] == 0:
            raise VectorStoreError(f"Expected non-empty 2D float32 array, got shape {arr.shape}.")
        if not np.isfinite(arr).all():
            raise VectorStoreError("Vectors contain NaN or infinite values.")
        arr = np.ascontiguousarray(arr.copy(), dtype=np.float32)
        # Ensure L2 unit norm so inner product equals exact cosine similarity
        faiss.normalize_L2(arr)
        return arr

    def add_vectors(self, vectors: np.ndarray, ids: Sequence[int]) -> int:
        """Insert L2-normalized vectors with explicit persistent int64 IDs."""
        prepared = self._prepare_vectors(vectors)
        id_array = np.asarray(ids, dtype=np.int64)
        if id_array.ndim != 1 or id_array.shape[0] != prepared.shape[0]:
            raise VectorStoreError(
                f"Vector count ({prepared.shape[0]}) must match ID count ({id_array.shape[0]})."
            )

        with self._lock:
            dim = int(prepared.shape[1])
            if self._index is None:
                self._create_empty(dim)
            elif self._dimension != dim:
                raise VectorStoreError(
                    f"Vector dimension mismatch: index expects {self._dimension}, got {dim}."
                )

            assert self._index is not None
            self._index.add_with_ids(prepared, id_array)
            return int(prepared.shape[0])

    def remove_ids(self, ids: Iterable[int]) -> int:
        """Delete vectors by explicit IDs from the FAISS index."""
        id_list = [int(i) for i in ids]
        if not id_list:
            return 0
        with self._lock:
            if self._index is None or self._index.ntotal == 0:
                return 0
            id_array = np.asarray(id_list, dtype=np.int64)
            removed = self._index.remove_ids(id_array)
            return int(removed)

    def get_all_ids(self) -> list[int]:
        """Return all int64 vector IDs currently stored in the FAISS index."""
        with self._lock:
            if self._index is None or self._index.ntotal == 0:
                return []
            id_map = faiss.vector_to_array(self._index.id_map)
            return [int(i) for i in id_map.tolist()]

    def search(
        self,
        query_vector: np.ndarray,
        top_k: int = 5,
        allowed_ids: set[int] | None = None,
    ) -> list[tuple[int, float]]:
        """Run exact cosine similarity search returning [(vector_id, score), ...] descending."""
        if top_k <= 0:
            raise VectorStoreError("top_k must be a positive integer.")

        prepared = self._prepare_vectors(query_vector)
        if prepared.shape[0] != 1:
            raise VectorStoreError("query_vector must represent exactly one query embedding.")

        with self._lock:
            if self._index is None or self._index.ntotal == 0:
                return []
            if self._dimension != prepared.shape[1]:
                raise VectorStoreError(
                    f"Query dimension mismatch: index expects {self._dimension}, got {prepared.shape[1]}."
                )

            if allowed_ids is not None:
                if not allowed_ids:
                    return []
                # Exact document-level isolation: score across enough candidates or full user index
                fetch_k = int(self._index.ntotal)
            else:
                fetch_k = min(int(top_k), int(self._index.ntotal))

            scores, indices = self._index.search(prepared, fetch_k)

            results: list[tuple[int, float]] = []
            for score, vid in zip(scores[0].tolist(), indices[0].tolist()):
                if vid == -1:
                    continue
                vid_int = int(vid)
                if allowed_ids is not None and vid_int not in allowed_ids:
                    continue
                results.append((vid_int, float(score)))
                if len(results) >= top_k:
                    break

            return results

    def clear(self) -> None:
        """Reset index to empty preserving dimension if initialized."""
        with self._lock:
            if self._dimension is not None:
                self._create_empty(self._dimension)
            else:
                self._index = None

    def save(self) -> None:
        """Atomically persist the FAISS index to disk."""
        with self._lock:
            if self._index is None:
                return
            self.index_path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(
                dir=str(self.index_path.parent),
                prefix=".faiss_",
                suffix=".tmp",
            )
            os.close(fd)
            try:
                faiss.write_index(self._index, tmp_name)
                os.replace(tmp_name, self.index_path)
            except Exception as exc:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
                raise VectorStoreError(f"Failed to persist FAISS index: {exc}") from exc

    def load(self) -> None:
        """Load an existing FAISS index from disk."""
        with self._lock:
            if not self.index_path.exists():
                self._index = None
                return
            try:
                loaded = faiss.read_index(str(self.index_path))
                if not isinstance(loaded, faiss.IndexIDMap2):
                    raise VectorStoreError(
                        f"Unsupported FAISS index type '{type(loaded).__name__}'. Expected IndexIDMap2."
                    )
                self._index = loaded
                self._dimension = int(loaded.d)
            except VectorStoreError:
                raise
            except Exception as exc:
                raise VectorStoreError(
                    f"Failed to load FAISS index from '{self.index_path}': {exc}"
                ) from exc
