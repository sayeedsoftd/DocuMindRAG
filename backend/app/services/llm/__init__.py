"""Google Gemini API client and grounded RAG prompt builder."""

from app.services.llm.gemini_client import (
    GeminiClient,
    GeminiConfigError,
    GeminiError,
    GeminiGenerationError,
    GeminiRateLimitError,
    GeminiResponse,
    GeminiTimeoutError,
    get_gemini_client,
)
from app.services.llm.prompt_builder import RAG_SYSTEM_PROMPT, build_rag_user_prompt

__all__ = [
    "GeminiClient",
    "GeminiConfigError",
    "GeminiError",
    "GeminiGenerationError",
    "GeminiRateLimitError",
    "GeminiResponse",
    "GeminiTimeoutError",
    "RAG_SYSTEM_PROMPT",
    "build_rag_user_prompt",
    "get_gemini_client",
]
