"""What the crawler may fetch: URL normalization, scope, file types, network addresses.

These checks run twice: when a URL is chosen (here) and on every network connection the browser
makes (app.crawler.netguard), so redirects, scripts and DNS tricks cannot reach internal systems.
"""

import ipaddress
import re
import socket
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from app.core.config import Settings

# Cloud metadata endpoints. All are also non-global addresses, listed explicitly for clarity.
METADATA_IPS = frozenset(
    ipaddress.ip_address(ip)
    for ip in ("169.254.169.254", "169.254.170.2", "fd00:ec2::254", "100.100.100.200", "192.0.0.192")
)
METADATA_HOSTS = frozenset({"metadata.google.internal", "metadata", "instance-data", "instance-data.ec2.internal"})

# Pages a crawler should never open: accounts, carts, admin areas, search result pages.
_BLOCKED_PATH = re.compile(
    r"/(login|log-in|signin|sign-in|signup|sign-up|register|logout|account|my-account|cart|basket|checkout|"
    r"wp-admin|wp-login|admin|user|password|auth|oauth|sso|search|subscribe)(/|$|\?|\.)",
    re.IGNORECASE,
)
# File types that are not web pages.
_BLOCKED_EXTENSIONS = frozenset(
    "pdf doc docx xls xlsx xlsm ppt pptx odt ods zip gz tgz rar 7z tar exe msi dmg apk iso bin "
    "jpg jpeg png gif webp svg ico bmp tif tiff mp3 mp4 m4a avi mov wmv webm ogg wav flac "
    "css js json xml rss atom txt csv woff woff2 ttf eot".split()
)
ALLOWED_CONTENT_TYPES = ("text/html", "application/xhtml+xml")
_TRACKING_PARAMS = re.compile(r"^(utm_\w+|gclid|fbclid|mc_cid|mc_eid|_hsenc|_hsmi|ref|source)$", re.IGNORECASE)


class PolicyViolation(Exception):
    """A URL or address the crawler must not use."""


@dataclass(frozen=True)
class CrawlScope:
    """The company's approved domains: a URL is in scope if its host is one of them or a subdomain."""

    domains: tuple[str, ...]

    def allows(self, url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
        host = host[4:] if host.startswith("www.") else host
        return any(host == d or host.endswith("." + d) for d in self.domains)


def normalize_url(url: str, base: str | None = None) -> str:
    """Canonical form for de-duplication: lowercase scheme/host, no default port, no fragment,
    no tracking parameters, sorted query. Trailing slashes are kept: many sites redirect when one
    is added or removed, and the same page under both forms is caught by the content hash."""
    absolute = urljoin(base, url.strip()) if base else url.strip()
    parts = urlsplit(absolute)
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower().rstrip(".")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise PolicyViolation(f"Invalid host in {url!r}") from exc
    port = parts.port
    netloc = host if port is None or (scheme, port) in (("http", 80), ("https", 443)) else f"{host}:{port}"
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    query = urlencode(
        sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _TRACKING_PARAMS.match(k))
    )
    return urlunsplit((scheme, netloc, path, query, ""))


def _domain_matches(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def check_url(url: str, settings: Settings) -> None:
    """Static checks on a URL before it is fetched. Raises PolicyViolation."""
    try:
        parts = urlsplit(url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as exc:
        raise PolicyViolation("Malformed URL") from exc
    if parts.scheme not in ("http", "https"):
        raise PolicyViolation("Only http and https URLs are crawled")
    if parts.username or parts.password:
        raise PolicyViolation("URLs with credentials are not crawled")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise PolicyViolation("URL has no host")
    if port not in settings.crawl_ports:
        raise PolicyViolation(f"Port {port} is not allowed")
    check_host_name(host, settings)
    extension = parts.path.rsplit("/", 1)[-1].rpartition(".")[2].lower() if "." in parts.path.rsplit("/", 1)[-1] else ""
    if extension in _BLOCKED_EXTENSIONS:
        raise PolicyViolation(f"File type .{extension} is not crawled")
    if _BLOCKED_PATH.search(parts.path):
        raise PolicyViolation("Login, account, cart and search pages are not crawled")


def check_host_name(host: str, settings: Settings) -> None:
    host = host.lower().rstrip(".")
    if host in METADATA_HOSTS or host == "localhost" or host.endswith((".localhost", ".internal", ".local")):
        raise PolicyViolation(f"Host {host} is not allowed")
    if settings.crawl_allowlist and not _domain_matches(host, settings.crawl_allowlist):
        raise PolicyViolation(f"{host} is not on the crawl allowlist")
    if _domain_matches(host, settings.crawl_denylist):
        raise PolicyViolation(f"{host} is on the crawl denylist")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return
    check_ip(ip, settings)


def check_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address, settings: Settings) -> None:
    """Only public unicast addresses. Blocks private, loopback, link-local (incl. cloud metadata),
    carrier-grade NAT, multicast, reserved and IPv4-mapped/6to4 forms of those."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip.sixtofour:
            ip = ip.sixtofour
    if ip in METADATA_IPS:
        raise PolicyViolation(f"Address {ip} is a cloud metadata endpoint")
    if settings.crawl_allow_private_networks:
        return
    if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local:
        raise PolicyViolation(f"Address {ip} is not a public internet address")


def resolve_public(host: str, port: int, settings: Settings) -> list[str]:
    """Resolve a host and return its addresses, refusing if ANY address is not public.

    Refusing on any bad address (not just filtering) defeats hosts that mix public and private
    records. Callers must connect to one of the returned IPs, not re-resolve the name.
    """
    check_host_name(host, settings)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise PolicyViolation(f"Could not resolve {host}") from exc
    addresses = []
    for info in infos:
        address = info[4][0]
        check_ip(ipaddress.ip_address(address.split("%", 1)[0]), settings)
        if address not in addresses:
            addresses.append(address)
    if not addresses:
        raise PolicyViolation(f"No addresses for {host}")
    return addresses
