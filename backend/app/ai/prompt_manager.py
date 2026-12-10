"""Loads versioned prompt templates and renders them into chat messages."""

from dataclasses import dataclass
from types import ModuleType

from pydantic import BaseModel

from app.ai.base import ChatMessage
from app.ai.prompts import company_research, opportunity_discovery, qualification
from app.ai.schemas import ollama_schema

_MODULES: tuple[ModuleType, ...] = (company_research, qualification, opportunity_discovery)


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    version: str
    system: str
    user: str
    output_model: type[BaseModel] | None

    def render(self, **values: str) -> list[ChatMessage]:
        return [ChatMessage("system", self.system), ChatMessage("user", self.user.format(**values))]

    def json_schema(self) -> dict | None:
        return ollama_schema(self.output_model) if self.output_model else None


class PromptManager:
    def __init__(self) -> None:
        self._templates = {
            module.NAME: PromptTemplate(
                name=module.NAME,
                version=module.VERSION,
                system=module.SYSTEM,
                user=module.USER,
                output_model=module.OUTPUT_MODEL,
            )
            for module in _MODULES
        }

    def get(self, name: str) -> PromptTemplate:
        try:
            return self._templates[name]
        except KeyError as exc:
            raise KeyError(f"Unknown prompt: {name}") from exc

    @property
    def names(self) -> list[str]:
        return sorted(self._templates)
