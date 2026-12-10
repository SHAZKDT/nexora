import logging
import time

import httpx

from app.ai.base import AIProvider, AIProviderError, AIResponse, ChatMessage, GenerationOptions, ProviderHealth

logger = logging.getLogger(__name__)


class OllamaProvider(AIProvider):
    """Talks to an Ollama server over its HTTP API (internal Docker network only)."""

    name = "ollama"
    is_local = True

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        timeout_seconds: float,
        context_tokens: int,
        max_output_tokens: int,
        temperature: float,
        enable_thinking: bool = False,
        keep_alive: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._model = model
        self._context_tokens = context_tokens
        self._max_output_tokens = max_output_tokens
        self._temperature = temperature
        self._enable_thinking = enable_thinking
        self._keep_alive = keep_alive
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout_seconds, connect=5.0),
            transport=transport,
        )

    @property
    def model(self) -> str:
        return self._model

    def chat(self, messages: list[ChatMessage], options: GenerationOptions | None = None) -> AIResponse:
        opts = options or GenerationOptions()
        payload: dict = {
            "model": self._model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
            "think": self._enable_thinking,
            "options": {
                "temperature": opts.temperature if opts.temperature is not None else self._temperature,
                "num_predict": opts.max_output_tokens or self._max_output_tokens,
                "num_ctx": opts.context_tokens or self._context_tokens,
            },
        }
        if opts.json_schema is not None:
            payload["format"] = opts.json_schema  # Ollama constrains the reply to this JSON schema
        if self._keep_alive:
            payload["keep_alive"] = self._keep_alive

        started = time.perf_counter()
        try:
            response = self._client.post("/api/chat", json=payload)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as exc:
            raise AIProviderError(f"Ollama returned {exc.response.status_code}: {exc.response.text[:500]}") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise AIProviderError(f"Ollama request failed: {exc}") from exc

        message = data.get("message") or {}
        if "content" not in message:
            raise AIProviderError("Ollama response did not contain a message")

        duration_ms = int((time.perf_counter() - started) * 1000)
        logger.info(
            "ai chat completed",
            extra={
                "provider": self.name,
                "model": self._model,
                "prompt_tokens": data.get("prompt_eval_count"),
                "completion_tokens": data.get("eval_count"),
                "duration_ms": duration_ms,
            },
        )
        return AIResponse(
            content=message["content"],
            model=data.get("model", self._model),
            prompt_tokens=data.get("prompt_eval_count"),
            completion_tokens=data.get("eval_count"),
            duration_ms=duration_ms,
            raw=data,
        )

    def health(self) -> ProviderHealth:
        try:
            response = self._client.get("/api/tags", timeout=5.0)
            response.raise_for_status()
            models = [m.get("name", "") for m in response.json().get("models", [])]
        except (httpx.HTTPError, ValueError) as exc:
            return ProviderHealth(reachable=False, model=self._model, model_available=False, detail=str(exc))

        available = self._model in models or f"{self._model}:latest" in models
        detail = None if available else f"Model {self._model!r} is not pulled yet"
        return ProviderHealth(
            reachable=True, model=self._model, model_available=available, detail=detail, available_models=models
        )
