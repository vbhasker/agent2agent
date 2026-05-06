"""Runtime configuration for the orchestrator."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Orchestrator settings.

    Read from env vars and an optional ``.env`` file. Values that affect
    authentication or transport security have no insecure defaults.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="ORCHESTRATOR_",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    google_api_key: str | None = Field(default=None, repr=False)
    model: str = "gemini-2.5-flash"

    skill_provider_url: str = Field(
        default="http://localhost:8443",
        description="Base URL of the skill-provider A2A server.",
    )
    skill_provider_audience: str = Field(
        default="http://localhost:8443",
        description="Value to put in the JWT 'aud' claim.",
    )

    # Identity used by this orchestrator when minting JWTs.
    client_id: str = Field(
        default="orchestrator-local",
        description=(
            "JWT 'iss' (and 'sub') value. The skill provider must have the "
            "matching public key under this id in its trusted issuers store."
        ),
    )
    private_key_file: Path = Field(
        default=Path("./keys/orchestrator.key"),
        description="PEM-encoded private key used to sign JWTs.",
    )
    private_key_passphrase: str | None = Field(default=None, repr=False)
    jwt_algorithm: Annotated[
        str,
        Field(pattern=r"^(RS256|RS384|RS512|ES256|ES384)$"),
    ] = "RS256"
    jwt_lifetime_seconds: int = 300
    jwt_scopes: list[str] = Field(
        default_factory=list,
        description="Scopes to embed in the JWT 'scope' claim.",
    )

    # mTLS (optional - additional defense in depth).
    tls_client_cert_file: Path | None = None
    tls_client_key_file: Path | None = None
    tls_ca_bundle_file: Path | None = None
    tls_verify: bool = True

    request_timeout_seconds: float = 60.0

    log_level: Annotated[str, Field(pattern=r"^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")] = "INFO"

    @property
    def mtls_enabled(self) -> bool:
        return self.tls_client_cert_file is not None and self.tls_client_key_file is not None


def get_settings() -> Settings:
    return Settings()
