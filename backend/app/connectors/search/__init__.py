"""Search connectors for website discovery. No provider is enabled unless explicitly configured."""

from app.connectors.search.base import SearchProvider, SearchResult, get_search_provider

__all__ = ["SearchProvider", "SearchResult", "get_search_provider"]
