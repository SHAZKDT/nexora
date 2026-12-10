"""OllamaProvider tests against a stubbed HTTP transport (no model needed)."""

import json

import httpx
import pytest

from app.ai.base import AIProviderError, ChatMessage, GenerationOptions
from app.ai.ollama_provider import OllamaProvider
from app.ai.provider_factory import ProviderNotAllowedError, build_provider
from app.core.config import Settings


def make_provider(handler) -> OllamaProvider:
    return OllamaProvider(
        base_url="http://ollama:11434",
        model="qwen3:8b",
        timeout_seconds=5,
        context_tokens=4096,
        max_output_tokens=256,
        temperature=0.1,
        transport=httpx.MockTransport(handler),
    )


def test_chat_sends_limits_and_parses_response() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        assert request.url.path == "/api/chat"
        return httpx.Response(
            200,
            json={
                "model": "qwen3:8b",
                "message": {"role": "assistant", "content": "hi"},
                "prompt_eval_count": 12,
                "eval_count": 3,
            },
        )

    resp = make_provider(handler).chat(
        [ChatMessage("system", "be brief"), ChatMessage("user", "hello")],
        GenerationOptions(max_output_tokens=64, json_schema={"type": "object"}),
    )
    assert resp.content == "hi" and resp.prompt_tokens == 12 and resp.completion_tokens == 3
    assert captured["stream"] is False
    assert captured["think"] is False
    assert captured["options"] == {"temperature": 0.1, "num_predict": 64, "num_ctx": 4096}
    assert captured["format"] == {"type": "object"}
    assert captured["messages"][1] == {"role": "user", "content": "hello"}


def test_chat_raises_on_http_error() -> None:
    provider = make_provider(lambda r: httpx.Response(404, json={"error": "model not found"}))
    with pytest.raises(AIProviderError, match="404"):
        provider.chat([ChatMessage("user", "x")])


def test_chat_raises_when_unreachable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(AIProviderError, match="request failed"):
        make_provider(handler).chat([ChatMessage("user", "x")])


def test_health_reports_missing_model() -> None:
    provider = make_provider(lambda r: httpx.Response(200, json={"models": [{"name": "llama3.2:3b"}]}))
    health = provider.health()
    assert health.reachable and not health.model_available
    assert "not pulled" in (health.detail or "")


def test_health_reports_available_model() -> None:
    provider = make_provider(lambda r: httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]}))
    assert provider.health().model_available


def test_factory_builds_ollama_and_refuses_external() -> None:
    settings = Settings(database_url="sqlite://", ollama_model="qwen3:4b")
    provider = build_provider(settings)
    assert provider.name == "ollama" and provider.model == "qwen3:4b" and provider.is_local

    class External(OllamaProvider):
        is_local = False

    import app.ai.provider_factory as factory

    original = factory.OllamaProvider
    factory.OllamaProvider = External  # type: ignore[misc]
    try:
        with pytest.raises(ProviderNotAllowedError):
            build_provider(settings)
    finally:
        factory.OllamaProvider = original  # type: ignore[misc]


@pytest.mark.parametrize(
    ("use_docker", "override", "expected"),
    [
        ("y", "", "http://ollama:11434"),
        ("n", "", "http://host.docker.internal:11434"),
        ("n", "http://gpu-box:11434", "http://gpu-box:11434"),
    ],
)
def test_ollama_url_follows_docker_flag(use_docker: str, override: str, expected: str) -> None:
    settings = Settings(database_url="sqlite://", use_docker_ollama=use_docker, ollama_base_url=override)
    assert settings.resolved_ollama_base_url == expected
