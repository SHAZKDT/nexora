"""Deterministic matching helpers: text terms, countries, regions, size and revenue ranges."""

import math
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

import pycountry

# ---- text ------------------------------------------------------------------------------------


def normalize_text(value: str | None) -> str:
    text = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode("ascii").lower()
    text = text.replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9+#.]+", " ", text).replace(". ", " ").split())


@lru_cache(maxsize=4096)
def _term_pattern(term: str) -> re.Pattern[str] | None:
    tokens = normalize_text(term).split()
    if not tokens:
        return None
    parts = []
    for token in tokens:
        stem = token[:-1] if len(token) > 3 and token.endswith("s") and not token.endswith("ss") else token
        parts.append(re.escape(stem) + r"(?:e?s)?")  # tolerate singular/plural
    return re.compile(r"(?<![a-z0-9])" + r"\s+".join(parts) + r"(?![a-z0-9])")


@dataclass(frozen=True)
class TermMatch:
    term: str  # the configured term
    source: str  # where it was found, e.g. "supplied industry" or "research: operational signals"
    text: str  # the text it was found in (shortened)


def find_terms(terms: list[str], texts: list[tuple[str, str]]) -> list[TermMatch]:
    """Every configured term found in the labelled texts (first occurrence per term)."""
    matches: list[TermMatch] = []
    normalized = [(label, text, normalize_text(text)) for label, text in texts if text]
    for term in terms:
        pattern = _term_pattern(term)
        if pattern is None:
            continue
        for label, original, norm in normalized:
            if pattern.search(norm):
                matches.append(TermMatch(term, label, original[:200]))
                break
    return matches


# ---- countries and regions --------------------------------------------------------------------

_COUNTRY_ALIASES = {
    "uk": "GB",
    "u.k.": "GB",
    "great britain": "GB",
    "britain": "GB",
    "england": "GB",
    "scotland": "GB",
    "wales": "GB",
    "northern ireland": "GB",
    "usa": "US",
    "u.s.": "US",
    "u.s.a.": "US",
    "us": "US",
    "america": "US",
    "united states of america": "US",
    "uae": "AE",
    "emirates": "AE",
    "holland": "NL",
    "the netherlands": "NL",
    "south korea": "KR",
    "korea": "KR",
    "north korea": "KP",
    "russia": "RU",
    "turkey": "TR",
    "czech republic": "CZ",
    "vietnam": "VN",
    "iran": "IR",
    "syria": "SY",
    "laos": "LA",
    "bolivia": "BO",
    "venezuela": "VE",
    "tanzania": "TZ",
    "moldova": "MD",
    "taiwan": "TW",
    "macau": "MO",
    "deutschland": "DE",
    "osterreich": "AT",
    "schweiz": "CH",
    "suisse": "CH",
    "espana": "ES",
    "brasil": "BR",
    "mexico": "MX",
    "ivory coast": "CI",
    "cape verde": "CV",
    "swaziland": "SZ",
    "macedonia": "MK",
    "burma": "MM",
    "palestine": "PS",
    "vatican": "VA",
    "hong kong": "HK",
}

_EU = "AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE".split()
_EUROPE = _EU + "GB NO CH IS LI AL BA ME MK RS XK UA MD BY AD MC SM VA GI FO GG JE IM".split()
_MENA = "AE SA QA KW BH OM YE IQ IR JO LB SY IL PS EG LY TN DZ MA".split()
_AFRICA = (
    "DZ AO BJ BW BF BI CV CM CF TD KM CG CD CI DJ EG GQ ER SZ ET GA GM GH GN GW KE LS LR LY MG MW ML MR "
    "MU MA MZ NA NE NG RW ST SN SC SL SO ZA SS SD TZ TG TN UG ZM ZW"
).split()
_APAC = ("AU NZ JP KR CN HK MO TW SG MY TH ID PH VN KH LA MM BN IN PK BD LK NP BT MV MN FJ PG WS TO VU SB").split()
_LATAM = "MX GT BZ HN SV NI CR PA CU DO HT JM TT BS BB CO VE EC PE BO PY CL AR UY BR GY SR PR".split()

