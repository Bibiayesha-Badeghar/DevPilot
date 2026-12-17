"""Base interfaces and structured output schemas for LLM providers."""

import json
import re
from abc import ABC, abstractmethod
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError


class LLMProviderError(Exception):
    """Raised when an external LLM API call fails, times out, or returns invalid output."""

    def __init__(
        self,
        message: str,
        *,
        is_transient: bool = False,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.is_transient = is_transient
        self.status_code = status_code


class LLMToolRequest(BaseModel):
    """Structured tool invocation proposed by the model (validated by backend ToolRegistry)."""

    tool_name: str = Field(..., min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)
    reason: str = Field(default="", max_length=500)


class LLMStructuredOutput(BaseModel):
    """Structured JSON decision returned by an LLM provider."""

    action: Literal["call_tool", "conclude"]
    tool_request: LLMToolRequest | None = None
    hypothesis: str | None = None
    confidence_level: Literal["insufficient", "low", "medium", "high"] = "insufficient"
    confidence_explanation: str = ""
    confirmed_facts: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    relevant_files: list[str] = Field(default_factory=list)


class LLMPatchOutput(BaseModel):
    """Structured patch proposal returned by an LLM provider."""

    can_propose: bool = False
    file_path: str | None = None
    proposed_code: str = ""
    explanation: str = ""
    potential_risks: list[str] = Field(default_factory=list)
    reason_if_unavailable: str = ""


def _extract_json_dict(raw_text: str) -> dict[str, Any]:
    """Extract a JSON object from model text, stripping markdown code fences if present."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise LLMProviderError("Model output did not contain valid JSON.")
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise LLMProviderError(f"Model returned malformed JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise LLMProviderError("Model output JSON was not an object.")
    return parsed


def parse_structured_llm_json(raw_text: str) -> LLMStructuredOutput:
    """Extract and validate a JSON object from model text into LLMStructuredOutput."""
    parsed = _extract_json_dict(raw_text)
    try:
        return LLMStructuredOutput.model_validate(parsed)
    except ValidationError as exc:
        raise LLMProviderError(f"Model JSON did not match investigation schema: {exc}") from exc


def parse_structured_patch_json(raw_text: str) -> LLMPatchOutput:
    """Extract and validate a JSON object from model text into LLMPatchOutput."""
    parsed = _extract_json_dict(raw_text)
    try:
        return LLMPatchOutput.model_validate(parsed)
    except ValidationError as exc:
        raise LLMProviderError(f"Model JSON did not match patch schema: {exc}") from exc


class BaseLLMProvider(ABC):
    """Provider-agnostic interface for structured investigation reasoning."""

    provider_name: str
    model_name: str

    @abstractmethod
    def is_available(self) -> bool:
        """Return True when an external API-backed LLM is configured and ready."""

    @abstractmethod
    def step(self, prompt_context: dict[str, Any]) -> LLMStructuredOutput:
        """Produce the next structured tool request or investigation conclusion."""

    def propose_patch(self, patch_context: dict[str, Any]) -> LLMPatchOutput:
        """Produce a structured patch proposal (optional for test doubles)."""
        raise LLMProviderError("Patch generation is not supported by this LLM provider.")
