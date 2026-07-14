FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        gdal-bin \
        libgdal-dev \
    && rm -rf /var/lib/apt/lists/*

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --no-dev

# Only the headless shell, not the full Chromium. ZooplaClient always launches
# with headless=True, which Playwright resolves to the chromium-headless-shell
# binary, so installing the full browser as well is a 179MB download and ~380MB
# of image for something nothing ever launches — dead weight on any host, and
# slowest to pay for on the Pi, which builds this natively on four ARM cores.
# Anything that needs headless=False (or channel="chromium") must drop this flag.
RUN uv run playwright install --with-deps --only-shell chromium

COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# Bake the operational scripts into the image so the container is self-contained:
# docker-compose.pi.yml runs /app/scripts/fail_orphaned_runs.py at boot without a
# ./scripts bind mount. Placed after the dependency sync so editing a script only
# rebuilds this thin final layer. The local docker-compose.yml still bind-mounts
# ./scripts over this with identical content, so dev is unaffected.
COPY scripts ./scripts

EXPOSE 3000 8501
