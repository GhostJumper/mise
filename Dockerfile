# syntax=docker/dockerfile:1

ARG PYTHON_VERSION=3.13

FROM python:${PYTHON_VERSION}-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    COPILOT_CLI_EXTRACT_DIR=/opt/copilot-runtime
WORKDIR /app

# Dependencies first so they stay cached when only the source changes.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev --no-install-project

COPY pyproject.toml uv.lock README.md LICENSE ./
COPY mise ./mise
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

# Bake the Copilot runtime into the image instead of downloading it on first request.
RUN /app/.venv/bin/python -m copilot download-runtime --in-process


FROM python:${PYTHON_VERSION}-slim-bookworm
LABEL org.opencontainers.image.title="Mise" \
      org.opencontainers.image.description="Rezepte als tabellarische Rezepte – metrisch, deutsch, via GitHub Copilot SDK." \
      org.opencontainers.image.source="https://github.com/Unrea1/mise" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

RUN useradd --create-home --uid 10001 mise \
    && mkdir /data && chown mise:mise /data

COPY --from=build --chown=mise:mise /opt/copilot-runtime /opt/copilot-runtime
COPY --from=build /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    COPILOT_CLI_EXTRACT_DIR=/opt/copilot-runtime \
    COPILOT_SKIP_CLI_DOWNLOAD=1 \
    MISE_DB=/data/recipes.db

USER mise
WORKDIR /home/mise
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=4)"]

CMD ["mise", "--host", "0.0.0.0", "--port", "8000"]
