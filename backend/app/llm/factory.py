"""Pick an LLM provider from the environment."""

from app.config import Settings, get_settings
from app.llm.base import LLMClient, LLMError


def get_llm_client(settings: Settings | None = None) -> LLMClient:
    s = settings or get_settings()
    provider = s.llm_provider.lower()
    model = s.resolved_model

    if provider == "anthropic":
        from app.llm.anthropic_client import AnthropicClient

        return AnthropicClient(model, s.anthropic_api_key, s.llm_timeout_s, s.llm_max_retries)
    if provider == "openai":
        from app.llm.openai_client import OpenAIClient

        return OpenAIClient(model, s.openai_api_key, s.llm_timeout_s, s.llm_max_retries)
    if provider == "fake":
        from app.llm.fake_client import FakeClient

        return FakeClient(model)
    raise LLMError(f"Unknown LLM_PROVIDER {s.llm_provider!r} (use anthropic, openai or fake)")
