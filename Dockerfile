# Rust toolchain for building the flathunt._core extension. It is only ever
# bind-mounted into the build step below, so none of it lands in the final
# image. Keep the version in step with rust-toolchain.toml.
FROM rust:1.100.1-slim AS rust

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
#
# --no-sync: playwright is already in the venv from the step above. Without it
# `uv run` would sync the whole project first, which means compiling the Rust
# extension here -- before the sources or the toolchain are present.
RUN uv run --no-sync playwright install --with-deps --only-shell chromium

# Installing the project compiles the Rust extension (maturin), dropping the
# .so into src/flathunt/. The toolchain is borrowed from the rust stage for
# this step only (read-only, hence CARGO_HOME pointing at a writable cache
# mount instead). The cargo registry and target dir are cache mounts so a
# redeploy that touches only Python recompiles nothing -- which matters on the
# Pi, where a cold release build is the slow part.
COPY Cargo.toml Cargo.lock ./
COPY crates ./crates
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,from=rust,source=/usr/local/rustup,target=/usr/local/rustup \
    --mount=type=bind,from=rust,source=/usr/local/cargo,target=/usr/local/cargo \
    --mount=type=cache,target=/cargo-home \
    --mount=type=cache,target=/cargo-target \
    RUSTUP_HOME=/usr/local/rustup CARGO_HOME=/cargo-home \
    CARGO_TARGET_DIR=/cargo-target PATH=/usr/local/cargo/bin:$PATH \
    uv sync --frozen --no-dev \
    && python -c "import numpy; from flathunt import _core; _core.sum_f64(numpy.ones(3))"

# Bake the operational scripts into the image so the container is self-contained:
# docker-compose.pi.yml runs /app/scripts/fail_orphaned_runs.py at boot without a
# ./scripts bind mount. Placed after the dependency sync so editing a script only
# rebuilds this thin final layer. The local docker-compose.yml still bind-mounts
# ./scripts over this with identical content, so dev is unaffected.
COPY scripts ./scripts

# The daemon and webserver's workspace file (see docker-compose.pi.yml).
COPY deploy ./deploy

EXPOSE 3000 8501
