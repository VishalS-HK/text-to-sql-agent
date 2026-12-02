# The API image. Two stages: the first installs dependencies with uv, the second
# copies only the finished virtualenv and the code, so uv and its cache stay out.
#   docker build -t text2sql-backend backend

FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /bin/uv
# Compile .pyc now (faster start), copy files out of the cache instead of linking,
# and use the image's Python rather than downloading one.
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0
WORKDIR /app
# Dependencies first: this layer is reused until pyproject.toml or uv.lock change.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim
WORKDIR /app
# Same path as in the build stage: a virtualenv's scripts point at their own location.
COPY --from=build /app/.venv /app/.venv
COPY app ./app
# Run as a normal user. /data holds the SQLite session store; mount a volume there.
RUN useradd --create-home app && mkdir /data && chown app /data
USER app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    SESSIONS_DB_PATH=/data/sessions.db \
    LOG_FORMAT=json
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
# `fastapi run` is the production server (no auto-reload). It binds 0.0.0.0, which a
# container needs: 127.0.0.1 would only be reachable from inside the container.
CMD ["fastapi", "run", "app/main.py", "--port", "8000"]
