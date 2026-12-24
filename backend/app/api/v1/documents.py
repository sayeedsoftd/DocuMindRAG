import json
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_document
from app.core.config import settings
from app.core.exceptions import AppException
from app.db.session import get_db
from app.models.document import Document, DocumentStatus
from app.models.document_chunk import DocumentChunk
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.document import (
    DocumentChunkResponse,
    DocumentDetailResponse,
    DocumentResponse,
    DocumentStatsResponse,
    DocumentStatusResponse,
    DocumentUploadResponse,
    UploadFileIssue,
)
from app.services.ingestion import (
    FileValidationError,
    delete_stored_file,
    process_document_background,
    save_validated_pdf,
)
from app.services.settings_service import get_or_create_user_settings
from app.services.vector_store import get_index_manager

router = APIRouter()


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload one or more PDF documents for extraction and chunking",
)
async def upload_documents(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    chunk_size: Optional[int] = Form(default=None),
    chunk_overlap: Optional[int] = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not files:
        raise AppException("Please attach at least one PDF file.", code="NO_FILES", status_code=400)

    if len(files) > settings.max_files_per_upload:
        raise AppException(
            f"You can upload at most {settings.max_files_per_upload} PDF files at once.",
            code="TOO_MANY_FILES",
            status_code=400,
        )

    user_cfg = get_or_create_user_settings(db, current_user.id)
    effective_size = chunk_size if chunk_size is not None else user_cfg.chunk_size
    effective_overlap = chunk_overlap if chunk_overlap is not None else user_cfg.chunk_overlap

    if effective_size < 100 or effective_size > 4000:
        raise AppException(
            "chunk_size must be between 100 and 4000 characters.",
            code="INVALID_CHUNK_CONFIG",
            status_code=422,
        )
    if effective_overlap < 0 or effective_overlap >= effective_size:
        raise AppException(
            "chunk_overlap must be >= 0 and strictly less than chunk_size.",
            code="INVALID_CHUNK_CONFIG",
            status_code=422,
        )

    uploaded_docs: list[Document] = []
    duplicates: list[UploadFileIssue] = []
    rejected: list[UploadFileIssue] = []
    seen_hashes_in_batch: dict[str, str] = {}
    bind = db.get_bind()

    for upload in files:
        display_name = (upload.filename or "document.pdf").strip()
        try:
            saved = await save_validated_pdf(upload, current_user.id)
        except FileValidationError as exc:
            rejected.append(
                UploadFileIssue(filename=display_name, reason=exc.message, code=exc.code)
            )
            continue

        # Detect duplicates both within this upload batch and against existing user documents
        if saved.file_hash in seen_hashes_in_batch:
            delete_stored_file(saved.relative_path)
            duplicates.append(
                UploadFileIssue(
                    filename=saved.original_filename,
                    reason="Duplicate file included multiple times in this upload batch.",
                    code="DUPLICATE_DOCUMENT",
                    existing_document_id=seen_hashes_in_batch[saved.file_hash],
                )
            )
            continue

        existing = db.execute(
            select(Document).where(
                Document.user_id == current_user.id,
                Document.file_hash == saved.file_hash,
            )
        ).scalar_one_or_none()
        if existing is not None:
            delete_stored_file(saved.relative_path)
            duplicates.append(
                UploadFileIssue(
                    filename=saved.original_filename,
                    reason=f"Already uploaded as '{existing.original_filename}'.",
                    code="DUPLICATE_DOCUMENT",
                    existing_document_id=existing.id,
                )
            )
            continue

        doc = Document(
            user_id=current_user.id,
            filename=saved.stored_filename,
            original_filename=saved.original_filename,
            file_path=saved.relative_path,
            mime_type=saved.mime_type,
            file_size_bytes=saved.file_size_bytes,
            file_hash=saved.file_hash,
            status=DocumentStatus.PENDING.value,
            chunk_count=0,
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)

        seen_hashes_in_batch[saved.file_hash] = doc.id
        uploaded_docs.append(doc)

        background_tasks.add_task(
            process_document_background,
            doc.id,
            chunk_size=effective_size,
            chunk_overlap=effective_overlap,
            bind=bind,
        )

    parts = []
    if uploaded_docs:
        parts.append(f"{len(uploaded_docs)} uploaded for processing")
    if duplicates:
        parts.append(f"{len(duplicates)} duplicate(s) skipped")
    if rejected:
        parts.append(f"{len(rejected)} rejected")
    summary_message = ", ".join(parts).capitalize() + "." if parts else "No files processed."

    response_payload = DocumentUploadResponse(
        uploaded=[DocumentResponse.model_validate(d) for d in uploaded_docs],
        duplicates=duplicates,
        rejected=rejected,
        message=summary_message,
    )

    if not uploaded_docs:
        http_status = (
            status.HTTP_409_CONFLICT
            if duplicates and not rejected
            else status.HTTP_400_BAD_REQUEST
        )
        return JSONResponse(status_code=http_status, content=response_payload.model_dump(mode="json"))

    return response_payload


@router.get(
    "/stats",
    response_model=DocumentStatsResponse,
    summary="Aggregate document statistics for the authenticated user",
)
def get_document_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(
            Document.status,
            func.count(Document.id),
            func.coalesce(func.sum(Document.page_count), 0),
            func.coalesce(func.sum(Document.chunk_count), 0),
            func.coalesce(func.sum(Document.file_size_bytes), 0),
        )
        .where(Document.user_id == current_user.id)
        .group_by(Document.status)
    ).all()

    counts = {s.value: 0 for s in DocumentStatus}
    total_pages = 0
    total_chunks = 0
    total_size = 0

    for status_val, cnt, pages, chunks, size_bytes in rows:
        counts[status_val] = int(cnt)
        total_pages += int(pages or 0)
        total_chunks += int(chunks or 0)
        total_size += int(size_bytes or 0)

    return DocumentStatsResponse(
        total_documents=sum(counts.values()),
        pending_documents=counts[DocumentStatus.PENDING.value],
        processing_documents=counts[DocumentStatus.PROCESSING.value],
        processed_documents=counts[DocumentStatus.PROCESSED.value],
        indexed_documents=counts[DocumentStatus.INDEXED.value],
        failed_documents=counts[DocumentStatus.FAILED.value],
        total_pages=total_pages,
        total_chunks=total_chunks,
        total_size_bytes=total_size,
    )


