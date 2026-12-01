FROM python:3.12-slim-trixie AS builder

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project


FROM python:3.12-slim-trixie

RUN groupadd --system selfchart \
    && useradd --system --gid selfchart --no-create-home selfchart

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY alembic.ini manage.py ./
COPY alembic ./alembic
COPY app ./app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

USER selfchart
EXPOSE 8000

CMD ["sh", "-c", "mkdir -p \"$FILES_DIR\" && alembic upgrade head && exec fastapi run app/main.py --host 0.0.0.0 --port 8000"]
