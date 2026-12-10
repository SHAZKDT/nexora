"""SSRF guard: a forward proxy every crawler connection must go through.

The browser (and the robots.txt client) are configured to use this proxy, so every connection —
page loads, redirects, scripts, XHR, iframes — is checked at connect time:

- only allowed ports (80/443 by default);
- the host name must pass the deny/allow lists;
- DNS is resolved here and EVERY returned address must be public (no private, loopback,
  link-local or cloud-metadata addresses);
- the connection is made to the exact IP that was checked, so DNS rebinding cannot swap it;
- each connection may transfer at most `crawl_max_connection_bytes`.

HTTPS is tunnelled with CONNECT (no TLS interception). The proxy listens on 127.0.0.1 only and runs
in its own thread so blocking work elsewhere in the crawl cannot stall traffic.
"""

import asyncio
import contextlib
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from app.core.config import Settings
from app.crawler.policy import PolicyViolation, resolve_public

logger = logging.getLogger(__name__)

_MAX_HEADER_BYTES = 64 * 1024
_CONNECT_TIMEOUT = 10.0
_IDLE_TIMEOUT = 60.0

Resolver = Callable[[str, int, Settings], list[str]]


@dataclass
class GuardStats:
    allowed: int = 0
    blocked: list[tuple[str, str]] = field(default_factory=list)  # (host, reason)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def block(self, host: str, reason: str) -> None:
        with self.lock:
            if len(self.blocked) < 200:
                self.blocked.append((host, reason))


class GuardProxy:
    def __init__(self, settings: Settings, resolver: Resolver = resolve_public) -> None:
        self.settings = settings
        self.resolver = resolver
        self.stats = GuardStats()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._server: asyncio.Server | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self.url = ""

    # ---- lifecycle -----------------------------------------------------------------------

    def start(self) -> str:
        self._thread = threading.Thread(target=self._run, name="crawl-guard-proxy", daemon=True)
        self._thread.start()
        if not self._ready.wait(10):
            raise RuntimeError("Network guard did not start")
        return self.url

    def stop(self) -> None:
        if self._loop and self._server:
            self._loop.call_soon_threadsafe(self._server.close)
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread:
            self._thread.join(timeout=10)

    def __enter__(self) -> "GuardProxy":
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()

    def _run(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)

        async def serve() -> None:
            self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0, limit=_MAX_HEADER_BYTES)
            port = self._server.sockets[0].getsockname()[1]
            self.url = f"http://127.0.0.1:{port}"
            self._ready.set()

        self._loop.run_until_complete(serve())
        try:
            self._loop.run_forever()
        finally:
            # Cancel connections still open (e.g. a browser keep-alive) and let them finish cleanly.
            pending = asyncio.all_tasks(self._loop)
            for task in pending:
                task.cancel()
            self._loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            self._loop.close()

    # ---- connection handling ---------------------------------------------------------------

    async def _handle(self, client_r: asyncio.StreamReader, client_w: asyncio.StreamWriter) -> None:
        host = "?"
        try:
            head = await asyncio.wait_for(client_r.readuntil(b"\r\n\r\n"), _IDLE_TIMEOUT)
            request_line, _, rest = head.partition(b"\r\n")
            method, target, version = request_line.decode("latin-1").split(" ", 2)
            if method == "CONNECT":
                host, _, port_text = target.rpartition(":")
                host = host.strip("[]")
                upstream_r, upstream_w = await self._open(host, int(port_text))
                client_w.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                await client_w.drain()
            else:
                parts = urlsplit(target)
                if parts.scheme != "http" or not parts.hostname:
                    raise PolicyViolation("Only absolute http:// requests or CONNECT are accepted")
                host = parts.hostname
                upstream_r, upstream_w = await self._open(host, parts.port or 80)
                path = parts.path or "/"
                if parts.query:
                    path += "?" + parts.query
                headers = [
                    line
                    for line in rest.decode("latin-1").split("\r\n")
                    if line and not line.lower().startswith(("proxy-", "connection:", "keep-alive:"))
                ]
                upstream_w.write(
                    (
                        f"{method} {path} {version}\r\n" + "\r\n".join([*headers, "Connection: close"]) + "\r\n\r\n"
                    ).encode("latin-1")
                )
                await upstream_w.drain()
            self.stats.allowed += 1
            await self._pipe(client_r, client_w, upstream_r, upstream_w)
        except PolicyViolation as exc:
            self.stats.block(host, str(exc))
            logger.info("crawl guard blocked connection", extra={"host": host, "reason": str(exc)})
            await self._refuse(client_w, str(exc))
        except (TimeoutError, OSError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as exc:
            self.stats.block(host, f"connection error: {type(exc).__name__}")
            await self._refuse(client_w, "Upstream connection failed", status=502)
        finally:
            with contextlib.suppress(Exception):
                client_w.close()

    async def _open(self, host: str, port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        if port not in self.settings.crawl_ports:
            raise PolicyViolation(f"Port {port} is not allowed")
        loop = asyncio.get_running_loop()
        addresses = await loop.run_in_executor(None, self.resolver, host, port, self.settings)
        last_error: Exception | None = None
        for address in addresses:  # connect to the vetted IP itself: no second DNS lookup
            try:
                return await asyncio.wait_for(asyncio.open_connection(address, port), _CONNECT_TIMEOUT)
            except (TimeoutError, OSError) as exc:
                last_error = exc
        raise OSError(f"Could not connect to {host}: {last_error}")

    async def _pipe(self, client_r, client_w, upstream_r, upstream_w) -> None:  # noqa: ANN001
        limit = self.settings.crawl_max_connection_bytes

        async def copy(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, capped: bool) -> None:
            total = 0
            try:
                while chunk := await asyncio.wait_for(reader.read(64 * 1024), _IDLE_TIMEOUT):
                    total += len(chunk)
                    if capped and total > limit:
                        logger.info("crawl guard closed an oversized download", extra={"bytes": total})
                        break
                    writer.write(chunk)
                    await writer.drain()
            except (TimeoutError, OSError):
                pass
            finally:
                with contextlib.suppress(Exception):
                    writer.close()

        await asyncio.gather(copy(client_r, upstream_w, False), copy(upstream_r, client_w, True))

    @staticmethod
    async def _refuse(writer: asyncio.StreamWriter, reason: str, status: int = 403) -> None:
        body = f"Blocked by crawl policy: {reason}\n".encode()
        with contextlib.suppress(Exception):
            writer.write(
                f"HTTP/1.1 {status} Blocked\r\nContent-Type: text/plain\r\nContent-Length: {len(body)}\r\n"
                "Connection: close\r\n\r\n".encode()
                + body
            )
            await writer.drain()
