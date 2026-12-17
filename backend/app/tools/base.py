"""Explicit tool interface and allowlisted registry for DevPilot agents."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.config import Settings


class UnregisteredToolError(Exception):
    """Raised when an agent attempts to invoke a tool that is not registered."""


@dataclass(frozen=True)
class ToolExecutionContext:
    """Validated workspace context passed to registered read-only tools."""

    project_id: str
    repo_root: Path
    settings: Settings


@dataclass
class ToolResult:
    """Structured output returned by a registered tool."""

    tool_name: str
    success: bool
    summary: str
    file_path: str | None = None
    data: dict[str, Any] = field(default_factory=dict)


class BaseTool(ABC):
    """Abstract base class for explicitly registered backend tools."""

    name: str
    description: str

    @abstractmethod
    def execute(self, context: ToolExecutionContext, **kwargs: Any) -> ToolResult:
        """Execute the tool strictly within the validated ToolExecutionContext."""


class ToolRegistry:
    """Allowlisted registry controlling which tools agents are permitted to call."""

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        """Register a tool instance by its unique name."""
        self._tools[tool.name] = tool

    def list_tools(self) -> list[str]:
        """Return names of all registered tools."""
        return sorted(self._tools.keys())

    def get(self, name: str) -> BaseTool:
        """Fetch a registered tool or raise UnregisteredToolError."""
        tool = self._tools.get(name)
        if tool is None:
            raise UnregisteredToolError(f"Tool '{name}' is not registered or permitted.")
        return tool

    def invoke(self, name: str, context: ToolExecutionContext, **kwargs: Any) -> ToolResult:
        """Invoke a registered tool strictly through the allowlist."""
        tool = self.get(name)
        return tool.execute(context, **kwargs)
