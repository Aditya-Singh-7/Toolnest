"""Application settings, loaded from the environment and validated at startup."""

import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    Field,
    SecretStr,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BACKEND_DIR / ".env"
# Folders the website build publishes. Uploaded files must never end up there.
PUBLIC_DIRS = (BACKEND_DIR.parent / "public", BACKEND_DIR.parent / "out")
PLACEHOLDER = "change-me"
# Room for the multipart headers around an uploaded file. The file itself is measured separately.
MULTIPART_OVERHEAD_BYTES = 65_536


class ConfigurationError(RuntimeError):
    """Invalid configuration. The message names settings but never contains their values."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        # Keeps secrets out of validation error messages.
        hide_input_in_errors=True,
    )

    # Defaults to the strictest mode, so a forgotten variable cannot expose the API docs.
    environment: Literal["development", "test", "production"] = "production"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    database_url: SecretStr
    queue_provider: Literal["redis", "cloud_tasks"] = "redis"
    # Not used with cloud_tasks: see SERVERLESS_ARCHITECTURE.md
    redis_url: SecretStr | None = Field(default=None, validate_default=True)
    health_token: SecretStr

    cors_origins: Annotated[list[str], NoDecode] = []
    # How many proxies add an address to X-Forwarded-For. 0: trust only what uvicorn was told to.
    # 1: the last address is the visitor's, as on Cloud Run. Entries before it can be forged.
    trusted_proxy_hops: int = Field(default=0, ge=0, le=5)

    max_request_body_bytes: int = Field(default=1_048_576, ge=1)
    request_timeout_seconds: float = Field(default=15, gt=0, le=300)

    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=50)
    db_pool_timeout_seconds: float = Field(default=5, gt=0, le=60)
    # libpq treats anything below 2 seconds as 2.
    db_connect_timeout_seconds: int = Field(default=3, ge=2, le=60)
    db_statement_timeout_ms: int = Field(default=5000, ge=100, le=300_000)
    redis_timeout_seconds: float = Field(default=2, gt=0, le=60)

    # Uploads and downloads
    max_upload_bytes: int = Field(default=26_214_400, ge=1024, le=1_073_741_824)
    # direct: through the API. presigned: straight to and from R2, with links the API signs
    transfer_mode: Literal["direct", "presigned"] = "direct"
    # How long a link works. Long enough for 25 MB at 1 Mbit/s
    transfer_link_seconds: int = Field(default=300, ge=30, le=900)
    upload_timeout_seconds: float = Field(default=120, gt=0, le=3600)
    download_timeout_seconds: float = Field(default=300, gt=0, le=3600)
    max_concurrent_uploads: int = Field(default=20, ge=1, le=1000)

    # Per visitor (IP address)
    max_concurrent_uploads_per_visitor: int = Field(default=3, ge=1)
    rate_limit_uploads_per_minute: int = Field(default=10, ge=1)
    rate_limit_uploads_per_hour: int = Field(default=60, ge=1)
    # 300 MB. At least one file of the largest size must fit: see _check_upload_allowance
    upload_bytes_per_hour: int = Field(default=314_572_800, ge=1024)
    rate_limit_jobs_per_minute: int = Field(default=20, ge=1)
    # Everything else: status, download, delete and diagnostics
    rate_limit_requests_per_minute: int = Field(default=240, ge=1)

    # Storage. Relative paths are relative to backend/.
    storage_provider: Literal["local", "r2"] = "local"
    local_storage_dir: Path = Path("var/storage")
    storage_min_free_bytes: int = Field(default=1_073_741_824, ge=0)
    # Uploads and results together, for either provider
    max_stored_bytes: int = Field(default=5_368_709_120, ge=1024)
    # Uploads may fill only this part, so that the jobs already accepted can store their results
    upload_storage_percent: int = Field(default=90, ge=1, le=100)
    # The usage diagnostic reports a problem from here on
    storage_alert_percent: int = Field(default=70, ge=1, le=100)
    r2_endpoint_url: str | None = None
    r2_bucket: str | None = None
    r2_access_key_id: SecretStr | None = None
    r2_secret_access_key: SecretStr | None = None
    r2_region: str = "auto"

    # Retention
    # An upload that no job has used. The first job extends it to FILE_RETENTION_SECONDS
    unused_upload_seconds: int = Field(default=600, ge=300, le=604_800)
    file_retention_seconds: int = Field(default=3600, ge=600, le=604_800)
    # Counted from the upload. Nothing derived from a file is offered for longer than this.
    file_max_lifetime_seconds: int = Field(default=7200, ge=600, le=604_800)
    metadata_retention_seconds: int = Field(default=604_800, ge=0)
    # The cleanup diagnostic reports a problem if the last success is older than this
    cleanup_max_age_seconds: int = Field(default=600, ge=60)
    # The queue diagnostic reports a problem if a job has waited longer than this for a worker
    queue_max_wait_seconds: int = Field(default=180, ge=10)
    # The failures diagnostic reports a problem if this many jobs failed within an hour for reasons
    # that lie with the service, not with the file
    failed_jobs_alert: int = Field(default=10, ge=1)

    # Jobs and workers
    # projects/PROJECT/locations/REGION/queues/QUEUE
    tasks_queue: str | None = None
    # The worker service's own address, without a path. Also the audience of its callers' tokens
    worker_url: str | None = None
    # The service accounts that Cloud Tasks and Cloud Scheduler call the worker as
    tasks_service_account: str | None = None
    scheduler_service_account: str | None = None
    # What keeps an untrusted file away from everything else: see "Worker isolation" in the README.
    # Cloud Run has no Landlock, so there each job runs in a Cloud Run sandbox
    isolation: Literal["landlock", "cloud_run_sandbox"] = "landlock"
    max_active_jobs: int = Field(default=100, ge=1)
    max_active_jobs_per_file: int = Field(default=3, ge=1)
    job_timeout_seconds: int = Field(default=60, ge=1, le=3600)
    job_max_retries: int = Field(default=2, ge=0, le=10)
    job_memory_limit_mb: int = Field(default=1024, ge=256)
    max_output_bytes: int = Field(default=104_857_600, ge=1024)
    max_pdf_pages: int = Field(default=500, ge=1)
    worker_threads: int = Field(default=2, ge=1, le=64)
    work_dir: Path = Path("var/work")

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @field_validator("database_url")
    @classmethod
    def _check_database_url(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
        except (ArgumentError, ValueError):
            raise ValueError("is not a valid database URL") from None
        if url.drivername != "postgresql+psycopg":
            raise ValueError("must start with postgresql+psycopg://")
        if not url.host or not url.database:
            raise ValueError("must include a host and a database name")
        return value

    @field_validator("redis_url")
    @classmethod
    def _check_redis_url(cls, value: SecretStr | None, info: ValidationInfo) -> SecretStr | None:
        if value is None:
            if info.data.get("queue_provider") == "redis":
                raise ValueError("is required with QUEUE_PROVIDER=redis")
            return None
        try:
            url = urlsplit(value.get_secret_value())
            valid = url.scheme in {"redis", "rediss"} and bool(url.hostname) and url.port != 0
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("must look like redis://host:port/db or rediss://host:port/db")
        return value

    @field_validator("health_token")
    @classmethod
    def _check_health_token(cls, value: SecretStr) -> SecretStr:
        token = value.get_secret_value()
        if len(token) < 32 or PLACEHOLDER in token:
            raise ValueError("must be a random value of at least 32 characters")
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("cors_origins")
    @classmethod
    def _check_origins(cls, value: list[str]) -> list[str]:
        for origin in value:
            try:
                url = urlsplit(origin)
                valid = (
                    url.scheme in {"http", "https"}
                    and bool(url.hostname)
                    and "*" not in origin
                    and "@" not in origin
                    and url.port != 0
                    # Browsers send exactly scheme://host[:port], in lower case.
                    and origin == f"{url.scheme}://{url.netloc}".lower()
                )
            except ValueError:
                valid = False
            if not valid:
                raise ValueError(
                    "must be exact origins such as https://example.com "
                    "(no wildcard, path or trailing slash)"
                )
        return value

    @field_validator("local_storage_dir", "work_dir")
    @classmethod
    def _check_private_directory(cls, value: Path) -> Path:
        path = (BACKEND_DIR / value).resolve()
        if any(path.is_relative_to(public) for public in PUBLIC_DIRS):
            raise ValueError("must not be inside a folder published by the website")
        return path

    @model_validator(mode="after")
    def _check_retention(self) -> "Settings":
        if self.file_max_lifetime_seconds < self.file_retention_seconds:
            raise ValueError("FILE_MAX_LIFETIME_SECONDS must not be below FILE_RETENTION_SECONDS")
        return self

    @model_validator(mode="after")
    def _check_upload_allowance(self) -> "Settings":
        if self.upload_bytes_per_hour < self.max_upload_bytes + MULTIPART_OVERHEAD_BYTES:
            raise ValueError("UPLOAD_BYTES_PER_HOUR must have room for a file of MAX_UPLOAD_BYTES")
        return self

    @model_validator(mode="after")
    def _check_r2(self) -> "Settings":
        if self.storage_provider == "r2":
            required = ("r2_endpoint_url", "r2_bucket", "r2_access_key_id", "r2_secret_access_key")
            missing = [name.upper() for name in required if not _plain(getattr(self, name))]
            if missing:
                raise ValueError(f"STORAGE_PROVIDER=r2 also requires {', '.join(missing)}")
            url = urlsplit(str(self.r2_endpoint_url))
            if url.scheme != "https" or not url.hostname:
                raise ValueError("R2_ENDPOINT_URL must start with https://")
            if url.path or url.query or url.fragment or "@" in url.netloc:
                raise ValueError("R2_ENDPOINT_URL must not contain a path, such as the bucket name")
        elif self.is_production and any(
            _plain(getattr(self, name))
            for name in ("r2_endpoint_url", "r2_bucket", "r2_access_key_id", "r2_secret_access_key")
        ):
            # Otherwise a forgotten setting would put users' files on the server's own disk.
            raise ValueError("R2 is configured, but STORAGE_PROVIDER is not r2")
        return self

    @model_validator(mode="after")
    def _check_queue(self) -> "Settings":
        if self.queue_provider == "redis":
            return self
        required = ("tasks_queue", "worker_url", "tasks_service_account")
        missing = [name.upper() for name in required if not getattr(self, name)]
        if missing:
            raise ValueError(f"QUEUE_PROVIDER=cloud_tasks also requires {', '.join(missing)}")
        if not re.fullmatch(r"projects/[\w:.-]+/locations/[\w-]+/queues/[\w-]+", self.tasks_queue):
            raise ValueError("TASKS_QUEUE must look like projects/P/locations/L/queues/Q")
        url = urlsplit(self.worker_url)
        if url.scheme != "https" or not url.hostname or url.path or url.query or "@" in url.netloc:
            raise ValueError("WORKER_URL must be https:// and a host, without a path")
        # A Cloud Run sandbox can read the files of its container, so there may be only one job.
        if self.isolation == "cloud_run_sandbox" and self.worker_threads != 1:
            raise ValueError("ISOLATION=cloud_run_sandbox requires WORKER_THREADS=1")
        return self

    @model_validator(mode="after")
    def _check_transfer(self) -> "Settings":
        if self.transfer_mode == "presigned":
            if self.storage_provider != "r2":
                raise ValueError("TRANSFER_MODE=presigned requires STORAGE_PROVIDER=r2")
            # A link must stop working before cleanup may forget the file it writes.
            if self.transfer_link_seconds + 180 > self.unused_upload_seconds:
                raise ValueError(
                    "TRANSFER_LINK_SECONDS must be 180 seconds below UNUSED_UPLOAD_SECONDS"
                )
        return self

    @model_validator(mode="after")
    def _check_production(self) -> "Settings":
        if self.is_production:
            password = make_url(self.database_url.get_secret_value()).password
            if not password or password == PLACEHOLDER:
                raise ValueError("DATABASE_URL must contain a real password in production")
            if any(not origin.startswith("https://") for origin in self.cors_origins):
                raise ValueError("CORS_ORIGINS must use https in production")
        return self


def _plain(value: str | SecretStr | None) -> str | None:
    return value.get_secret_value() if isinstance(value, SecretStr) else value


def load_settings(**overrides: object) -> Settings:
    """Build settings, converting validation failures into a message that is safe to print."""
    try:
        return Settings(**overrides)
    except ValidationError as exc:
        problems = [
            f"{'.'.join(str(part) for part in error['loc']).upper() or 'SETTINGS'}: {error['msg']}"
            for error in exc.errors(include_input=False, include_context=False, include_url=False)
        ]
    raise ConfigurationError("Invalid configuration:\n  " + "\n  ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return load_settings()
