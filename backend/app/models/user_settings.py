from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import settings
from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.user import User


class UserSettings(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-user persisted RAG pipeline, retrieval, chunking, and model preferences."""

    __tablename__ = "user_settings"

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )

    # Models (never stores API keys)
    embedding_model: Mapped[str] = mapped_column(
        String(255), default=lambda: settings.embedding_model, nullable=False
    )
    gemini_model: Mapped[str] = mapped_column(
        String(128), default=lambda: settings.gemini_model, nullable=False
    )

    # Retrieval settings
    retrieval_mode: Mapped[str] = mapped_column(
        String(32), default="hybrid", nullable=False
    )  # "semantic" | "bm25" | "hybrid"
    top_k: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    similarity_threshold: Mapped[float] = mapped_column(Float, default=0.25, nullable=False)
    rrf_k: Mapped[int] = mapped_column(Integer, default=60, nullable=False)

    # Advanced RAG toggles
    enable_reranking: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    enable_query_rewriting: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    enable_contextual_retrieval: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Default chunking settings for new uploads
    chunk_size: Mapped[int] = mapped_column(Integer, default=512, nullable=False)
    chunk_overlap: Mapped[int] = mapped_column(Integer, default=64, nullable=False)

    user: Mapped["User"] = relationship(back_populates="settings")

    def __repr__(self) -> str:
        return f"<UserSettings user_id={self.user_id!r} mode={self.retrieval_mode!r}>"
