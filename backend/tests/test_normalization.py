import pytest

from app.services.normalization import (
    InvalidURLError,
    normalize_company_name,
    normalize_linkedin_url,
    normalize_website,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Acme, Inc.", "acme"),
        ("ACME Corporation", "acme"),
        ("Acme GmbH & Co. KG", "acme"),
        ("Johnson & Johnson", "johnson and johnson"),
        ("Müller Logistics Ltd", "muller logistics"),
        ("Group", "group"),  # never strip the only token
        ("  Blue   Sky Holdings  ", "blue sky"),
    ],
)
def test_normalize_company_name(raw: str, expected: str) -> None:
    assert normalize_company_name(raw) == expected


@pytest.mark.parametrize(
    ("raw", "url", "domain"),
    [
        ("example.com", "https://example.com", "example.com"),
        ("www.Example.com/", "https://www.example.com", "example.com"),
        ("http://example.com/about-us", "http://example.com/about-us", "example.com"),
        ("https://shop.example.co.uk:443/x?y=1", "https://shop.example.co.uk/x", "shop.example.co.uk"),
        ("example.com:8080", "https://example.com:8080", "example.com"),
        ("https://bücher.de", "https://xn--bcher-kva.de", "xn--bcher-kva.de"),
    ],
)
def test_normalize_website_valid(raw: str, url: str, domain: str) -> None:
    assert normalize_website(raw) == (url, domain)


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "ftp://example.com",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "http://localhost",
        "http://127.0.0.1",
        "http://169.254.169.254/latest/meta-data",
        "https://user:pass@example.com",
        "https://-bad-.com",
        "http://[::1]/",
    ],
)
def test_normalize_website_rejects(raw: str) -> None:
    with pytest.raises(InvalidURLError):
        normalize_website(raw)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("linkedin.com/company/Acme-Inc/about/", "https://www.linkedin.com/company/acme-inc"),
        ("https://de.linkedin.com/company/acme?trk=x", "https://www.linkedin.com/company/acme"),
        ("www.linkedin.com/in/Jane-Doe", "https://www.linkedin.com/in/jane-doe"),
    ],
)
def test_normalize_linkedin_url(raw: str, expected: str) -> None:
    assert normalize_linkedin_url(raw) == expected


@pytest.mark.parametrize(
    "raw", ["https://example.com/company/acme", "https://linkedin.com/feed", "notlinkedin.com/company/x"]
)
def test_normalize_linkedin_url_rejects(raw: str) -> None:
    with pytest.raises(InvalidURLError):
        normalize_linkedin_url(raw)
