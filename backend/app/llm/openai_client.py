"""OpenAI implementation of LLMClient."""

import base64
import json
import time
from typing import Any

import openai

from app.llm.base import LLMError, LLMRefusal, LLMResult
from app.llm.cost import estimate_cost


class OpenAIClient:
    provider = "openai"

    def __init__(self, model: str, api_key: str, timeout_s: float = 60.0, max_retries: int = 3):
        if not api_key:
            raise LLMError("OPENAI_API_KEY is not set")
        self.model = model
        # The SDK retries connection errors, 408/409/429 and 5xx with exponential backoff.
        self._client = openai.OpenAI(api_key=api_key, timeout=timeout_s, max_retries=max_retries)

    def _call(
        self,
        system: str,
        prompt: str,
        max_tokens: int,
        response_format: Any = None,
        images: list[bytes] | None = None,
    ):
        start = time.perf_counter()
        user: Any = prompt
        if images:
            user = [
                {
                    "type": "image_url",
                    "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(i).decode()},
                }
                for i in images
            ] + [{"type": "text", "text": prompt}]
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_completion_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if response_format is not None:
            kwargs["response_format"] = response_format
        try:
            response = self._client.chat.completions.create(**kwargs)
        except openai.OpenAIError as exc:
            raise LLMError(f"OpenAI call failed: {exc}") from exc
        latency_ms = int((time.perf_counter() - start) * 1000)

        choice = response.choices[0]
        if getattr(choice.message, "refusal", None):
            raise LLMRefusal("The model declined this request")
        if choice.finish_reason == "length":
            raise LLMError("The model hit max tokens before finishing")

        usage = response.usage
        in_tok = usage.prompt_tokens if usage else 0
        out_tok = usage.completion_tokens if usage else 0
        return LLMResult(
            provider=self.provider,
            model=self.model,
            text=choice.message.content or "",
            input_tokens=in_tok,
            output_tokens=out_tok,
            latency_ms=latency_ms,
            cost_usd=estimate_cost(self.model, in_tok, out_tok),
        )

    def complete(self, system: str, prompt: str, max_tokens: int = 4096) -> LLMResult:
        return self._call(system, prompt, max_tokens)

    def structured(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        schema_name: str = "result",
        max_tokens: int = 8192,
        images: list[bytes] | None = None,
    ) -> LLMResult:
        response_format = {
            "type": "json_schema",
            "json_schema": {"name": schema_name, "schema": schema, "strict": True},
        }
        result = self._call(system, prompt, max_tokens, response_format, images)
        try:
            result.parsed = json.loads(result.text)
        except json.JSONDecodeError as exc:
            raise LLMError(f"Model returned invalid JSON: {exc}") from exc
        return result
