"""Synchronized metadata store persisting vector_id <-> chunk/document/user mappings."""

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import tempfile
import threading
from typing import Any, Iterable


@dataclass
class VectorMetadataEntry:
    vector_id: int
    user_id: str
    document_id: str
    chunk_id: str
    page_number: int | None
    chunk_text: str
    chunk_index: int | None = None
    embedding_model: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VectorMetadataEntry":
        return cls(
            vector_id=int(data["vector_id"]),
            user_id=str(data["user_id"]),
            document_id=str(data["document_id"]),
            chunk_id=str(data["chunk_id"]),
            page_number=data.get("page_number"),
            chunk_text=str(data["chunk_text"]),
            chunk_index=data.get("chunk_index"),
            embedding_model=data.get("embedding_model"),
            extra=dict(data.get("extra") or {}),
        )


class MetadataStoreError(Exception):
    """Raised when metadata persistence or synchronization fails."""


class MetadataManager:
    """Thread-safe JSON-backed metadata catalog synchronized with a FAISS index."""

    def __init__(self, metadata_path: Path) -> None:
        self.metadata_path = Path(metadata_path)
        self._lock = threading.RLock()
        self._entries: dict[int, VectorMetadataEntry] = {}
        self._next_vector_id: int = 1
        self.dimension: int | None = None
        self.embedding_model: str | None = None
        if self.metadata_path.exists():
            self.load()

    def allocate_ids(self, count: int) -> list[int]:
        """Reserve a contiguous block of unique monotonically increasing int64 vector IDs."""
        if count <= 0:
            return []
        with self._lock:
            start = self._next_vector_id
            self._next_vector_id += count
            return list(range(start, start + count))

    def add_entries(self, entries: Iterable[VectorMetadataEntry]) -> None:
        with self._lock:
            for entry in entries:
                vid = int(entry.vector_id)
                self._entries[vid] = entry
                if vid >= self._next_vector_id:
                    self._next_vector_id = vid + 1

    def get(self, vector_id: int) -> VectorMetadataEntry | None:
        with self._lock:
            return self._entries.get(int(vector_id))

    def get_many(self, vector_ids: Iterable[int]) -> list[VectorMetadataEntry]:
        with self._lock:
            return [
                self._entries[int(vid)]
                for vid in vector_ids
                if int(vid) in self._entries
            ]

    def get_vector_ids_for_document(
        self, document_id: str, *, user_id: str | None = None
    ) -> list[int]:
        with self._lock:
            ids: list[int] = []
            for vid, entry in self._entries.items():
                if entry.document_id != document_id:
                    continue
                if user_id is not None and entry.user_id != user_id:
                    continue
                ids.append(vid)
            return sorted(ids)

    def remove_vector_ids(self, vector_ids: Iterable[int]) -> int:
        with self._lock:
            removed = 0
            for vid in vector_ids:
                if self._entries.pop(int(vid), None) is not None:
                    removed += 1
            return removed

    def remove_document(self, document_id: str, *, user_id: str | None = None) -> list[int]:
        """Remove all metadata entries for document_id and return their deleted vector IDs."""
        with self._lock:
            ids = self.get_vector_ids_for_document(document_id, user_id=user_id)
            for vid in ids:
                self._entries.pop(vid, None)
            return ids

    def all_vector_ids(self) -> set[int]:
        with self._lock:
            return set(self._entries.keys())

    def count(self) -> int:
        with self._lock:
            return len(self._entries)

    def document_ids(self) -> set[str]:
        with self._lock:
            return {entry.document_id for entry in self._entries.values()}

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._next_vector_id = 1
            self.dimension = None
            self.embedding_model = None

    def verify_sync(self, faiss_vector_ids: Iterable[int]) -> dict[str, Any]:
        """Verify 1:1 synchronization between FAISS vector IDs and stored metadata."""
        with self._lock:
            meta_ids = set(self._entries.keys())
            index_ids = {int(i) for i in faiss_vector_ids}
            missing_in_meta = sorted(index_ids - meta_ids)
            missing_in_faiss = sorted(meta_ids - index_ids)
            return {
                "in_sync": not missing_in_meta and not missing_in_faiss,
                "metadata_count": len(meta_ids),
                "faiss_count": len(index_ids),
                "missing_in_metadata": missing_in_meta,
                "missing_in_faiss": missing_in_faiss,
            }

    def save(self) -> None:
        """Atomically persist metadata JSON to disk."""
        with self._lock:
            self.metadata_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "version": 1,
                "dimension": self.dimension,
                "embedding_model": self.embedding_model,
                "next_vector_id": self._next_vector_id,
                "entries": {
                    str(vid): entry.to_dict()
                    for vid, entry in sorted(self._entries.items())
                },
            }
            fd, tmp_name = tempfile.mkstemp(
                dir=str(self.metadata_path.parent),
                prefix=".meta_",
                suffix=".tmp",
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
                    json.dump(payload, tmp_file, ensure_ascii=False, indent=2)
                    tmp_file.flush()
                    os.fsync(tmp_file.fileno())
                os.replace(tmp_name, self.metadata_path)
            except Exception as exc:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
                raise MetadataStoreError(f"Failed to persist metadata file: {exc}") from exc

    def load(self) -> None:
        """Load persisted metadata JSON from disk."""
        with self._lock:
            if not self.metadata_path.exists():
                self._entries.clear()
                self._next_vector_id = 1
                return
            try:
                raw = json.loads(self.metadata_path.read_text(encoding="utf-8"))
                self.dimension = raw.get("dimension")
                self.embedding_model = raw.get("embedding_model")
                raw_entries = raw.get("entries") or {}
                loaded: dict[int, VectorMetadataEntry] = {}
                max_id = 0
                for key, value in raw_entries.items():
                    vid = int(key)
                    loaded[vid] = VectorMetadataEntry.from_dict(value)
                    if vid > max_id:
                        max_id = vid
                self._entries = loaded
                stored_next = int(raw.get("next_vector_id", 1))
                self._next_vector_id = max(stored_next, max_id + 1)
            except Exception as exc:
                raise MetadataStoreError(
                    f"Failed to load metadata from '{self.metadata_path}': {exc}"
                ) from exc
