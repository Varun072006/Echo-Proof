"""Fail-closed application configuration using Pydantic Settings v2."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _is_placeholder(val: str) -> bool:
    stripped = val.strip()
    return not stripped or "CHANGE_ME" in stripped.upper()


class Settings(BaseSettings):
    """Typed runtime settings. Refuses to start on insecure or missing required config."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["dev", "test", "production"] = "dev"
    app_debug: bool = False
    log_level: str = "INFO"

    database_url: SecretStr

    allowed_origins: str = "http://127.0.0.1:8080,http://localhost:8080"

    dev_insecure_localhost_cookies: bool = False
    session_cookie_name: str = "echoproof_session"
    session_ttl_seconds: int = Field(default=28800, ge=300, le=604800)
    session_pepper: SecretStr
    csrf_secret: SecretStr
    login_rate_limit_max_attempts: int = Field(default=10, ge=1, le=100)
    login_rate_limit_window_seconds: int = Field(default=300, ge=10, le=3600)

    # Comma-separated "key_id:base64_fernet_key" entries
    encryption_keys: SecretStr
    encryption_active_key_id: str = "v1"

    llm_provider: Literal["disabled", "gemini", "openai_compatible"] = "disabled"
    llm_allow_external_egress: bool = False
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-2.5-flash"
    openai_compat_base_url: str = ""
    openai_compat_api_key: SecretStr = SecretStr("")
    openai_compat_model: str = ""

    monitoring_allowed_hosts: str = "prometheus,alertmanager,loki,jaeger,localhost,127.0.0.1"
    monitoring_allowed_ports: str = "80,443,9090,9093,3100,16686"
    monitoring_request_timeout_seconds: int = Field(default=10, ge=1, le=60)

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def allowed_monitoring_hosts_list(self) -> list[str]:
        return [h.strip().lower() for h in self.monitoring_allowed_hosts.split(",") if h.strip()]

    @property
    def allowed_monitoring_ports_set(self) -> set[int]:
        ports: set[int] = set()
        for raw in self.monitoring_allowed_ports.split(","):
            raw = raw.strip()
            if raw:
                ports.add(int(raw))
        return ports

    @property
    def cookie_secure(self) -> bool:
        return not self.dev_insecure_localhost_cookies

    def parsed_encryption_keys(self) -> dict[str, bytes]:
        keys: dict[str, bytes] = {}
        raw = self.encryption_keys.get_secret_value()
        for item in raw.split(","):
            item = item.strip()
            if not item:
                continue
            if ":" not in item:
                raise ValueError("ENCRYPTION_KEYS entries must use 'key_id:fernet_key' format.")
            key_id, key_val = item.split(":", 1)
            key_id = key_id.strip()
            key_val = key_val.strip()
            if not key_id or _is_placeholder(key_val):
                raise ValueError("ENCRYPTION_KEYS contains an empty key ID or placeholder key.")
            key_bytes = key_val.encode("utf-8")
            # Validate immediately so misconfiguration fails closed at startup.
            Fernet(key_bytes)
            keys[key_id] = key_bytes
        if not keys:
            raise ValueError("At least one valid Fernet key is required in ENCRYPTION_KEYS.")
        return keys

    @model_validator(mode="after")
    def validate_security_invariants(self) -> Settings:
        if _is_placeholder(self.database_url.get_secret_value()):
            raise ValueError("DATABASE_URL must be configured and non-placeholder.")

        pepper = self.session_pepper.get_secret_value()
        if _is_placeholder(pepper) or len(pepper) < 32:
            raise ValueError("SESSION_PEPPER must be at least 32 characters and non-placeholder.")

        csrf = self.csrf_secret.get_secret_value()
        if _is_placeholder(csrf) or len(csrf) < 32:
            raise ValueError("CSRF_SECRET must be at least 32 characters and non-placeholder.")

        keys = self.parsed_encryption_keys()
        if self.encryption_active_key_id not in keys:
            raise ValueError(
                f"ENCRYPTION_ACTIVE_KEY_ID '{self.encryption_active_key_id}' "
                "is not present in ENCRYPTION_KEYS."
            )

        if self.app_env == "production":
            if self.dev_insecure_localhost_cookies:
                raise ValueError(
                    "DEV_INSECURE_LOCALHOST_COOKIES cannot be true when APP_ENV=production."
                )
            if self.app_debug:
                raise ValueError("APP_DEBUG cannot be true when APP_ENV=production.")
            if "*" in self.allowed_origins_list:
                raise ValueError("Wildcard CORS origins are forbidden in production.")
        elif self.dev_insecure_localhost_cookies:
            # Restrict insecure cookie dev exception to localhost/127.0.0.1 origins only.
            for origin in self.allowed_origins_list:
                if not (
                    origin.startswith("http://127.0.0.1")
                    or origin.startswith("http://localhost")
                    or origin.startswith("https://")
                ):
                    raise ValueError(
                        "DEV_INSECURE_LOCALHOST_COOKIES=true only permits localhost/127.0.0.1 "
                        f"or https origins, got '{origin}'."
                    )

        if (
            self.llm_provider == "gemini"
            and not self.llm_allow_external_egress
        ):
            raise ValueError(
                "LLM_ALLOW_EXTERNAL_EGRESS must be explicitly true to enable Gemini."
            )

        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached validated Settings instance."""
    return Settings()  # type: ignore[call-arg]
