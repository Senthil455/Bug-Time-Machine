# --- Bug Time Machine — API image --------------------------------------
FROM python:3.12-slim AS base

# Run as non-root; git is required by the Git Archaeologist.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system app \
    && useradd --system --gid app --home-dir /app app

WORKDIR /app

# Dependency layer (cached unless pyproject changes).
COPY backend/pyproject.toml backend/uv.lock ./
RUN pip install --no-cache-dir uv \
    && uv sync --frozen --no-dev --no-install-project

# docker CLI (client only) — used by the container execution backend to
# spawn sandbox containers; the daemon lives outside this image.
COPY --from=docker:27-cli /usr/local/bin/docker /usr/local/bin/docker

COPY backend/app ./app

# Writable locations for the non-root runtime user (default SQLite DB,
# investigation workspaces, temp checkouts).
RUN mkdir -p /work /repos \
    && chown -R app:app /app /work /repos

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    WORK_DIR=/work \
    PATH="/app/.venv/bin:$PATH"

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; \
        sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
