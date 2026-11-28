# One image serves both the web process and the transcoding worker.
# ffmpeg/ffprobe (pulled in by the Debian package, libx264 included) are what
# the worker uses to build the HLS ladder.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_DEV=1 \
    UV_FROZEN=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependencies first so the layer is cached across source-only changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-group dev --no-install-project

COPY . .
RUN uv sync --frozen --no-group dev

ENV PATH="/app/.venv/bin:${PATH}"

EXPOSE 5000

# Default process is the web server; the worker service overrides this.
CMD ["uv", "run", "python", "reelhost.py"]
