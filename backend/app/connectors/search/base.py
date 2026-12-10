"""Independent search connector interface.

A search provider finds candidate websites for a company that has none. No provider is
configured by default (SEARCH_PROVIDER=none): adding one means implementing SearchProvider for an
approved service and registering it in get_search_provider, behind explicit configuration and
authorization. Results are only ever candidates for a person to confirm; they are never treated
as the company's website automatically.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.core.config import Settings


@dataclass(frozen=True)
class SearchResult:
    url: str
    title: str = ""
    snippet: str = ""


class SearchProvider(ABC):
    name: str

    @abstractmethod
    def search(self, query: str, *, limit: int = 5) -> list[SearchResult]: ...


def get_search_provider(settings: Settings) -> SearchProvider | None:
    """The configured provider, or None. Providers are added here once approved."""
    if settings.search_provider == "none":
        return None
    raise ValueError(f"Unknown search provider: {settings.search_provider}")  # pragma: no cover
