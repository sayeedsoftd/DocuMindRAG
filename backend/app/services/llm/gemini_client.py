"""Async Google Gemini API client using the official google-genai SDK."""

import asyncio
from dataclasses import dataclass, field
import logging
import random
from typing import Any, Awaitable, Callable

from app.core.config import settings

logger = logging.getLogger(__name__)


class GeminiError(Exception):
    """Base error for Google Gemini API integration."""


class GeminiConfigError(GeminiError):
    """Raised when GEMINI_API_KEY is missing or unconfigured."""


class GeminiRateLimitError(GeminiError):
    """Raised when Gemini returns HTTP 429 / RESOURCE_EXHAUSTED after retries."""


class GeminiTimeoutError(GeminiError):
    """Raised when Gemini generation exceeds the configured timeout."""


class GeminiGenerationError(GeminiError):
    """Raised on upstream Gemini failures or empty responses."""


@dataclass
class GeminiResponse:
    text: str
    model: str
    token_usage: dict[str, int] = field(default_factory=dict)


def _classify_error_status(exc: Exception) -> tuple[bool, bool]:
    """Return (is_rate_limit, is_transient_retryable) by inspecting SDK exception details."""
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    msg = str(exc).upper()

    is_rate_limit = (
        code == 429
        or "429" in msg
        or "RESOURCE_EXHAUSTED" in msg
        or "RATE LIMIT" in msg
        or "QUOTA" in msg
    )
    is_transient = is_rate_limit or (
        code in {500, 502, 503, 504}
        or any(tok in msg for tok in ("UNAVAILABLE", "INTERNAL", "DEADLINE_EXCEEDED", "TIMEOUT"))
    )
    return is_rate_limit, is_transient


def _extract_token_usage(response: Any) -> dict[str, int]:
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return {}
    result: dict[str, int] = {}
    prompt_tokens = getattr(usage, "prompt_token_count", None)
    completion_tokens = getattr(usage, "candidates_token_count", None)
    total_tokens = getattr(usage, "total_token_count", None)
    if prompt_tokens is not None:
        result["prompt_tokens"] = int(prompt_tokens)
    if completion_tokens is not None:
        result["completion_tokens"] = int(completion_tokens)
    if total_tokens is not None:
        result["total_tokens"] = int(total_tokens)
    return result


class GeminiClient:
    """Async Gemini client with timeouts, exponential backoff retries, and clean error mapping."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        generate_fn: Callable[[str, str, str], Awaitable[GeminiResponse]] | None = None,
    ) -> None:
        self._api_key = api_key if api_key is not None else settings.gemini_api_key
        self.model = model or settings.gemini_model
        self.timeout_seconds = float(
            timeout_seconds if timeout_seconds is not None else settings.gemini_timeout_seconds
        )
        self.max_retries = max(
            1, int(max_retries if max_retries is not None else settings.gemini_max_retries)
        )
        self.temperature = float(
            temperature if temperature is not None else settings.gemini_temperature
        )
        self.max_output_tokens = int(
            max_output_tokens if max_output_tokens is not None else settings.gemini_max_output_tokens
        )
        self._generate_fn = generate_fn
        self._sdk_client = None

    def _ensure_api_key(self) -> str:
        key = (self._api_key or "").strip()
        if not key:
            raise GeminiConfigError(
                "GEMINI_API_KEY is not configured in the backend environment. "
                "Add GEMINI_API_KEY to backend/.env to enable Gemini answer generation."
            )
        return key

    def _get_sdk_client(self):
        if self._sdk_client is not None:
            return self._sdk_client
        key = self._ensure_api_key()
        from google import genai

        self._sdk_client = genai.Client(api_key=key)
        return self._sdk_client

    async def _call_sdk_once(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str,
    ) -> GeminiResponse:
        if self._generate_fn is not None:
            return await self._generate_fn(system_prompt, user_prompt, model)

        from google.genai import types

        client = self._get_sdk_client()
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=self.temperature,
            max_output_tokens=self.max_output_tokens,
        )
        response = await client.aio.models.generate_content(
            model=model,
            contents=user_prompt,
            config=config,
        )
        text = (getattr(response, "text", None) or "").strip()
        if not text:
            raise GeminiGenerationError("Gemini returned an empty response.")

        return GeminiResponse(
            text=text,
            model=model,
            token_usage=_extract_token_usage(response),
        )

    async def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str | None = None,
    ) -> GeminiResponse:
        """Generate an answer asynchronously with timeout and exponential-backoff retries."""
        target_model = (model or self.model).strip()

        # Fail fast if API key missing (unless an injected test generate_fn is used)
        if self._generate_fn is None:
            self._ensure_api_key()

        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                return await asyncio.wait_for(
                    self._call_sdk_once(
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        model=target_model,
                    ),
                    timeout=self.timeout_seconds,
                )
            except GeminiConfigError:
                raise
            except (asyncio.TimeoutError, TimeoutError) as exc:
                last_error = exc
                logger.warning(
                    "Gemini request timed out (attempt %d/%d, timeout=%.1fs)",
                    attempt,
                    self.max_retries,
                    self.timeout_seconds,
                )
                if attempt == self.max_retries:
                    raise GeminiTimeoutError(
                        f"Gemini API timed out after {self.timeout_seconds:.0f}s."
                    ) from exc
            except GeminiError as exc:
                is_rate_limit, is_transient = _classify_error_status(exc)
                last_error = exc
                if not is_transient or attempt == self.max_retries:
                    if is_rate_limit:
                        raise GeminiRateLimitError(
                            "Gemini API rate limit reached. Please wait a moment and try again."
                        ) from exc
                    raise
            except Exception as exc:
                is_rate_limit, is_transient = _classify_error_status(exc)
                last_error = exc
                logger.warning(
                    "Gemini call error (attempt %d/%d, rate_limit=%s, transient=%s): %s",
                    attempt,
                    self.max_retries,
                    is_rate_limit,
                    is_transient,
                    exc,
                )
                if not is_transient or attempt == self.max_retries:
                    if is_rate_limit:
                        raise GeminiRateLimitError(
                            "Gemini API rate limit reached. Please wait a moment and try again."
                        ) from exc
                    raise GeminiGenerationError(
                        "Failed to generate an answer from the Gemini API."
                    ) from exc

            # Exponential backoff with small jitter before retrying transient errors
            delay = min(8.0, (0.5 * (2 ** (attempt - 1)))) + random.uniform(0.0, 0.25)
            await asyncio.sleep(delay)

        raise GeminiGenerationError(
            f"Gemini API failed after {self.max_retries} attempts."
        ) from last_error


_default_gemini_client: GeminiClient | None = None


def get_gemini_client() -> GeminiClient:
    global _default_gemini_client
    if _default_gemini_client is None:
        _default_gemini_client = GeminiClient()
    return _default_gemini_client
