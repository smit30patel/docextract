"""A deterministic, offline LLMClient for tests, CI and running without an API key.

structured() returns an object that satisfies the schema's shape with empty values
(or whatever canned response was registered), so the rest of the pipeline can run.
"""

import json
from typing import Any

from app.llm.base import LLMResult


def _empty_for(schema: dict[str, Any]) -> Any:
    t = schema.get("type")
    if isinstance(t, list):  # e.g. ["string", "null"]
        return None if "null" in t else _empty_for({**schema, "type": t[0]})
    if "anyOf" in schema:
        return None
    if t == "object":
        return {k: _empty_for(v) for k, v in schema.get("properties", {}).items()}
    if t == "array":
        return []
    if t in ("number", "integer"):
        return 0
    if t == "boolean":
        return False
    if t == "string":
        return ""
    return None


class FakeClient:
    provider = "fake"

    def __init__(self, model: str = "fake-model", canned: dict[str, Any] | None = None):
        self.model = model
        self.canned = canned
        self.calls: list[dict[str, Any]] = []

    def _result(self, text: str, prompt: str) -> LLMResult:
        return LLMResult(
            provider=self.provider,
            model=self.model,
            text=text,
            input_tokens=len(prompt) // 4,
            output_tokens=len(text) // 4,
            latency_ms=0,
            cost_usd=0.0,
        )

    def complete(self, system: str, prompt: str, max_tokens: int = 4096) -> LLMResult:
        self.calls.append({"system": system, "prompt": prompt})
        return self._result("ok", prompt)

    def structured(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        schema_name: str = "result",
        max_tokens: int = 8192,
        images: list[bytes] | None = None,
    ) -> LLMResult:
        self.calls.append(
            {"system": system, "prompt": prompt, "schema": schema, "images": len(images or [])}
        )
        parsed = self.canned if self.canned is not None else _empty_for(schema)
        result = self._result(json.dumps(parsed), prompt)
        result.parsed = parsed
        return result
