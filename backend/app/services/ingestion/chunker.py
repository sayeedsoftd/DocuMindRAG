"""Custom paragraph-aware and sentence-aware text chunker (no LangChain/LlamaIndex)."""

from dataclasses import dataclass, field
import re
from typing import Any

from app.services.ingestion.pdf_extractor import ExtractedPage

# Common abbreviations that should not trigger false sentence breaks
_ABBREVIATIONS = (
    "Mr.", "Mrs.", "Ms.", "Dr.", "Prof.", "Sr.", "Jr.", "vs.", "etc.",
    "e.g.", "i.e.", "Fig.", "No.", "Vol.", "Sec.", "Ch.", "Ref.", "al.",
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")
_WORD_RE = re.compile(r"\S+")


@dataclass
class TextUnit:
    text: str
    page_number: int
    kind: str  # "paragraph" | "sentence" | "segment"


@dataclass
class ChunkData:
    chunk_index: int
    content: str
    char_count: int
    token_count: int
    page_number: int
    page_start: int
    page_end: int
    metadata: dict[str, Any] = field(default_factory=dict)


def estimate_token_count(text: str) -> int:
    """Deterministic lightweight word/token count estimate without external tokenizer downloads."""
    words = _WORD_RE.findall(text)
    return max(1, len(words))


def split_into_sentences(text: str) -> list[str]:
    """Split a paragraph into sentences while avoiding breaks on common abbreviations."""
    stripped = text.strip()
    if not stripped:
        return []

    raw_parts = _SENTENCE_SPLIT_RE.split(stripped)
    merged: list[str] = []

    for part in raw_parts:
        candidate = part.strip()
        if not candidate:
            continue
        if merged and any(merged[-1].endswith(abbr) for abbr in _ABBREVIATIONS):
            merged[-1] = f"{merged[-1]} {candidate}"
        else:
            merged.append(candidate)

    return merged


def _split_long_text(text: str, max_len: int) -> list[str]:
    """Split an oversized sentence cleanly on whitespace, falling back to hard slices."""
    if len(text) <= max_len:
        return [text]

    words = text.split(" ")
    segments: list[str] = []
    current = ""

    for word in words:
        if len(word) > max_len:
            if current:
                segments.append(current)
                current = ""
            # Hard-wrap an unbroken token (e.g., very long URL)
            for start in range(0, len(word), max_len):
                segments.append(word[start : start + max_len])
            continue

        candidate = f"{current} {word}".strip() if current else word
        if len(candidate) <= max_len:
            current = candidate
        else:
            segments.append(current)
            current = word

    if current:
        segments.append(current)

    return segments


def _extract_overlap_tail(text: str, overlap_size: int) -> str:
    """Take up to overlap_size trailing chars aligned cleanly on a word boundary."""
    if overlap_size <= 0 or not text:
        return ""
    if len(text) <= overlap_size:
        return text.strip()

    raw_tail = text[-overlap_size:]
    first_space = raw_tail.find(" ")
    # Snap forward to next word boundary when possible so overlap never starts mid-word
    if 0 < first_space < len(raw_tail) - 1:
        aligned = raw_tail[first_space + 1 :].strip()
        if aligned:
            return aligned
    return raw_tail.strip()


def _build_units(pages: list[ExtractedPage], chunk_size: int) -> list[TextUnit]:
    """Decompose pages into paragraph/sentence/segment units respecting chunk_size."""
    units: list[TextUnit] = []

    for page in pages:
        paragraphs = [p.strip() for p in page.text.split("\n\n") if p.strip()]
        for paragraph in paragraphs:
            if len(paragraph) <= chunk_size:
                units.append(
                    TextUnit(text=paragraph, page_number=page.page_number, kind="paragraph")
                )
                continue

            # Paragraph exceeds chunk_size -> sentence-aware split
            sentences = split_into_sentences(paragraph)
            for sentence in sentences:
                if len(sentence) <= chunk_size:
                    units.append(
                        TextUnit(text=sentence, page_number=page.page_number, kind="sentence")
                    )
                else:
                    # Single sentence exceeds chunk_size -> word-boundary split
                    for segment in _split_long_text(sentence, chunk_size):
                        units.append(
                            TextUnit(text=segment, page_number=page.page_number, kind="segment")
                        )

    return units


def chunk_pages(
    pages: list[ExtractedPage],
    chunk_size: int = 512,
    chunk_overlap: int = 64,
) -> list[ChunkData]:
    """Produce overlapping, page-aware chunks from extracted PDF pages."""
    if chunk_size < 100:
        raise ValueError("chunk_size must be at least 100 characters.")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and strictly less than chunk_size.")

    units = _build_units(pages, chunk_size)
    if not units:
        return []

    chunks: list[ChunkData] = []
    current_parts: list[str] = []
    current_pages: list[int] = []
    current_len = 0

    def separator_for(unit_kind: str, prev_kind: str | None) -> str:
        if prev_kind is None:
            return ""
        return "\n\n" if unit_kind == "paragraph" and prev_kind == "paragraph" else " "

    def flush_chunk(next_overlap_seed: bool) -> tuple[str, int | None]:
        nonlocal current_parts, current_pages, current_len
        content = "".join(current_parts).strip()
        if not content:
            return "", None

        unique_pages = sorted(set(current_pages))
        page_start = unique_pages[0]
        page_end = unique_pages[-1]
        sentence_count = len(split_into_sentences(content))
        paragraph_count = len([p for p in content.split("\n\n") if p.strip()])

        chunks.append(
            ChunkData(
                chunk_index=len(chunks),
                content=content,
                char_count=len(content),
                token_count=estimate_token_count(content),
                page_number=page_start,
                page_start=page_start,
                page_end=page_end,
                metadata={
                    "page_start": page_start,
                    "page_end": page_end,
                    "source_pages": unique_pages,
                    "paragraph_count": paragraph_count,
                    "sentence_count": sentence_count,
                    "chunk_size_config": chunk_size,
                    "chunk_overlap_config": chunk_overlap,
                    "strategy": "paragraph_sentence_overlap",
                },
            )
        )

        overlap_text = _extract_overlap_tail(content, chunk_overlap) if next_overlap_seed else ""
        overlap_page = page_end if overlap_text else None
        current_parts = []
        current_pages = []
        current_len = 0
        return overlap_text, overlap_page

    prev_kind: str | None = None
    for unit in units:
        sep = separator_for(unit.kind, prev_kind)
        projected = current_len + len(sep) + len(unit.text)

        if current_parts and projected > chunk_size:
            overlap_text, overlap_page = flush_chunk(next_overlap_seed=True)
            if overlap_text and len(overlap_text) + 1 + len(unit.text) <= chunk_size:
                current_parts.append(overlap_text)
                current_len = len(overlap_text)
                if overlap_page is not None:
                    current_pages.append(overlap_page)
                sep = " "
            else:
                sep = ""

        current_parts.append(f"{sep}{unit.text}")
        current_len += len(sep) + len(unit.text)
        current_pages.append(unit.page_number)
        prev_kind = unit.kind

    if current_parts:
        flush_chunk(next_overlap_seed=False)

    return chunks
