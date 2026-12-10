"""Application settings, loaded from environment variables.

No secrets have defaults: anything sensitive must come from the environment
(see the repository's .env.example).
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BUILTIN_CRAWL_DENYLIST = (
    "linkedin.com",
    "facebook.com",
    "instagram.com",
    "x.com",
    "twitter.com",
    "tiktok.com",
    "youtube.com",
    "google.com",
    "bing.com",
    "glassdoor.com",
    "indeed.com",
    "crunchbase.com",
    "zoominfo.com",
)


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

    # --- Website crawling ---
    crawl_max_pages: int = Field(12, ge=1, le=100)  # pages fetched per company per crawl
    crawl_max_depth: int = Field(2, ge=0, le=4)  # link hops from the start page
    crawl_max_per_category: int = Field(3, ge=1, le=20)
    crawl_max_candidates: int = Field(60, ge=1, le=500)  # relevant pages considered per crawl
    crawl_max_links_considered: int = Field(500, ge=10)  # links examined per page
    crawl_page_timeout_seconds: float = Field(30, ge=5, le=180)
    crawl_job_timeout_seconds: int = Field(600, ge=60, le=7200)
    crawl_page_retries: int = Field(2, ge=0, le=5)
    crawl_retry_backoff_seconds: float = Field(3, ge=0, le=60)
    # Minimum gap between requests to the same domain, across all workers (robots.txt Crawl-delay
    # is honoured when larger, up to crawl_max_crawl_delay_seconds).
    crawl_domain_delay_seconds: float = Field(2.0, ge=0.5, le=60)
    crawl_max_crawl_delay_seconds: float = Field(30, ge=1, le=300)
    crawl_max_page_bytes: int = Field(5 * 1024 * 1024, ge=100_000)  # rendered HTML per page
    crawl_max_connection_bytes: int = Field(15 * 1024 * 1024, ge=1_000_000)  # any single download
    crawl_max_text_chars: int = Field(100_000, ge=1_000)  # extracted text stored per page
    crawl_allowed_ports: str = "80,443"
    # Comma-separated domains. Allowlist empty = any public domain. The denylist is the built-in
    # list (social networks, search engines, data brokers whose terms forbid crawling) plus these.
    crawl_domain_allowlist: str = ""
    crawl_domain_denylist_extra: str = ""
    crawl_user_agent: str = "NexoraResearchBot/0.1 (company research; respects robots.txt)"
    # Only for tests: let the network guard reach private addresses. Never enable in deployment.
    crawl_allow_private_networks: bool = False

    # --- Website discovery ---
    # "none" until an approved search provider is configured.
    search_provider: Literal["none"] = "none"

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
    ollama_model: str = "qwen3.5:9b"
    # Seconds one model call may take. On a CPU-only machine a 9B model reads ~10 tokens/s and
    # writes ~2 tokens/s, so a research call can take several minutes; raise this accordingly.
    ai_timeout: float = Field(300, ge=10, le=7200)
    # How long Ollama keeps the model in memory after a call (avoids reloading between jobs).
    ai_keep_alive: str = "30m"
    ai_context_tokens: int = Field(8192, ge=512, le=131072)
    ai_max_output_tokens: int = Field(2048, ge=16, le=32768)
    ai_temperature: float = Field(0.1, ge=0.0, le=2.0)
    ai_enable_thinking: bool = False
    # Company research: website text sent to the model per research run, invalid-reply retries,
    # and whether research starts automatically after a successful crawl.
    ai_max_input_chars: int = Field(12_000, ge=1_000, le=400_000)
    ai_max_chars_per_source: int = Field(3_000, ge=500, le=100_000)
    ai_max_retries: int = Field(2, ge=0, le=5)
    ai_auto_research_after_crawl: bool = True
    # Look for sales opportunities automatically after AI research completes.
    ai_auto_discover_opportunities: bool = True

    # --- Sign-in ---
    session_ttl_hours: int = Field(12, ge=1, le=720)  # a session ends this long after sign-in
    session_idle_minutes: int = Field(240, ge=5, le=10080)  # ...or after this long without use
    # Send the session cookie only over HTTPS. Defaults to on in production.
    session_cookie_secure: bool | None = None
    login_max_failures: int = Field(5, ge=3, le=20)  # failed sign-ins before the account is locked
    login_lockout_minutes: int = Field(15, ge=1, le=1440)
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
    def crawl_ports(self) -> frozenset[int]:
        return frozenset(int(p) for p in self.crawl_allowed_ports.split(",") if p.strip().isdigit())

    @property
    def crawl_allowlist(self) -> tuple[str, ...]:
        return tuple(d.strip().lower().lstrip(".") for d in self.crawl_domain_allowlist.split(",") if d.strip())

    @property
    def crawl_denylist(self) -> tuple[str, ...]:
        extra = (d.strip().lower().lstrip(".") for d in self.crawl_domain_denylist_extra.split(",") if d.strip())
        return (*BUILTIN_CRAWL_DENYLIST, *extra)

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
