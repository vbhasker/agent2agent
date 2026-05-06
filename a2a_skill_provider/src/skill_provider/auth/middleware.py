"""Starlette middleware that enforces JWT bearer auth on A2A routes."""

from __future__ import annotations

import logging
from collections.abc import Iterable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from .verifier import JwtVerificationError, JwtVerifier

logger = logging.getLogger(__name__)


class JwtBearerMiddleware(BaseHTTPMiddleware):
    """Verifies the ``Authorization: Bearer <jwt>`` header on every request,
    except for paths in ``public_paths`` (which are served without auth).
    """

    def __init__(
        self,
        app: ASGIApp,
        verifier: JwtVerifier,
        *,
        public_paths: Iterable[str] = ("/healthz", "/.well-known/agent-card.json"),
    ):
        super().__init__(app)
        self._verifier = verifier
        self._public_paths = frozenset(public_paths)

    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        if request.url.path in self._public_paths:
            return await call_next(request)

        token = self._extract_bearer(request)
        if not token:
            return _unauthorized("missing bearer token")

        try:
            client = self._verifier.verify(token)
        except JwtVerificationError as exc:
            logger.warning("auth: rejected token (%s) from %s", exc, request.client)
            return _unauthorized(str(exc))

        request.state.authenticated_client = client
        logger.info(
            "auth: accepted token iss=%s sub=%s jti=%s",
            client.issuer,
            client.subject,
            client.jti,
        )
        return await call_next(request)

    @staticmethod
    def _extract_bearer(request: Request) -> str | None:
        header = request.headers.get("authorization")
        if not header:
            return None
        scheme, _, value = header.partition(" ")
        if scheme.lower() != "bearer" or not value:
            return None
        return value.strip()


def _unauthorized(detail: str) -> Response:
    return JSONResponse(
        {"error": "unauthorized", "detail": detail},
        status_code=401,
        headers={"WWW-Authenticate": 'Bearer error="invalid_token"'},
    )
