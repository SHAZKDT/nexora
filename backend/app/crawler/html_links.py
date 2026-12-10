"""Links from a page's full rendered HTML (navigation, header and footer included), using only the
standard library. Text extraction strips those areas, so links are collected separately."""

from html.parser import HTMLParser


class _LinkCollector(HTMLParser):
    def __init__(self, limit: int) -> None:
        super().__init__(convert_charrefs=True)
        self.limit = limit
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a" and len(self.links) < self.limit:
            values = dict(attrs)
            if values.get("href"):
                self._href = values["href"]
                self._text = [values.get("aria-label") or values.get("title") or ""]

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            text = " ".join(" ".join(self._text).split())[:200]
            self.links.append((self._href.strip(), text))
            self._href = None


def extract_links(html: str, limit: int = 500) -> list[tuple[str, str]]:
    """(href, link text) pairs in document order, at most `limit`."""
    collector = _LinkCollector(limit)
    try:
        collector.feed(html)
        collector.close()
    except Exception:  # noqa: BLE001 - malformed HTML: keep what was collected
        pass
    return collector.links
