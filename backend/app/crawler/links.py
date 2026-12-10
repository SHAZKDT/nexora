"""Choosing which pages to crawl: categorize links and rank them.

Only pages matching a useful category are crawled; everything else is ignored, so a crawl never
walks the whole site. Priority follows: homepage, about, products & services, solutions,
industries, careers, news, contact.
"""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from app.models.enums import PageCategory

CATEGORY_RANK: dict[PageCategory, int] = {
    PageCategory.HOMEPAGE: 0,
    PageCategory.ABOUT: 1,
    PageCategory.PRODUCTS: 2,
    PageCategory.SERVICES: 2,
    PageCategory.SOLUTIONS: 3,
    PageCategory.INDUSTRIES: 4,
    PageCategory.CAREERS: 5,
    PageCategory.NEWS: 6,
    PageCategory.CONTACT: 7,
}

# Keywords in URL path segments or link text (English plus common German/French/Spanish/Dutch).
_KEYWORDS: dict[PageCategory, tuple[str, ...]] = {
    PageCategory.ABOUT: (
        "about",
        "about-us",
        "aboutus",
        "company",
        "who-we-are",
        "our-story",
        "our-company",
        "history",
        "mission",
        "team",
        "leadership",
        "ueber-uns",
        "uber-uns",
        "unternehmen",
        "qui-sommes-nous",
        "a-propos",
        "nosotros",
        "quienes-somos",
        "empresa",
        "over-ons",
    ),
    PageCategory.PRODUCTS: (
        "products",
        "product",
        "produkte",
        "produkt",
        "produits",
        "produit",
        "productos",
        "producto",
        "producten",
        "catalog",
        "catalogue",
        "portfolio",
        "range",
        "brands",
        "platform",
    ),
    PageCategory.SERVICES: (
        "services",
        "service",
        "what-we-do",
        "leistungen",
        "dienstleistungen",
        "servicios",
        "diensten",
        "offerings",
        "capabilities",
        "expertise",
    ),
    PageCategory.SOLUTIONS: (
        "solutions",
        "solution",
        "loesungen",
        "losungen",
        "soluciones",
        "oplossingen",
        "use-cases",
    ),
    PageCategory.INDUSTRIES: (
        "industries",
        "industry",
        "sectors",
        "sector",
        "markets",
        "branchen",
        "secteurs",
        "industrias",
        "customers",
        "clients",
        "who-we-serve",
        "case-studies",
        "references",
        "referenzen",
    ),
    PageCategory.CAREERS: (
        "careers",
        "career",
        "jobs",
        "job",
        "join-us",
        "join",
        "work-with-us",
        "vacancies",
        "karriere",
        "stellenangebote",
        "emplois",
        "carrieres",
        "empleo",
        "trabaja-con-nosotros",
        "vacatures",
    ),
    PageCategory.NEWS: (
        "news",
        "press",
        "newsroom",
        "media",
        "press-releases",
        "announcements",
        "updates",
        "blog",
        "insights",
        "events",
        "aktuelles",
        "presse",
        "actualites",
        "noticias",
        "nieuws",
    ),
    PageCategory.CONTACT: ("contact", "contact-us", "kontakt", "contacto", "locations", "offices", "impressum"),
}

_WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


@dataclass(frozen=True)
class Candidate:
    url: str
    category: PageCategory
    priority: int


def categorize(url: str, link_text: str = "") -> PageCategory | None:
    path = urlsplit(url).path.lower().strip("/")
    if not path:
        return PageCategory.HOMEPAGE
    segments = path.split("/")
    # Language prefixes such as /en/ or /de-de/ do not count as a page.
    while segments and re.fullmatch(r"[a-z]{2}(-[a-z]{2})?", segments[0]):
        segments = segments[1:]
    if not segments:
        return PageCategory.HOMEPAGE
    text_words = set(_WORD.findall(link_text.lower()))
    best: PageCategory | None = None
    for category, keywords in _KEYWORDS.items():
        if any(segment.split(".")[0] in keywords for segment in segments) or any(
            k in text_words or k.replace("-", " ") in link_text.lower() for k in keywords if len(k) > 3
        ):
            if best is None or CATEGORY_RANK[category] < CATEGORY_RANK[best]:
                best = category
    return best


def priority(url: str, category: PageCategory, depth: int) -> int:
    """Lower is better. Breadth first: every main page linked from the home page (in category
    order) comes before any deeper page; within a level, shorter paths win."""
    path = urlsplit(url).path.strip("/")
    path_depth = 0 if not path else path.count("/") + 1
    return depth * 10_000 + CATEGORY_RANK[category] * 1000 + min(path_depth, 9) * 10 + min(len(path) // 10, 9)
