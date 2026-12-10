"""robots.txt rules, fetched through the network guard and cached per host for one crawl."""

import logging
from dataclasses import dataclass
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

logger = logging.getLogger(__name__)

_MAX_ROBOTS_BYTES = 512 * 1024


@dataclass
class RobotsRules:
    parser: RobotFileParser | None  # None means "no restrictions"
    disallow_all: bool = False
    note: str = ""

    def allows(self, url: str, user_agent: str) -> bool:
        if self.disallow_all:
            return False
        return True if self.parser is None else self.parser.can_fetch(user_agent, url)

    def crawl_delay(self, user_agent: str) -> float | None:
        if self.parser is None:
            return None
        delay = self.parser.crawl_delay(user_agent)
        return float(delay) if delay is not None else None


def parse_robots(text: str) -> RobotsRules:
    parser = RobotFileParser()
    parser.parse(text.splitlines())
    return RobotsRules(parser)


class RobotsCache:
    """Follows common practice (RFC 9309): a missing robots.txt (4xx) allows crawling; a server
    error or an unreachable file means "do not crawl" for safety."""

    def __init__(self, proxy_url: str | None, user_agent: str, timeout: float) -> None:
        self.user_agent = user_agent
        self._rules: dict[str, RobotsRules] = {}
        self._client = httpx.Client(
            proxy=proxy_url,
            timeout=timeout,
            follow_redirects=True,
            max_redirects=5,
            headers={"User-Agent": user_agent},
        )

    def close(self) -> None:
        self._client.close()

    def rules_for(self, url: str) -> RobotsRules:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._rules:
            self._rules[origin] = self._fetch(origin)
        return self._rules[origin]

    def _fetch(self, origin: str) -> RobotsRules:
        try:
            with self._client.stream("GET", f"{origin}/robots.txt") as response:
                if 400 <= response.status_code < 500:
                    return RobotsRules(None, note=f"no robots.txt ({response.status_code})")
                if response.status_code >= 500:
                    return RobotsRules(
                        None, disallow_all=True, note=f"robots.txt server error ({response.status_code})"
                    )
                body = b""
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > _MAX_ROBOTS_BYTES:
                        break
        except httpx.HTTPError as exc:
            logger.info("robots.txt unavailable", extra={"origin": origin, "error": str(exc)})
            return RobotsRules(None, disallow_all=True, note="robots.txt could not be fetched")
        rules = parse_robots(body.decode("utf-8", errors="replace"))
        rules.note = "robots.txt found"
        return rules
