"""Settings shared by the API, database, and notification service."""

import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND_DIR / ".env")
load_dotenv(BACKEND_DIR.parent / ".env")

DEV_ORIGINS = (
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:4173",
    "http://localhost:4173",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
)
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")


def _list_setting(name: str, default: tuple[str, ...] = ()) -> tuple[str, ...]:
    return tuple(item.strip() for item in os.getenv(name, ",".join(default)).split(",") if item.strip())


def normalize_database_url(database_url: str) -> str:
    """Normalize managed-PostgreSQL URL schemes for SQLAlchemy + psycopg2."""
    database_url = database_url.strip()
    if database_url.startswith("postgres://"):
        return "postgresql+psycopg2://" + database_url[len("postgres://") :]
    if database_url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + database_url[len("postgresql://") :]
    if database_url.startswith("postgresql+psycopg://"):
        return "postgresql+psycopg2://" + database_url[len("postgresql+psycopg://") :]
    return database_url


class Settings:
    def __init__(self) -> None:
        mode = os.getenv("PIPELINEGUARD_ENV", "development")
        if mode not in {"development", "production"}:
            raise RuntimeError("PIPELINEGUARD_ENV must be development or production")
        self.production = mode == "production"
        raw_loopback = os.getenv("PIPELINEGUARD_LOOPBACK_ACCESS", "false").lower() == "true"
        self._loopback_env_enabled = raw_loopback
        self.loopback_access = not self.production and raw_loopback
        self.serve_dashboard = os.getenv("PIPELINEGUARD_SERVE_DASHBOARD", "false").lower() == "true"
        self.allowed_hosts = _list_setting("PIPELINEGUARD_ALLOWED_HOSTS", () if self.production else LOCAL_HOSTS)
        self.origins = _list_setting("PIPELINEGUARD_ALLOWED_ORIGINS", () if self.production else DEV_ORIGINS)
        self.database_url = normalize_database_url(
            os.getenv("DATABASE_URL") or ("" if self.production else "sqlite:///./pipelineguard.db")
        )
        self.jwt_secret = os.getenv("PIPELINEGUARD_JWT_SECRET", "")
        self.operator_api_token = os.getenv("PIPELINEGUARD_OPERATOR_API_TOKEN", "")
        self.scanner_api_token = os.getenv("PIPELINEGUARD_SCANNER_API_TOKEN", "")
        self.access_enabled = os.getenv("PIPELINEGUARD_ACCESS_ENABLED", "false").lower() == "true"
        self.access_policy_path = os.getenv("PIPELINEGUARD_ACCESS_POLICY", "").strip()
        self.allow_dev_role_header = (
            os.getenv("PIPELINEGUARD_ALLOW_DEV_ROLE_HEADER", "false").lower() == "true"
        )
        self.ingest_scan_enabled = os.getenv("PIPELINEGUARD_INGEST_SCAN_ENABLED", "false").lower() == "true"
        self.github_proxy_enabled = (
            os.getenv("PIPELINEGUARD_GITHUB_PROXY_ENABLED", "false").lower() == "true"
        )
        self.github_api_base_url = os.getenv(
            "PIPELINEGUARD_GITHUB_API_BASE_URL", "https://api.github.com"
        ).strip().rstrip("/")
        self.github_allowed_hosts = _list_setting(
            "PIPELINEGUARD_GITHUB_ALLOWED_HOSTS", ("api.github.com",)
        )
        self.github_proxy_token_env = os.getenv("PIPELINEGUARD_GITHUB_PROXY_TOKEN_ENV", "GITHUB_TOKEN").strip()
        self.github_proxy_timeout_seconds = float(
            os.getenv("PIPELINEGUARD_GITHUB_PROXY_TIMEOUT", "10.0")
        )
        self.github_proxy_max_bytes = int(
            os.getenv("PIPELINEGUARD_GITHUB_PROXY_MAX_BYTES", str(256 * 1024))
        )
        self.github_proxy_rate_limit_per_min = int(
            os.getenv("PIPELINEGUARD_GITHUB_PROXY_RATE_LIMIT", "30")
        )
        self.demo_mode = os.getenv("PIPELINEGUARD_DEMO_MODE", "false").lower() == "true"
        self.scan_on_connect = os.getenv("PIPELINEGUARD_SCAN_ON_CONNECT", "true").lower() == "true"
        self.scan_max_files = int(os.getenv("PIPELINEGUARD_SCAN_MAX_FILES", "25"))
        self.scan_max_file_bytes = int(os.getenv("PIPELINEGUARD_SCAN_MAX_FILE_BYTES", str(256 * 1024)))
        self.scan_max_total_bytes = int(os.getenv("PIPELINEGUARD_SCAN_MAX_TOTAL_BYTES", str(1024 * 1024)))
        self.scan_rate_limit_per_min = int(os.getenv("PIPELINEGUARD_SCAN_RATE_LIMIT", "20"))
        self.public_connect_rate_limit_per_min = int(
            os.getenv("PIPELINEGUARD_PUBLIC_CONNECT_RATE_LIMIT", "10")
        )
        self.scan_max_concurrent = int(os.getenv("PIPELINEGUARD_MAX_CONCURRENT_SCANS", "4"))
        self.scan_timeout_seconds = float(
            os.getenv("PIPELINEGUARD_SCAN_TIMEOUT_SECONDS", "30.0")
        )
        self.scan_cooldown_seconds = float(
            os.getenv("PIPELINEGUARD_SCAN_COOLDOWN_SECONDS", "10.0")
        )
        self.scan_all_delay_seconds = float(
            os.getenv("PIPELINEGUARD_SCAN_ALL_DELAY_SECONDS", "0.35")
        )
        self.metrics_enabled = os.getenv("PIPELINEGUARD_METRICS_ENABLED", "false").lower() == "true"
        self.metrics_token = os.getenv("PIPELINEGUARD_METRICS_TOKEN", "")
        self.json_logging_enabled = (
            os.getenv("PIPELINEGUARD_JSON_LOGGING", "false").lower() == "true"
        )

    def validate(self) -> None:
        if self.github_proxy_timeout_seconds <= 0 or self.github_proxy_max_bytes < 1024:
            raise RuntimeError("Invalid GitHub proxy timeout or max bytes configuration")
        if self.github_proxy_rate_limit_per_min < 1:
            raise RuntimeError("PIPELINEGUARD_GITHUB_PROXY_RATE_LIMIT must be >= 1")
        if self.scan_max_files < 1 or self.scan_max_file_bytes < 1024 or self.scan_max_total_bytes < self.scan_max_file_bytes:
            raise RuntimeError("Invalid scan file count or byte budget configuration")
        if self.scan_rate_limit_per_min < 1:
            raise RuntimeError("PIPELINEGUARD_SCAN_RATE_LIMIT must be >= 1")
        if self.public_connect_rate_limit_per_min < 1:
            raise RuntimeError("PIPELINEGUARD_PUBLIC_CONNECT_RATE_LIMIT must be >= 1")
        if self.scan_max_concurrent < 1:
            raise RuntimeError("PIPELINEGUARD_MAX_CONCURRENT_SCANS must be >= 1")
        if self.scan_timeout_seconds <= 0:
            raise RuntimeError("PIPELINEGUARD_SCAN_TIMEOUT_SECONDS must be > 0")
        if self.scan_cooldown_seconds < 0:
            raise RuntimeError("PIPELINEGUARD_SCAN_COOLDOWN_SECONDS must be >= 0")
        if self.scan_all_delay_seconds < 0:
            raise RuntimeError("PIPELINEGUARD_SCAN_ALL_DELAY_SECONDS must be >= 0")
        if not self.allowed_hosts or any("*" in host for host in self.allowed_hosts):
            raise RuntimeError("PIPELINEGUARD_ALLOWED_HOSTS must list trusted hostnames")
        for origin in self.origins:
            parsed = urlsplit(origin)
            schemes = {"https"} if self.production else {"http", "https"}
            if (
                parsed.scheme not in schemes or not parsed.hostname or parsed.username is not None
                or parsed.path or parsed.query or parsed.fragment or "*" in parsed.netloc
            ):
                raise RuntimeError("PIPELINEGUARD_ALLOWED_ORIGINS must list exact origins")
        if not self.production:
            return
        if self._loopback_env_enabled:
            raise RuntimeError("PIPELINEGUARD_LOOPBACK_ACCESS must be false in production")
        if self.demo_mode:
            raise RuntimeError("PIPELINEGUARD_DEMO_MODE must be false in production")
        if not self.database_url:
            raise RuntimeError("DATABASE_URL is required in production")
        if not self.database_url.startswith("postgresql+"):
            raise RuntimeError("DATABASE_URL must use PostgreSQL in production")
        if not self.origins:
            raise RuntimeError("PIPELINEGUARD_ALLOWED_ORIGINS must list explicit HTTPS origins in production")
        self.validate_auth()

    def validate_auth(self) -> None:
        weak_defaults = {"changeme", "default", "secret", "password", "pipelineguard"}
        jwt_lower = self.jwt_secret.strip().lower()
        operator_lower = self.operator_api_token.strip().lower()
        scanner_lower = self.scanner_api_token.strip().lower()
        if (
            len(self.operator_api_token.encode()) < 32
            or len(self.scanner_api_token.encode()) < 32
            or self.operator_api_token == self.scanner_api_token
            or operator_lower in weak_defaults
            or scanner_lower in weak_defaults
            or self.operator_api_token.startswith("pipelineguard_operator_")
            or self.scanner_api_token.startswith("pipelineguard_scanner_")
            or (self.jwt_secret and len(self.jwt_secret.encode()) < 32)
            or (self.jwt_secret and self.jwt_secret in {self.operator_api_token, self.scanner_api_token})
            or (self.jwt_secret and jwt_lower in weak_defaults)
            or (self.jwt_secret and self.jwt_secret.startswith("pipelineguard_secret_"))
        ):
            raise RuntimeError("Configure independent operator and scanner API tokens, and a valid optional JWT secret")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.validate()
    return settings
