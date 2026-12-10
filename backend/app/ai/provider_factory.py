from functools import lru_cache

from app.ai.base import AIProvider
from app.ai.ollama_provider import OllamaProvider
from app.core.config import Settings, get_settings


class ProviderNotAllowedError(RuntimeError):
    pass


def build_provider(settings: Settings) -> AIProvider:
    if settings.ai_provider == "ollama":
        provider: AIProvider = OllamaProvider(
            base_url=settings.resolved_ollama_base_url,
            model=settings.ollama_model,
            timeout_seconds=settings.ai_timeout,
            context_tokens=settings.ai_context_tokens,
            max_output_tokens=settings.ai_max_output_tokens,
            temperature=settings.ai_temperature,
            enable_thinking=settings.ai_enable_thinking,
            keep_alive=settings.ai_keep_alive,
        )
    else:  # pragma: no cover - guarded by the Settings Literal type
        raise ValueError(f"Unsupported AI provider: {settings.ai_provider}")

    if not provider.is_local and not settings.ai_allow_external_providers:
        raise ProviderNotAllowedError(
            f"Provider {provider.name!r} sends data outside this deployment; "
            "set AI_ALLOW_EXTERNAL_PROVIDERS=true to allow it"
        )
    return provider


@lru_cache
def get_ai_provider() -> AIProvider:
    return build_provider(get_settings())
