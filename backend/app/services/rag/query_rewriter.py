"""Query rewriting service: conversational cleanup, term expansion, and optional Gemini rewrite."""

from dataclasses import dataclass
import logging
import re

from app.core.config import settings
from app.services.llm.gemini_client import GeminiClient, GeminiError, get_gemini_client

logger = logging.getLogger(__name__)

_FILLER_PREFIX_RE = re.compile(
    r"^(?:hey|hi|hello|please|can you|could you|would you|tell me|explain to me|"
    r"help me understand|i want to know|do you know|what can you tell me about|"
    r"give me details about|summarize)\s+",
    re.IGNORECASE,
)
_TRAILING_FILLER_RE = re.compile(r"\s+(?:please|thanks|thank you)[.?!]*$", re.IGNORECASE)

_ABBREVIATION_EXPANSIONS: dict[str, str] = {
    "rag": "RAG retrieval augmented generation",
    "llm": "LLM large language model",
    "db": "database",
    "api": "API endpoint",
    "jwt": "JWT token authentication",
    "pdf": "PDF document",
}


@dataclass
class RewrittenQuery:
    original: str
    rewritten: str
    method: str  # "none" | "rule_based" | "gemini"
    changed: bool


def rewrite_query_rule_based(question: str) -> RewrittenQuery:
    """Deterministic query normalization & domain abbreviation expansion (works offline)."""
    original = (question or "").strip()
    if not original:
        return RewrittenQuery(original="", rewritten="", method="none", changed=False)

    cleaned = original
    # Strip conversational filler prefixes iteratively (e.g., "please can you tell me ...")
    for _ in range(3):
        next_cleaned = _FILLER_PREFIX_RE.sub("", cleaned).strip()
        if next_cleaned == cleaned:
            break
        cleaned = next_cleaned
    cleaned = _TRAILING_FILLER_RE.sub("", cleaned).strip(" ?!.")

    # Expand standalone acronyms once to boost both BM25 & semantic recall
    tokens = cleaned.split()
    expanded_parts: list[str] = []
    seen_expansions: set[str] = set()
    for tok in tokens:
        bare = re.sub(r"[^a-zA-Z0-9]", "", tok).lower()
        if bare in _ABBREVIATION_EXPANSIONS and bare not in seen_expansions:
            expansion = _ABBREVIATION_EXPANSIONS[bare]
            # Avoid adding duplicate words already present in query
            new_words = [
                w for w in expansion.split() if w.lower() not in cleaned.lower()
            ]
            if new_words:
                expanded_parts.append(f"{tok} {' '.join(new_words)}")
            else:
                expanded_parts.append(tok)
            seen_expansions.add(bare)
        else:
            expanded_parts.append(tok)

    rewritten = " ".join(expanded_parts).strip() or original
    return RewrittenQuery(
        original=original,
        rewritten=rewritten,
        method="rule_based",
        changed=(rewritten.lower() != original.lower()),
    )


async def rewrite_query(
    question: str,
    *,
    use_llm: bool = True,
    gemini_client: GeminiClient | None = None,
) -> RewrittenQuery:
    """Rewrite a user question for higher retrieval recall (Gemini when configured, rule fallback)."""
    original = (question or "").strip()
    if not original:
        return RewrittenQuery(original="", rewritten="", method="none", changed=False)

    if use_llm and settings.is_gemini_configured:
        client = gemini_client or get_gemini_client()
        try:
            response = await client.generate(
                system_prompt=(
                    "Rewrite the user's question into a single concise, keyword-rich search query "
                    "optimized for document retrieval (semantic + BM25). "
                    "Output ONLY the rewritten query text with no quotes or explanations."
                ),
                user_prompt=original,
            )
            candidate = response.text.strip().strip('"').strip("'")
            if candidate and 2 <= len(candidate) <= 400:
                return RewrittenQuery(
                    original=original,
                    rewritten=candidate,
                    method="gemini",
                    changed=(candidate.lower() != original.lower()),
                )
        except GeminiError as exc:
            logger.warning("Gemini query rewrite unavailable, falling back to rules: %s", exc)

    return rewrite_query_rule_based(original)
