"""The SSRF guard proxy, exercised with real sockets on 127.0.0.1."""

import http.server
import socket
import threading
from collections.abc import Iterator

import httpx
import pytest

from app.core.config import Settings
from app.crawler.netguard import GuardProxy
from app.crawler.policy import resolve_public

DEFAULT = Settings(database_url="sqlite://")


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        body = b"x" * (3 * 1024 * 1024) if self.path == "/big" else b"hello from upstream"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def upstream() -> Iterator[int]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()


def local_settings(port: int, **kw: object) -> Settings:
    """Private addresses allowed (tests only) so the proxy can reach the local upstream."""
    return Settings(
        database_url="sqlite://", crawl_allow_private_networks=True, crawl_allowed_ports=f"80,443,{port}", **kw
    )


def test_loopback_and_metadata_are_blocked_by_default(upstream: int) -> None:
    with GuardProxy(Settings(database_url="sqlite://", crawl_allowed_ports=f"80,443,{upstream}")) as guard:
        with httpx.Client(proxy=guard.url, timeout=5) as client:
            response = client.get(f"http://127.0.0.1:{upstream}/")
            assert response.status_code == 403 and "not a public internet address" in response.text
            assert client.get("http://169.254.169.254/latest/meta-data/").status_code == 403
            with pytest.raises(httpx.ProxyError):
                client.get("https://169.254.169.254/")  # CONNECT refused
        hosts = [h for h, _ in guard.stats.blocked]
        assert "127.0.0.1" in hosts and "169.254.169.254" in hosts


def test_names_resolving_to_private_addresses_are_blocked(upstream: int) -> None:
    def rebinding_resolver(host: str, port: int, settings: Settings) -> list[str]:
        if host == "rebind.example":
            # A public-looking name whose DNS answer points inside the network.
            return resolve_public("127.0.0.1", port, settings)
        raise AssertionError("unexpected host")

    with GuardProxy(DEFAULT, resolver=rebinding_resolver) as guard:
        with httpx.Client(proxy=guard.url, timeout=5) as client:
            assert client.get("http://rebind.example/").status_code == 403
    assert guard.stats.blocked[0][0] == "rebind.example"


def test_disallowed_port_is_blocked() -> None:
    with GuardProxy(DEFAULT) as guard, httpx.Client(proxy=guard.url, timeout=5) as client:
        response = client.get("http://example.com:22/")
        assert response.status_code == 403 and "Port 22" in response.text


def test_allowed_http_is_proxied(upstream: int) -> None:
    with GuardProxy(local_settings(upstream)) as guard, httpx.Client(proxy=guard.url, timeout=5) as client:
        response = client.get(f"http://127.0.0.1:{upstream}/page")
        assert response.status_code == 200 and response.text == "hello from upstream"
    assert guard.stats.allowed == 1


def test_downloads_are_capped(upstream: int) -> None:
    settings = local_settings(upstream, crawl_max_connection_bytes=1_000_000)
    with GuardProxy(settings) as guard, httpx.Client(proxy=guard.url, timeout=10) as client:
        with pytest.raises(httpx.HTTPError):  # connection closed long before the 3 MB body ends
            client.get(f"http://127.0.0.1:{upstream}/big").read()


def test_connect_tunnel_passes_bytes_both_ways() -> None:
    echo = socket.create_server(("127.0.0.1", 0))
    port = echo.getsockname()[1]

    def serve() -> None:
        conn, _ = echo.accept()
        with conn:
            conn.sendall(conn.recv(1024).upper())

    threading.Thread(target=serve, daemon=True).start()
    with GuardProxy(local_settings(port)) as guard:
        proxy_port = int(guard.url.rsplit(":", 1)[1])
        with socket.create_connection(("127.0.0.1", proxy_port), timeout=5) as sock:
            sock.sendall(f"CONNECT 127.0.0.1:{port} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
            assert sock.recv(1024).startswith(b"HTTP/1.1 200")
            sock.sendall(b"tunnelled")
            assert sock.recv(1024) == b"TUNNELLED"
    echo.close()
