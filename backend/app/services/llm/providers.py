"""Concrete LLM provider implementations and explicit deterministic fallback."""

import time
from typing import Any

import httpx

from app.security.filters import redact_secrets
from app.services.llm.base import (
    BaseLLMProvider,
    LLMPatchOutput,
    LLMProviderError,
    LLMStructuredOutput,
    parse_structured_llm_json,
    parse_structured_patch_json,
)
from app.services.llm.prompts import SYSTEM_PROMPT, build_user_prompt

_PATCH_SYSTEM_PROMPT = """You are DevPilot's patch proposal module.
Given an investigation hypothesis, observed evidence, and the full contents of a candidate file:
1. Only propose a minimal, targeted fix if the evidence supports it. Otherwise set "can_propose": false.
2. Return the COMPLETE updated content of the target file in "proposed_code" (not a diff).
3. Respond ONLY with JSON matching:
{
  "can_propose": true | false,
  "file_path": "<relative repo file path>",
  "proposed_code": "<complete updated file text>",
  "explanation": "<why this change addresses the hypothesis>",
  "potential_risks": ["<concrete risks or edge cases>"],
  "reason_if_unavailable": "<reason if can_propose is false>"
}"""

_TRANSIENT_STATUS_CODES = frozenset({429, 502, 503, 504})


class DeterministicFallbackProvider(BaseLLMProvider):
    """Explicit placeholder indicating no external LLM API key is configured."""

    provider_name = "deterministic"
    model_name = "rule-based-ast-v1"

    def is_available(self) -> bool:
        return False

    def step(self, prompt_context: dict[str, Any]) -> LLMStructuredOutput:
        raise LLMProviderError(
            "No LLM API key configured; running in Deterministic Limited Analysis Mode."
        )


def _post_with_transient_retry(
    *,
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout_seconds: float,
    max_retries: int = 1,
) -> dict[str, Any]:
    """Send an HTTP POST JSON request with one bounded retry on transient 429/5xx capacity errors."""
    last_error: LLMProviderError | None = None

    for attempt in range(max_retries + 1):
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                response = client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            last_error = LLMProviderError(
                f"LLM request timed out after {timeout_seconds}s.",
                is_transient=True,
            )
            if attempt < max_retries:
                time.sleep(0.3)
                continue
            raise last_error from exc
        except httpx.HTTPError as exc:
            last_error = LLMProviderError(
                f"LLM HTTP transport error: {redact_secrets(str(exc))}",
                is_transient=True,
            )
            if attempt < max_retries:
                time.sleep(0.3)
                continue
            raise last_error from exc

        if response.status_code in _TRANSIENT_STATUS_CODES:
            last_error = LLMProviderError(
                f"Transient model capacity/availability error (HTTP {response.status_code}).",
                is_transient=True,
                status_code=response.status_code,
            )
            if attempt < max_retries:
                time.sleep(0.4)
                continue
            raise last_error

        if response.status_code >= 400:
            snippet = redact_secrets(response.text[:300].strip())
            raise LLMProviderError(
                f"LLM API returned HTTP {response.status_code}: {snippet}",
                is_transient=False,
                status_code=response.status_code,
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise LLMProviderError("LLM API response was not valid JSON.") from exc

        if not isinstance(data, dict):
            raise LLMProviderError("LLM API response JSON was not an object.")
        return data

    assert last_error is not None
    raise last_error


class OpenAICompatibleProvider(BaseLLMProvider):
    """Provider for OpenAI and OpenAI-compatible Chat Completions endpoints."""

    provider_name = "openai_compatible"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str = "",
        timeout_seconds: float = 30.0,
    ) -> None:
        self._api_key = api_key.strip()
        self.model_name = model.strip() or "gpt-4o-mini"
        root = (base_url.strip() or "https://api.openai.com/v1").rstrip("/")
        self._endpoint = f"{root}/chat/completions"
        self._timeout = timeout_seconds

    def is_available(self) -> bool:
        return bool(self._api_key)

    def step(self, prompt_context: dict[str, Any]) -> LLMStructuredOutput:
        payload = {
            "model": self.model_name,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_prompt(prompt_context)},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        data = _post_with_transient_retry(
            url=self._endpoint,
            headers=headers,
            payload=payload,
            timeout_seconds=self._timeout,
        )
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError("Unexpected OpenAI-compatible response structure.") from exc
        if not isinstance(content, str):
            raise LLMProviderError("Model message content was not text.")
        return parse_structured_llm_json(content)

    def propose_patch(self, patch_context: dict[str, Any]) -> LLMPatchOutput:
        import json

        payload = {
            "model": self.model_name,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": _PATCH_SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(patch_context, ensure_ascii=False, indent=2)},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        data = _post_with_transient_retry(
            url=self._endpoint,
            headers=headers,
            payload=payload,
            timeout_seconds=self._timeout,
        )
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError("Unexpected OpenAI-compatible patch response structure.") from exc
        if not isinstance(content, str):
            raise LLMProviderError("Model patch content was not text.")
        return parse_structured_patch_json(content)


