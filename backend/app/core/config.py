"""Application settings, loaded from environment variables.

No secrets have defaults: anything sensitive must come from the environment
(see the repository's .env.example).
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore", case_sensitive=False)

    # --- Application ---
    app_name: str = "Nexora"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    log_json: bool = True
    api_prefix: str = "/api"
    # Comma-separated list of allowed browser origins.
    cors_origins: str = "http://localhost:3000"

    # --- Database ---
    database_url: str = Field(
        ..., description="SQLAlchemy URL, e.g. postgresql+psycopg://user:pass@postgres:5432/nexora"
    )
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_echo: bool = False

    # --- File storage ---
    # Root for uploaded files and research artefacts. In Docker this is /app/storage, backed by
    # the uploads_data and research_data volumes; outside Docker it defaults to the repo's storage/.
    storage_root: Path = Path(__file__).resolve().parents[3] / "storage"

    # --- Spreadsheet import ---
    import_max_file_mb: int = Field(20, ge=1, le=500)
    import_max_rows: int = Field(50_000, ge=1)
    import_max_columns: int = Field(200, ge=1)
    import_preview_rows: int = Field(10, ge=1, le=100)
    # Limit on the unpacked size of an .xlsx (a zip archive), against "zip bombs".
    import_max_uncompressed_mb: int = Field(250, ge=1)

    # --- Redis / Celery ---
    redis_url: str = "redis://redis:6379/0"
    celery_broker_url: str | None = None
    celery_result_backend: str | None = None

    # --- Local AI ---
    ai_provider: Literal["ollama"] = "ollama"
    # y: Ollama runs as the `ollama` Docker service. n: use Ollama installed on the host computer.
    use_docker_ollama: bool = True
    # Leave empty to derive it from use_docker_ollama (see resolved_ollama_base_url).
    ollama_base_url: str = ""
    ollama_model: str = "qwen3:8b"
    ai_request_timeout_seconds: float = 180.0
    ai_context_tokens: int = Field(8192, ge=512, le=131072)
    ai_max_output_tokens: int = Field(1024, ge=16, le=32768)
    ai_temperature: float = Field(0.1, ge=0.0, le=2.0)
    ai_enable_thinking: bool = False
    # External (non-local) AI providers are refused unless this is explicitly enabled.
    ai_allow_external_providers: bool = False

    @model_validator(mode="after")
    def _refuse_example_secrets(self) -> "Settings":
        if self.environment == "production" and ":change_me@" in self.database_url:
            raise ValueError("DATABASE_URL still uses the example password 'change_me'; set a real one in .env")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def uploads_dir(self) -> Path:
        return self.storage_root / "uploads"

    @property
    def research_dir(self) -> Path:
        return self.storage_root / "research"

    @property
    def import_max_file_bytes(self) -> int:
        return self.import_max_file_mb * 1024 * 1024

    @property
    def resolved_ollama_base_url(self) -> str:
        if self.ollama_base_url.strip():
            return self.ollama_base_url.strip()
        return "http://ollama:11434" if self.use_docker_ollama else "http://host.docker.internal:11434"

    @property
    def ollama_location(self) -> str:
        """Human-readable description of where the model runs, for status messages."""
        return "Docker (ollama service)" if self.use_docker_ollama else "this computer (host Ollama)"

    @property
    def broker_url(self) -> str:
        return self.celery_broker_url or self.redis_url

    @property
    def result_backend(self) -> str:
        return self.celery_result_backend or self.redis_url


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
