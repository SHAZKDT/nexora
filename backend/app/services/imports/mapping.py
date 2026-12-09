"""Which spreadsheet column feeds which company field."""

import re

from app.services.errors import InvalidFieldError

# Company fields an import can fill, in display order. company_name is required.
TARGET_FIELDS: dict[str, bool] = {
    "company_name": True,
    "website": False,
    "industry": False,
    "country": False,
    "city": False,
    "linkedin_url": False,
    "notes": False,
}

_ALIASES: dict[str, set[str]] = {
    "company_name": {
        "company name",
        "company",
        "name",
        "organisation",
        "organization",
        "organisation name",
        "organization name",
        "account",
        "account name",
        "business",
        "business name",
        "firm",
        "employer",
    },
    "website": {"website", "web site", "url", "website url", "web", "domain", "site", "homepage", "home page", "www"},
    "industry": {"industry", "sector", "vertical", "industry sector", "business sector"},
    "country": {"country", "country name", "nation", "hq country", "headquarters country"},
    "city": {"city", "town", "location city", "hq city", "headquarters city"},
    "linkedin_url": {
        "linkedin",
        "linkedin url",
        "linkedin profile",
        "linkedin page",
        "company linkedin",
        "linkedin company",
    },
    "notes": {"notes", "note", "comments", "comment", "remarks"},
}


def _normalize(header: str) -> str:
    text = re.sub(r"[^a-z0-9]+", " ", header.lower()).strip()
    return text.removeprefix("company ") if text in {"company website", "company industry", "company country"} else text


def suggest_mapping(columns: list[str]) -> dict[str, str]:
    """Best guess from header names; each column is used at most once."""
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for field, aliases in _ALIASES.items():
        for column in columns:
            if column not in used and (_normalize(column) in aliases or _normalize(column) == field.replace("_", " ")):
                mapping[field] = column
                used.add(column)
                break
    return mapping


def validate_mapping(mapping: dict[str, str | None], columns: list[str]) -> dict[str, str]:
    cleaned = {field: column for field, column in mapping.items() if column}
    unknown = set(cleaned) - set(TARGET_FIELDS)
    if unknown:
        raise InvalidFieldError("column_mapping", f"Unknown field(s): {', '.join(sorted(unknown))}")
    if "company_name" not in cleaned:
        raise InvalidFieldError("column_mapping", "Choose the column that holds the company name.")
    missing = [column for column in cleaned.values() if column not in columns]
    if missing:
        raise InvalidFieldError("column_mapping", f"Column(s) not in the file: {', '.join(missing)}")
    if len(set(cleaned.values())) != len(cleaned):
        raise InvalidFieldError("column_mapping", "Each column can be used for only one field.")
    return cleaned