class GeminiProvider(BaseLLMProvider):
    """Provider for Google Gemini generateContent REST API."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-2.5-flash",
        base_url: str = "",
        timeout_seconds: float = 30.0,
    ) -> None:
        self._api_key = api_key.strip()
        self.model_name = model.strip() or "gemini-2.5-flash"
        root = (base_url.strip() or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        self._endpoint = f"{root}/models/{self.model_name}:generateContent"
        self._timeout = timeout_seconds

    def is_available(self) -> bool:
        return bool(self._api_key)

    def step(self, prompt_context: dict[str, Any]) -> LLMStructuredOutput:
        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": build_user_prompt(prompt_context)}]}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        data = _post_with_transient_retry(
            url=self._endpoint,
            headers=headers,
            payload=payload,
            timeout_seconds=self._timeout,
        )
        try:
            content = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError("Unexpected Gemini API response structure.") from exc
        if not isinstance(content, str):
            raise LLMProviderError("Gemini response part did not contain text.")
        return parse_structured_llm_json(content)

    def propose_patch(self, patch_context: dict[str, Any]) -> LLMPatchOutput:
        import json

        payload = {
            "systemInstruction": {"parts": [{"text": _PATCH_SYSTEM_PROMPT}]},
            "contents": [
                {"role": "user", "parts": [{"text": json.dumps(patch_context, ensure_ascii=False, indent=2)}]}
            ],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
        }
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        data = _post_with_transient_retry(
            url=self._endpoint,
            headers=headers,
            payload=payload,
            timeout_seconds=self._timeout,
        )
        try:
            content = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError("Unexpected Gemini patch response structure.") from exc
        if not isinstance(content, str):
            raise LLMProviderError("Gemini patch part did not contain text.")
        return parse_structured_patch_json(content)


class AnthropicProvider(BaseLLMProvider):
    """Provider for Anthropic Messages REST API."""

    provider_name = "anthropic"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "claude-3-5-sonnet-latest",
        base_url: str = "",
        timeout_seconds: float = 30.0,
    ) -> None:
        self._api_key = api_key.strip()
        self.model_name = model.strip() or "claude-3-5-sonnet-latest"
        root = (base_url.strip() or "https://api.anthropic.com/v1").rstrip("/")
        self._endpoint = f"{root}/messages"
        self._timeout = timeout_seconds

    def is_available(self) -> bool:
        return bool(self._api_key)

    def step(self, prompt_context: dict[str, Any]) -> LLMStructuredOutput:
        payload = {
            "model": self.model_name,
            "max_tokens": 1200,
            "temperature": 0.1,
            "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": build_user_prompt(prompt_context)}],
        }
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        data = _post_with_transient_retry(
            url=self._endpoint,
            headers=headers,
            payload=payload,
            timeout_seconds=self._timeout,
        )
        try:
            content = data["content"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError("Unexpected Anthropic API response structure.") from exc
        if not isinstance(content, str):
            raise LLMProviderError("Anthropic response block did not contain text.")
        return parse_structured_llm_json(content)

    def propose_patch(self, patch_context: dict[str, Any]) -> LLMPatchOutput:
        import json

        payload = {
            "model": self.model_name,
            "max_tokens": 2000,
            "temperature": 0.1,
            "system": _PATCH_SYSTEM_PROMPT,
            "messages": [
                {"role": "user", "content": json.dumps(patch_context, ensure_ascii=False, indent=2)}
            ],
        }
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        data = _post_with_transient_retry(
            url=self._endpoint,
            headers=headers,
            payload=payload,
            timeout_seconds=self._timeout,
        )
        try:
            content = data["content"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError("Unexpected Anthropic patch response structure.") from exc
        if not isinstance(content, str):
            raise LLMProviderError("Anthropic patch block did not contain text.")
        return parse_structured_patch_json(content)
