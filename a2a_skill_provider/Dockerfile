FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install .

# Drop privileges.
RUN useradd --system --uid 1001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /app/trusted_issuers \
    && chown -R app:app /app
USER app

EXPOSE 8443
ENV SKILL_PROVIDER_HOST=0.0.0.0 \
    SKILL_PROVIDER_PORT=8443

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8443/healthz', timeout=3); sys.exit(0)" || exit 1

CMD ["python", "-m", "skill_provider"]
