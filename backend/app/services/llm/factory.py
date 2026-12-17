"""Factory and FastAPI dependency for selecting the active LLM provider."""

from fastapi import Depends

from app.core.config import Settings, get_settings
from app.services.llm.base import BaseLLMProvider
from app.services.llm.providers import (
    AnthropicProvider,
    DeterministicFallbackProvider,
    GeminiProvider,
    OpenAICompatibleProvider,
)


def create_llm_provider(settings: Settings) -> BaseLLMProvider:
    """Instantiate the configured LLM provider or explicit deterministic fallback."""
    if not settings.llm_configured:
        return DeterministicFallbackProvider()

    provider_key = settings.llm_provider.strip().lower()
    model_lower = settings.llm_model.strip().lower()

    if provider_key == "gemini" or (not provider_key and model_lower.startswith("gemini")):
        return GeminiProvider(
            api_key=settings.llm_api_key,
            model=settings.llm_model or "gemini-2.5-flash",
            base_url=settings.llm_base_url,
            timeout_seconds=settings.llm_timeout_seconds,
        )

    if provider_key == "anthropic" or (not provider_key and model_lower.startswith("claude")):
        return AnthropicProvider(
            api_key=settings.llm_api_key,
            model=settings.llm_model or "claude-3-5-sonnet-latest",
            base_url=settings.llm_base_url,
            timeout_seconds=settings.llm_timeout_seconds,
        )

    return OpenAICompatibleProvider(
        api_key=settings.llm_api_key,
        model=settings.llm_model or "gpt-4o-mini",
        base_url=settings.llm_base_url,
        timeout_seconds=settings.llm_timeout_seconds,
    )


def get_llm_provider(settings: Settings = Depends(get_settings)) -> BaseLLMProvider:
    """FastAPI dependency returning the configured LLM provider (overridable in tests)."""
    return create_llm_provider(settings)
