"""PDF extraction and text normalization powered by PyMuPDF."""

from dataclasses import dataclass, field
import re
import unicodedata
from pathlib import Path
from typing import Any

try:
    import pymupdf  # PyMuPDF >= 1.24 canonical import
except ImportError:  # pragma: no cover
    import fitz as pymupdf  # type: ignore[no-redef]


class PDFExtractionError(Exception):
    """Raised when a PDF cannot be parsed, is encrypted, corrupted, or contains no text."""


@dataclass
class ExtractedPage:
    page_number: int  # 1-indexed
    text: str
    char_count: int


@dataclass
class ExtractedDocument:
    pages: list[ExtractedPage]
    page_count: int
    non_empty_pages: int
    total_chars: int
    metadata: dict[str, Any] = field(default_factory=dict)


# Precompiled regexes for deterministic, fast normalization
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HYPHEN_WRAP_RE = re.compile(r"([A-Za-z])-\s*\n\s*([a-z])")
_HORIZONTAL_SPACE_RE = re.compile(r"[ \t\f\v]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_TRAILING_SPACE_RE = re.compile(r" +\n")
_LEADING_SPACE_RE = re.compile(r"\n +")


def normalize_text(raw_text: str) -> str:
    """Normalize PDF-extracted text while preserving clean paragraph boundaries."""
    if not raw_text:
        return ""

    text = unicodedata.normalize("NFC", raw_text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    text = _CONTROL_CHARS_RE.sub("", text)

    # Rejoin hyphenated line-wrapped words (e.g., "architec-\nture" -> "architecture")
    text = _HYPHEN_WRAP_RE.sub(r"\1\2", text)

    # Normalize horizontal whitespace and line endings
    text = _HORIZONTAL_SPACE_RE.sub(" ", text)
    text = _TRAILING_SPACE_RE.sub("\n", text)
    text = _LEADING_SPACE_RE.sub("\n", text)
    text = _MULTI_NEWLINE_RE.sub("\n\n", text)

    # Join single soft line breaks within paragraphs while keeping double-newline breaks
    paragraphs: list[str] = []
    for block in text.split("\n\n"):
        cleaned_lines = [line.strip() for line in block.split("\n") if line.strip()]
        if not cleaned_lines:
            continue
        joined = " ".join(cleaned_lines)
        joined = _HORIZONTAL_SPACE_RE.sub(" ", joined).strip()
        if joined:
            paragraphs.append(joined)

    return "\n\n".join(paragraphs).strip()


def _clean_pdf_meta_value(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned if cleaned else None


def extract_pdf_pages(file_path: Path) -> ExtractedDocument:
    """Extract normalized page-level text and metadata from a PDF file using PyMuPDF."""
    if not file_path.exists() or not file_path.is_file():
        raise PDFExtractionError("Stored PDF file could not be found on disk.")

    try:
        doc = pymupdf.open(str(file_path))
    except Exception as exc:
        raise PDFExtractionError(
            "Unable to open PDF. The file may be corrupted or not a valid PDF document."
        ) from exc

    try:
        if doc.is_encrypted:
            raise PDFExtractionError(
                "This PDF is password-protected/encrypted. Please upload an unlocked PDF."
            )

        page_count = doc.page_count
        if page_count <= 0:
            raise PDFExtractionError("This PDF contains zero pages.")

        extracted_pages: list[ExtractedPage] = []
        total_chars = 0

        for idx in range(page_count):
            try:
                page = doc.load_page(idx)
                raw_text = page.get_text("text", sort=True)
            except Exception as exc:
                raise PDFExtractionError(
                    f"Failed while reading page {idx + 1}. The PDF may be corrupted."
                ) from exc

            normalized = normalize_text(raw_text)
            if normalized:
                char_len = len(normalized)
                total_chars += char_len
                extracted_pages.append(
                    ExtractedPage(
                        page_number=idx + 1,
                        text=normalized,
                        char_count=char_len,
                    )
                )

        if not extracted_pages or total_chars == 0:
            raise PDFExtractionError(
                "No extractable text found in this PDF. It may be empty or scanned (image-only)."
            )

        raw_meta = doc.metadata or {}
        metadata: dict[str, Any] = {
            "title": _clean_pdf_meta_value(raw_meta.get("title")),
            "author": _clean_pdf_meta_value(raw_meta.get("author")),
            "subject": _clean_pdf_meta_value(raw_meta.get("subject")),
            "creator": _clean_pdf_meta_value(raw_meta.get("creator")),
            "producer": _clean_pdf_meta_value(raw_meta.get("producer")),
            "page_count": page_count,
            "non_empty_pages": len(extracted_pages),
            "total_chars": total_chars,
            "extractor": f"pymupdf/{getattr(pymupdf, '__version__', 'unknown')}",
        }

        return ExtractedDocument(
            pages=extracted_pages,
            page_count=page_count,
            non_empty_pages=len(extracted_pages),
            total_chars=total_chars,
            metadata=metadata,
        )
    finally:
        doc.close()
