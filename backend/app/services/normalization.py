"""Deterministic normalization used for deduplication (no AI involved)."""

import re
import unicodedata
from urllib.parse import urlsplit

ALLOWED_SCHEMES = {"http", "https"}

# Legal-form suffixes stripped when building a dedup key. Kept deliberately conservative.
_LEGAL_SUFFIXES = {
    "inc",
    "incorporated",
    "corp",
    "corporation",
    "co",
    "company",
    "llc",
    "llp",
    "lp",
    "ltd",
    "limited",
    "plc",
    "gmbh",
    "ag",
    "kg",
    "sa",
    "sas",
    "sarl",
    "srl",
    "spa",
    "bv",
    "nv",
    "oy",
    "ab",
    "as",
    "aps",
    "pty",
    "pvt",
    "private",
    "pte",
    "kk",
    "fze",
    "fzco",
    "fzllc",
    "wll",
    "group",
    "holding",
    "holdings",
}

_HOST_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")


class InvalidURLError(ValueError):
    pass


def normalize_company_name(name: str) -> str:
    """Lowercase, strip accents/punctuation and trailing legal forms: 'Acme, Inc.' -> 'acme'."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").lower()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    tokens = text.split()
    stripped = False
    # "Acme GmbH & Co. KG" -> "acme": drop trailing legal forms, and an "and" joining them.
    while len(tokens) > 1 and (tokens[-1] in _LEGAL_SUFFIXES or (stripped and tokens[-1] == "and")):
        tokens.pop()
        stripped = True
    normalized = " ".join(tokens)
    # Fall back to the raw lowercase name for names made only of punctuation/non-latin script.
    return normalized or name.strip().lower()


def normalize_website(raw: str) -> tuple[str, str]:
    """Return (canonical_url, domain) for a user-supplied website.

    Accepts 'example.com', 'www.example.com/about', 'https://Example.com'.
    Only http/https are accepted. The domain is the lowercase IDNA host without a leading 'www.'.
    This does no network access; reachability and SSRF checks happen at crawl time.
    """
    value = (raw or "").strip()
    if not value:
        raise InvalidURLError("Website is empty")
    if "://" not in value:
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", value) and not re.match(r"^[^:/]+:\d+", value):
            raise InvalidURLError("Only http and https URLs are allowed")
        value = "https://" + value

    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError as exc:
        raise InvalidURLError(f"Malformed URL: {raw!r}") from exc

    scheme = parts.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise InvalidURLError("Only http and https URLs are allowed")
    if parts.username or parts.password:
        raise InvalidURLError("URLs with credentials are not allowed")

    host = (parts.hostname or "").rstrip(".")
    if not host:
        raise InvalidURLError(f"URL has no host: {raw!r}")
    try:
        host = host.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise InvalidURLError(f"Invalid host: {host!r}") from exc

    labels = host.split(".")
    if len(labels) < 2 or not all(_HOST_LABEL.match(label) for label in labels) or labels[-1].isdigit():
        # Rejects single-label hosts (localhost) and bare IPv4 addresses: companies are identified by domain.
        raise InvalidURLError(f"Not a public domain name: {host!r}")

    domain = host[4:] if host.startswith("www.") else host
    netloc = host if port in (None, 80, 443) else f"{host}:{port}"
    path = parts.path if parts.path not in ("", "/") else ""
    return f"{scheme}://{netloc}{path}", domain


_LINKEDIN_PATH = re.compile(r"^/(company|in|school|showcase)/([^/?#]+)", re.IGNORECASE)


def normalize_linkedin_url(raw: str) -> str:
    """Canonical LinkedIn URL: 'linkedin.com/company/Acme/about?x=1' -> 'https://www.linkedin.com/company/acme'."""
    url, domain = normalize_website(raw)
    if domain != "linkedin.com" and not domain.endswith(".linkedin.com"):
        raise InvalidURLError("Not a LinkedIn URL")
    match = _LINKEDIN_PATH.match(urlsplit(url).path)
    if not match:
        raise InvalidURLError("LinkedIn URL must point to a company, school, showcase or profile page")
    kind, slug = match.group(1).lower(), match.group(2).lower()
    return f"https://www.linkedin.com/{kind}/{slug}"