@router.get(
    "",
    response_model=list[DocumentResponse],
    summary="List current user's documents with optional search and status filter",
)
def list_documents(
    search: Optional[str] = Query(default=None, max_length=200),
    doc_status: Optional[str] = Query(default=None, alias="status", max_length=32),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Document).where(Document.user_id == current_user.id)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(Document.original_filename.ilike(pattern))

    if doc_status and doc_status.strip().lower() not in {"", "all"}:
        stmt = stmt.where(Document.status == doc_status.strip().lower())

    stmt = stmt.order_by(Document.created_at.desc())
    docs = db.execute(stmt).scalars().all()
    return [DocumentResponse.model_validate(doc) for doc in docs]


@router.get(
    "/{document_id}/status",
    response_model=DocumentStatusResponse,
    summary="Get processing status for an owned document",
)
def get_document_status(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_owned_document(document_id, db, current_user)
    return DocumentStatusResponse.model_validate(doc)


@router.get(
    "/{document_id}",
    response_model=DocumentDetailResponse,
    summary="Get document metadata and paginated extracted chunks",
)
def get_document(
    document_id: str,
    include_chunks: bool = Query(default=True),
    chunk_offset: int = Query(default=0, ge=0),
    chunk_limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_owned_document(document_id, db, current_user)

    parsed_metadata = None
    if doc.metadata_json:
        try:
            parsed_metadata = json.loads(doc.metadata_json)
        except json.JSONDecodeError:
            parsed_metadata = None

    chunk_items: list[DocumentChunkResponse] = []
    if include_chunks:
        chunks = db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == doc.id)
            .order_by(DocumentChunk.chunk_index.asc())
            .offset(chunk_offset)
            .limit(chunk_limit)
        ).scalars().all()
        chunk_items = [DocumentChunkResponse.model_validate(c) for c in chunks]

    base_data = DocumentResponse.model_validate(doc).model_dump()
    return DocumentDetailResponse(
        **base_data,
        metadata=parsed_metadata,
        chunks=chunk_items,
        total_chunks=doc.chunk_count,
        chunk_offset=chunk_offset,
        chunk_limit=chunk_limit,
    )


@router.delete(
    "/{document_id}",
    response_model=MessageResponse,
    summary="Delete an owned document, its stored PDF file, and all chunks",
)
def delete_document(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_owned_document(document_id, db, current_user)
    stored_path = doc.file_path
    display_name = doc.original_filename
    owner_id = doc.user_id

    # Remove vectors from user's FAISS index & metadata store before deleting DB rows
    removed_vectors = get_index_manager().delete_document_vectors(owner_id, document_id)

    db.delete(doc)
    db.commit()

    # Best-effort file cleanup strictly within upload_dir
    delete_stored_file(stored_path)

    return MessageResponse(
        message=f"Deleted '{display_name}', all extracted chunks, and {removed_vectors} vector(s)."
    )
