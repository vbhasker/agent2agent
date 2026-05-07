"""``python -m skill_provider`` entrypoint."""

from __future__ import annotations

import logging

import uvicorn

from .logging_config import configure_logging
from .server import build_app
from .settings import get_settings

logger = logging.getLogger(__name__)


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info(
        "starting a2a-skill-provider on %s:%s (tls=%s, mtls=%s) public_base_url=%s",
        settings.host,
        settings.port,
        settings.tls_enabled,
        settings.mtls_enabled,
        settings.public_base_url,
    )

    app = build_app(settings)

    uvicorn_kwargs: dict = {
        "host": settings.host,
        "port": settings.port,
        "log_level": settings.log_level.lower(),
    }
    if settings.tls_enabled:
        uvicorn_kwargs["ssl_certfile"] = str(settings.tls_cert_file)
        uvicorn_kwargs["ssl_keyfile"] = str(settings.tls_key_file)
    if settings.mtls_enabled:
        import ssl

        uvicorn_kwargs["ssl_ca_certs"] = str(settings.tls_client_ca_file)
        uvicorn_kwargs["ssl_cert_reqs"] = ssl.CERT_REQUIRED

    uvicorn.run(app, **uvicorn_kwargs)


if __name__ == "__main__":
    main()
