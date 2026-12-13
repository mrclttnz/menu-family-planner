import os
import re
from typing import List

from pydantic import ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# SEC-F05 (#142): keys published in the repository (config default, compose fallback, env example
# placeholders). Anyone who has read the repository can sign tokens with them, so production refuses
# them. tests/test_config_and_jwt.py reads every SECRET_KEY assignment in the tracked files (docs
# included), so a new placeholder anywhere fails the suite until it is rejected here too.
PUBLISHED_SECRET_KEYS = frozenset({
    "menu-design-dev-secret-key-change-in-production-min-32-chars-long!",
    "menu-design-production-secret-key-must-be-changed-in-prod-min-32-chars!",
    "generate_a_secure_random_string_at_least_32_characters_long!",
    "CHANGEME_GENERATE_WITH_OPENSSL_RAND_HEX_32_MIN_32_CHARS!",
    # docs/DEPLOYMENT_DOCKER_EXTERNAL.md templates (English now, Italian in the git history)
    "replace_with_a_random_secret_key_at_least_32_characters!",
    "sostituisci_con_chiave_casuale_segreta_minimo_32_caratteri!",
})
# Words that only a placeholder contains; a generated key (openssl rand) never does.
PLACEHOLDER_KEY_MARKERS = (
    "change", "generate", "placeholder", "example", "replace", "random", "secret", "your-", "your_",
    "sostituisci", "chiave", "segret", "casuale",
)


def is_published_secret_key(value: str) -> bool:
    """True if `value` is a repository-published key or looks like a placeholder (SEC-F05)."""
    stripped = value.strip()
    lowered = stripped.lower()
    return stripped in PUBLISHED_SECRET_KEYS or any(marker in lowered for marker in PLACEHOLDER_KEY_MARKERS)


# Positive format rule for production keys (what `openssl rand -hex 32` or `secrets.token_urlsafe` produce).
SECRET_KEY_FORMAT_RE = re.compile(r"[A-Za-z0-9_-]+")  # used with fullmatch: `$` would accept a trailing newline
MIN_SECRET_KEY_DISTINCT_CHARS = 10

# SEC-F17: an unknown value (e.g. "prod") silently skipped the production checks; now it is refused at startup.
KNOWN_ENVIRONMENTS = frozenset({"development", "test", "testing", "production"})


def normalize_environment(value: str) -> str:
    return str(value).strip().lower()


def is_production(environment: str) -> bool:
    """The single definition of "production", used by the settings validators and the HSTS header."""
    return normalize_environment(environment) == "production"


class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    SECRET_KEY: str = "menu-design-dev-secret-key-change-in-production-min-32-chars-long!"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days
    DATABASE_URL: str = "sqlite:///./app.db"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    # Auth rate limiting (SEC-F02): max attempts per client IP per minute, per endpoint
    AUTH_RATE_LIMIT_ENABLED: bool = True
    AUTH_RATE_LIMIT_PER_MINUTE: int = 10
    # Per-account login throttling (#35, ADR-0002): failed logins per normalized email in a sliding
    # window; above it the email gets 429 until the oldest failure leaves the window (never a permanent lock).
    AUTH_ACCOUNT_FAILED_LOGIN_LIMIT: int = 10
    AUTH_ACCOUNT_WINDOW_SECONDS: int = 900
    # Per-household quotas (#169, app/core/quotas.py): the most users, members, dishes and tags one household can store.
    MAX_USERS_PER_HOUSEHOLD: int = 50
    MAX_MEMBERS_PER_HOUSEHOLD: int = 50
    MAX_DISHES_PER_HOUSEHOLD: int = 5000
    MAX_TAGS_PER_HOUSEHOLD: int = 500
    # Comma-separated IPs/CIDRs of reverse proxies whose CF-Connecting-IP / X-Forwarded-For
    # headers are trusted (e.g. the docker network of cloudflared). Empty = never trust them.
    TRUSTED_PROXY_IPS: str = ""
    # One-off consent for the first boot of a pre-Alembic database that contains duplicate dishes
    # (same title ignoring case/whitespace in a household): the legacy fix-up MERGES/DELETES them.
    ALLOW_LEGACY_DEDUP: bool = False

    model_config = SettingsConfigDict(
        env_file=os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )

    @field_validator("AUTH_RATE_LIMIT_PER_MINUTE", "AUTH_ACCOUNT_FAILED_LOGIN_LIMIT", "AUTH_ACCOUNT_WINDOW_SECONDS")
    @classmethod
    def validate_rate_limit(cls, v: int, info: ValidationInfo) -> int:
        if v < 1:
            raise ValueError(f"{info.field_name} must be >= 1 (use AUTH_RATE_LIMIT_ENABLED=false to disable).")
        return v

    @field_validator("MAX_USERS_PER_HOUSEHOLD", "MAX_MEMBERS_PER_HOUSEHOLD", "MAX_DISHES_PER_HOUSEHOLD", "MAX_TAGS_PER_HOUSEHOLD")
    @classmethod
    def validate_quota(cls, v: int, info: ValidationInfo) -> int:
        if v < 1:
            raise ValueError(f"{info.field_name} must be >= 1.")
        return v

    @field_validator("ENVIRONMENT")
    @classmethod
    def validate_environment(cls, v: str) -> str:
        if normalize_environment(v) not in KNOWN_ENVIRONMENTS:
            raise ValueError(
                f"ENVIRONMENT must be one of {sorted(KNOWN_ENVIRONMENTS)} (case-insensitive); "
                "an unknown value would skip the production checks."
            )
        return v

    @field_validator("SECRET_KEY")
    @classmethod
    def validate_secret_key(cls, v: str, info) -> str:
        if len(v) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters long for security.")
        production = is_production(info.data.get("ENVIRONMENT", "development"))
        if production and is_published_secret_key(v):
            raise ValueError(
                "This SECRET_KEY is a default or placeholder published in the repository and is not allowed "
                "in production. Generate one with: openssl rand -hex 32"
            )
        if production and (
            not SECRET_KEY_FORMAT_RE.fullmatch(v) or len(set(v)) < MIN_SECRET_KEY_DISTINCT_CHARS
        ):
            raise ValueError(
                "SECRET_KEY must look generated in production: only letters, digits, '-' and '_', with at least "
                f"{MIN_SECRET_KEY_DISTINCT_CHARS} distinct characters. Generate one with: openssl rand -hex 32"
            )
        return v

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


settings = Settings()
