"""
Google Gemini LLM adapter implementing LLMProvider.
Retries transient rate-limit and network errors with exponential backoff.
"""

from __future__ import annotations

import os
import re
import time

from google import genai
from google.genai import types

from atena.adapters.logger import get_logger, redact_secrets
from atena.domain.ports import LLMProvider

logger = get_logger(__name__)


class GeminiLLMAdapter(LLMProvider):
    """Decouples domain services from the Google GenAI SDK."""

    def __init__(self, model_name: str = "gemini-2.5-flash", min_interval_seconds: float = 0.0) -> None:
        self.api_key = os.getenv("GEMINI_API_KEY")
        self.client = genai.Client(api_key=self.api_key) if self.api_key else None
        if not self.client:
            logger.warning("GEMINI_API_KEY missing in .env; LLM reasoning features are disabled.")
        self.model_name = model_name
        self._min_interval_seconds = max(0.0, float(min_interval_seconds))
        self._last_call_ts = 0.0

    @staticmethod
    def _extract_retry_delay(exc_text: str) -> float | None:
        match = re.search(r"retry in ([0-9]+(?:\.[0-9]+)?)s|retryDelay['\"]?:\s*['\"]([0-9]+(?:\.[0-9]+)?)s", exc_text)
        if not match:
            return None
        val = match.group(1) or match.group(2)
        return float(val)

    def generate(self, prompt: str, system_instruction: str = "", max_retries: int = 4) -> str:
        """Generate text with exponential backoff on transient API failures."""
        if not self.client:
            raise RuntimeError("GEMINI_API_KEY is not configured in .env.")

        config = types.GenerateContentConfig(
            system_instruction=system_instruction if system_instruction else None
        )

        delay = 2.0
        for attempt in range(max_retries):
            if self._min_interval_seconds > 0.0 and self._last_call_ts > 0.0:
                elapsed = time.monotonic() - self._last_call_ts
                if elapsed < self._min_interval_seconds:
                    time.sleep(self._min_interval_seconds - elapsed)
            try:
                self._last_call_ts = time.monotonic()
                response = self.client.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=config,
                )
                return response.text or ""
            except Exception as exc:
                exc_text = redact_secrets(str(exc))
                logger.warning("Gemini attempt %d/%d failed: %s", attempt + 1, max_retries, exc_text)
                if "PerDay" in exc_text or "daily" in exc_text.lower():
                    raise RuntimeError(f"Gemini daily quota exhausted: {exc_text}") from exc
                if attempt < max_retries - 1:
                    retry_hint = self._extract_retry_delay(exc_text)
                    wait_s = min(65.0, retry_hint + 1.5) if retry_hint is not None else delay
                    time.sleep(wait_s)
                    delay *= 2
                else:
                    logger.error("Gemini inference failed permanently: %s", exc_text)
                    raise RuntimeError(f"Gemini inference error: {exc_text}") from exc
        return ""
