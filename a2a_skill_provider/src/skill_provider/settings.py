"""Runtime configuration for the skill provider, loaded from env vars."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Skill-provider settings.

    Read from environment variables (and an optional ``.env`` file). All values
    that touch authentication or transport security must be set explicitly in
    production - we deliberately do not provide insecure defaults for them.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="SKILL_PROVIDER_",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    host: str = "0.0.0.0"
    port: int = 8443
    public_base_url: str = Field(
        default="https://localhost:8443",
        description=(
            "Externally-reachable URL used in the AgentCard and validated as "
            "the JWT 'aud' claim."
        ),
    )

    google_api_key: str | None = Field(default=None, repr=False)
    model: str = "gemini-2.5-flash"

    auth_audience: str = Field(
        default="https://localhost:8443",
        description="Expected 'aud' claim on inbound JWTs.",
    )
    auth_issuers_dir: Path = Field(
        default=Path("./trusted_issuers"),
        description=(
            "Directory containing trusted-issuer public keys. Each file is a "
            "PEM-encoded RSA/ECDSA public key; the file *stem* is the expected "
            "JWT 'iss' claim (e.g. 'orchestrator-prod.pub' -> iss="
            "'orchestrator-prod')."
        ),
    )
    auth_clock_skew_seconds: int = 30
    auth_max_token_lifetime_seconds: int = 600
    auth_replay_cache_ttl_seconds: int = 600

    tls_cert_file: Path | None = None
    tls_key_file: Path | None = None
    tls_client_ca_file: Path | None = Field(
        default=None,
        description="If set, enables mTLS by requiring client certs signed by this CA.",
    )

    log_level: Annotated[str, Field(pattern=r"^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")] = "INFO"

    @field_validator("auth_issuers_dir")
    @classmethod
    def _coerce_issuers_dir(cls, v: Path) -> Path:
        return Path(v).expanduser()

    @property
    def tls_enabled(self) -> bool:
        return self.tls_cert_file is not None and self.tls_key_file is not None

    @property
    def mtls_enabled(self) -> bool:
        return self.tls_enabled and self.tls_client_ca_file is not None


def get_settings() -> Settings:
    return Settings()
