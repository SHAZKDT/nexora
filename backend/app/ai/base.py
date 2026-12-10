"""Provider-neutral interface for local language models.

Business code depends only on `AIProvider`; concrete runtimes (Ollama now, llama.cpp later)
are chosen by configuration in `app.ai.provider_factory`.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Literal

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str


@dataclass(frozen=True)
class GenerationOptions:
    temperature: float | None = None
    max_output_tokens: int | None = None
    context_tokens: int | None = None
    # A JSON schema to constrain output, for providers that support structured output.
    json_schema: dict | None = None


@dataclass(frozen=True)
class AIResponse:
    content: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    duration_ms: int | None = None
    raw: dict = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class ProviderHealth:
    reachable: bool
    model: str
    model_available: bool
    detail: str | None = None
    available_models: list[str] = field(default_factory=list)


class AIProviderError(RuntimeError):
    """Raised when the model runtime is unreachable or returns an error."""


class AIProvider(ABC):
    name: str
    # True when inference never leaves this deployment (the default for all supported providers).
    is_local: bool = True

    @property
    @abstractmethod
    def model(self) -> str: ...

    @abstractmethod
    def chat(self, messages: list[ChatMessage], options: GenerationOptions | None = None) -> AIResponse: ...

    @abstractmethod
    def health(self) -> ProviderHealth: ...
