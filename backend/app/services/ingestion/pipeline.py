"""End-to-end PDF ingestion pipeline: status tracking -> PyMuPDF extraction -> chunking -> SQLite."""

import json
import logging

from sqlalchemy import delete
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.document import Document, DocumentStatus
from app.models.document_chunk import DocumentChunk
from app.services.embeddings.embedding_service import EmbeddingServiceError
from app.services.ingestion.chunker import chunk_pages
from app.services.ingestion.pdf_extractor import PDFExtractionError, extract_pdf_pages
from app.services.ingestion.storage import resolve_stored_file
from app.services.vector_store.index_manager import IndexManager, get_index_manager

logger = logging.getLogger(__name__)


def process_document_record(
    db: Session,
    document_id: str,
    *,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
    index_vectors: bool = True,
    index_manager: IndexManager | None = None,
) -> Document | None:
    """Process an existing Document row inside the provided SQLAlchemy session."""
    doc = db.get(Document, document_id)
    if doc is None:
        return None

    effective_chunk_size = chunk_size if chunk_size is not None else settings.chunk_size
    effective_chunk_overlap = (
        chunk_overlap if chunk_overlap is not None else settings.chunk_overlap
    )

    doc.status = DocumentStatus.PROCESSING.value
    doc.error_message = None
    db.commit()

    try:
        file_path = resolve_stored_file(doc.file_path)
        extracted = extract_pdf_pages(file_path)
        chunks = chunk_pages(
            extracted.pages,
            chunk_size=effective_chunk_size,
            chunk_overlap=effective_chunk_overlap,
        )
        if not chunks:
            raise PDFExtractionError("No text chunks could be generated from this PDF.")

        # Ensure idempotency if a document is ever reprocessed
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))

        chunk_models = [
            DocumentChunk(
                document_id=doc.id,
                chunk_index=c.chunk_index,
                content=c.content,
                token_count=c.token_count,
                char_count=c.char_count,
                page_number=c.page_number,
                metadata_json=json.dumps(c.metadata),
            )
            for c in chunks
        ]
        db.add_all(chunk_models)

        merged_metadata = {
            **extracted.metadata,
            "chunk_size": effective_chunk_size,
            "chunk_overlap": effective_chunk_overlap,
            "total_tokens_est": sum(c.token_count for c in chunks),
        }

        doc.page_count = extracted.page_count
        doc.chunk_count = len(chunk_models)
        doc.metadata_json = json.dumps(merged_metadata)
        doc.status = DocumentStatus.PROCESSED.value
        doc.error_message = None
        db.commit()
        db.refresh(doc)
        logger.info(
            "Processed PDF document=%s (%s): %d pages, %d chunks",
            doc.id,
            doc.original_filename,
            extracted.page_count,
            len(chunk_models),
        )

        # Generate embeddings & persist to user's isolated FAISS index
        if index_vectors:
            manager = index_manager or get_index_manager()
            try:
                vector_count = manager.index_document(db, doc.id)
                logger.info(
                    "Indexed document=%s into user FAISS store (%d vectors).",
                    doc.id,
                    vector_count,
                )
            except EmbeddingServiceError as exc:
                # Preserve extracted chunks (status='processed') and surface clear error message
                doc.error_message = f"Text extracted, but embedding indexing failed: {exc}"
                db.commit()
                db.refresh(doc)
                logger.warning("Embedding indexing failed for document=%s: %s", doc.id, exc)
            except Exception as exc:
                doc.error_message = "Text extracted, but vector indexing failed."
                db.commit()
                db.refresh(doc)
                logger.exception("FAISS indexing failed for document=%s", doc.id, exc_info=exc)

        return doc

    except PDFExtractionError as exc:
        db.rollback()
        doc = db.get(Document, document_id)
        if doc:
            doc.status = DocumentStatus.FAILED.value
            doc.error_message = str(exc)
            db.commit()
            db.refresh(doc)
        logger.warning("PDF extraction failed for document=%s: %s", document_id, exc)
        return doc

    except Exception as exc:
        db.rollback()
        doc = db.get(Document, document_id)
        if doc:
            doc.status = DocumentStatus.FAILED.value
            doc.error_message = "Unexpected error occurred while processing this PDF."
            db.commit()
            db.refresh(doc)
        logger.exception("Unexpected processing error for document=%s", document_id, exc_info=exc)
        return doc


def process_document_background(
    document_id: str,
    *,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
    index_vectors: bool = True,
    index_manager: IndexManager | None = None,
    bind: Engine | None = None,
) -> None:
    """FastAPI BackgroundTasks entrypoint opening its own isolated DB session."""
    if bind is not None:
        session_cls = sessionmaker(autocommit=False, autoflush=False, bind=bind, expire_on_commit=False)
        db = session_cls()
    else:
        db = SessionLocal()
    try:
        process_document_record(
            db,
            document_id,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            index_vectors=index_vectors,
            index_manager=index_manager,
        )
    finally:
        db.close()
