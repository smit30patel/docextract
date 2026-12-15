"""The provider-agnostic LLM interface.

Every provider client implements two methods:
  complete(system, prompt)              -> free text
  structured(system, prompt, schema)    -> a dict that matches the JSON Schema

Both return an LLMResult that carries token counts, cost and latency, so the
caller can log every call the same way no matter which provider ran it.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


class LLMError(Exception):
    """Any provider failure the caller should treat as 'this extraction failed'."""

    def __init__(self, message: str, calls: "list[LLMResult] | None" = None):
        super().__init__(message)
        self.calls = calls or []  # paid calls made before the failure (for cost logging)


class LLMRefusal(LLMError):
    """The model declined the request."""


@dataclass
class LLMResult:
    provider: str
    model: str
    text: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    cost_usd: float
    parsed: dict[str, Any] | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class LLMClient(Protocol):
    provider: str
    model: str

    def complete(self, system: str, prompt: str, max_tokens: int = 4096) -> LLMResult: ...

    def structured(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        schema_name: str = "result",
        max_tokens: int = 8192,
        images: list[bytes] | None = None,  # JPEG page images shown to the model
    ) -> LLMResult: ...
