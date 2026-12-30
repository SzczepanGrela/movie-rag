FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

COPY --from=ghcr.io/astral-sh/uv:0.11@sha256:77280f2f771df71f90786c314fe1bbc1e023feac652969bbf139c280babf2eb7 /uv /uvx /usr/local/bin/

# Fail the build if the Debian security update for login.defs is unavailable.
RUN apt-get update && apt-get upgrade -y \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' login.defs)" ge '1:4.17.5-0+deb13u1' \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home movierag

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

ENV HF_HOME=/app/.cache/huggingface
COPY app/search/embedder.py ./app/search/embedder.py
RUN --mount=type=secret,id=hf_token,required=true \
    HF_TOKEN=$(cat /run/secrets/hf_token) \
    .venv/bin/python -c "from app.search.embedder import GemmaEmbedder; GemmaEmbedder()"

COPY notices/gemma/ ./notices/gemma/
COPY app/ ./app/
COPY alembic.ini ./
COPY migrations/ ./migrations/

ARG RELEASE_REVISION=development
LABEL org.opencontainers.image.revision=$RELEASE_REVISION
ENV PATH="/app/.venv/bin:$PATH" \
    RELEASE_REVISION=$RELEASE_REVISION \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    PYTHONDONTWRITEBYTECODE=1
USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=5s --start-period=45s --retries=6 \
    CMD ["python", "-m", "app.healthcheck"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--timeout-graceful-shutdown", "30", "--no-access-log"]
