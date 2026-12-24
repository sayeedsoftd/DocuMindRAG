"""Custom PDF document ingestion, normalization, and chunking engine (no LangChain)."""

from app.services.ingestion.chunker import ChunkData, chunk_pages, estimate_token_count
from app.services.ingestion.pdf_extractor import (
    ExtractedDocument,
    ExtractedPage,
    PDFExtractionError,
    extract_pdf_pages,
    normalize_text,
)
from app.services.ingestion.pipeline import process_document_background, process_document_record
from app.services.ingestion.storage import (
    FileValidationError,
    SavedUpload,
    delete_stored_file,
    resolve_stored_file,
    save_validated_pdf,
)

__all__ = [
    "ChunkData",
    "ExtractedDocument",
    "ExtractedPage",
    "FileValidationError",
    "PDFExtractionError",
    "SavedUpload",
    "chunk_pages",
    "delete_stored_file",
    "estimate_token_count",
    "extract_pdf_pages",
    "normalize_text",
    "process_document_background",
    "process_document_record",
    "resolve_stored_file",
    "save_validated_pdf",
]
