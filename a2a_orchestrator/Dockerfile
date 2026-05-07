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

RUN useradd --system --uid 1001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /app/keys \
    && chown -R app:app /app
USER app

ENTRYPOINT ["python", "-m", "orchestrator"]
CMD ["chat"]