REGIONS: dict[str, frozenset[str]] = {
    "europe": frozenset(_EUROPE),
    "eu": frozenset(_EU),
    "european union": frozenset(_EU),
    "dach": frozenset("DE AT CH".split()),
    "nordics": frozenset("DK FI IS NO SE".split()),
    "scandinavia": frozenset("DK NO SE".split()),
    "benelux": frozenset("BE NL LU".split()),
    "uk and ireland": frozenset("GB IE".split()),
    "iberia": frozenset("ES PT".split()),
    "baltics": frozenset("EE LV LT".split()),
    "cee": frozenset("PL CZ SK HU RO BG SI HR EE LV LT RS BA ME MK AL".split()),
    "central and eastern europe": frozenset("PL CZ SK HU RO BG SI HR EE LV LT RS BA ME MK AL".split()),
    "north america": frozenset("US CA".split()),
    "latin america": frozenset(_LATAM),
    "latam": frozenset(_LATAM),
    "south america": frozenset("CO VE EC PE BO PY CL AR UY BR GY SR".split()),
    "middle east": frozenset("AE SA QA KW BH OM YE IQ IR JO LB SY IL PS EG TR".split()),
    "gcc": frozenset("AE SA QA KW BH OM".split()),
    "mena": frozenset(_MENA),
    "africa": frozenset(_AFRICA),
    "apac": frozenset(_APAC),
    "asia pacific": frozenset(_APAC),
    "asean": frozenset("SG MY TH ID PH VN KH LA MM BN".split()),
    "oceania": frozenset("AU NZ FJ PG WS TO VU SB".split()),
    "emea": frozenset(_EUROPE + _MENA + _AFRICA),
}


@lru_cache(maxsize=2048)
def country_code(value: str | None) -> str | None:
    """ISO 3166 alpha-2 code for a country name, alias or code; None if not a recognisable country."""
    text = " ".join((value or "").strip().lower().split())
    if not text:
        return None
    if text in _COUNTRY_ALIASES:
        return _COUNTRY_ALIASES[text]
    ascii_text = normalize_text(text)
    if ascii_text in _COUNTRY_ALIASES:
        return _COUNTRY_ALIASES[ascii_text]
    try:
        return pycountry.countries.lookup(text).alpha_2
    except LookupError:
        return None


def country_name(code: str) -> str:
    country = pycountry.countries.get(alpha_2=code)
    return getattr(country, "common_name", None) or (country.name if country else code)


def region_countries(region: str) -> frozenset[str] | None:
    return REGIONS.get(normalize_text(region))


# ---- ranges -----------------------------------------------------------------------------------

_NUMBER = re.compile(r"(\d+(?:[.,]\d+)*)\s*(k|thousand|m|mm|mn|million|b|bn|billion)?\b", re.IGNORECASE)
_MULTIPLIER = {
    "k": 1e3,
    "thousand": 1e3,
    "m": 1e6,
    "mm": 1e6,
    "mn": 1e6,
    "million": 1e6,
    "b": 1e9,
    "bn": 1e9,
    "billion": 1e9,
}


def parse_range(text: str | None) -> tuple[float, float] | None:
    """(low, high) from "51-200", "1,000+", "10k-50k", "$10M - $50M", "<50", "up to 10", "250".

    Currency symbols are ignored (amounts are compared as written). Returns None if unparseable.
    """
    raw = (text or "").strip().lower()
    if not raw:
        return None
    numbers = []
    for match in _NUMBER.finditer(raw.replace("–", "-").replace("—", "-")):
        digits, unit = match.groups()
        digits = digits.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", digits) else digits.replace(",", ".")
        try:
            value = float(digits)
        except ValueError:
            continue
        numbers.append((value * _MULTIPLIER.get((unit or "").lower(), 1.0), unit))
    if not numbers:
        return None
    # "10-50M": a unit written once applies to both numbers.
    if len(numbers) >= 2 and numbers[0][1] is None and numbers[1][1] is not None:
        numbers[0] = (numbers[0][0] * _MULTIPLIER[numbers[1][1].lower()], numbers[1][1])
    values = [n for n, _ in numbers]
    if "+" in raw or re.search(r"\b(more than|over|above|at least)\b|>", raw):
        return values[0], math.inf
    if re.search(r"\b(less than|under|below|up to|fewer than)\b|<", raw):
        return 0.0, values[0]
    if len(values) >= 2:
        low, high = sorted(values[:2])
        return low, high
    return values[0], values[0]


def ranges_overlap(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return a[0] <= b[1] and b[0] <= a[1]
