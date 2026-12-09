"""Local file storage for uploads and research artefacts."""

from pathlib import Path

from app.core.config import get_settings


def storage_dirs() -> dict[str, Path]:
    settings = get_settings()
    return {"uploads": settings.uploads_dir, "research": settings.research_dir}


def ensure_storage_dirs() -> None:
    for path in storage_dirs().values():
        path.mkdir(parents=True, exist_ok=True)
