"""Anthropic (Claude) implementation of LLMClient."""

import base64
import json
import time
from typing import Any

import anthropic
from anthropic.types import MessageParam, OutputConfigParam

from app.llm.base import LLMError, LLMRefusal, LLMResult
from app.llm.cost import estimate_cost


class AnthropicClient:
    provider = "anthropic"

    def __init__(self, model: str, api_key: str, timeout_s: float = 60.0, max_retries: int = 3):
        if not api_key:
            raise LLMError("ANTHROPIC_API_KEY is not set")
        self.model = model
        # The SDK retries connection errors, 408/409/429 and 5xx with exponential backoff.
        self._client = anthropic.Anthropic(
            api_key=api_key, timeout=timeout_s, max_retries=max_retries
        )

    def _call(
        self,
        system: str,
        prompt: str,
        max_tokens: int,
        output_config: OutputConfigParam,
        images: list[bytes] | None = None,
    ) -> LLMResult:
        content: list[Any] = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": base64.b64encode(img).decode(),
                },
            }
            for img in images or []
        ]
        content.append({"type": "text", "text": prompt})
        messages: list[MessageParam] = [{"role": "user", "content": content}]
        start = time.perf_counter()
        try:
            response = self._client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=messages,
                output_config=output_config,
            )
        except anthropic.APIError as exc:  # covers status, connection and timeout errors
            raise LLMError(f"Anthropic call failed: {exc}") from exc
        latency_ms = int((time.perf_counter() - start) * 1000)

        if response.stop_reason == "refusal":
            raise LLMRefusal("The model declined this request")
        if response.stop_reason == "max_tokens":
            raise LLMError("The model hit max_tokens before finishing")

        text = "".join(b.text for b in response.content if b.type == "text")
        usage = response.usage
        return LLMResult(
            provider=self.provider,
            model=self.model,
            text=text,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            latency_ms=latency_ms,
            cost_usd=estimate_cost(self.model, usage.input_tokens, usage.output_tokens),
        )

    def complete(self, system: str, prompt: str, max_tokens: int = 4096) -> LLMResult:
        return self._call(system, prompt, max_tokens, {"effort": "low"})

    def structured(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        schema_name: str = "result",
        max_tokens: int = 8192,
        images: list[bytes] | None = None,
    ) -> LLMResult:
        # Structured outputs: the API constrains the reply to valid JSON for this schema.
        result = self._call(
            system,
            prompt,
            max_tokens,
            {"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            images,
        )
        try:
            result.parsed = json.loads(result.text)
        except json.JSONDecodeError as exc:
            raise LLMError(f"Model returned invalid JSON: {exc}") from exc
        return result
