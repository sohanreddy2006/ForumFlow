FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

RUN addgroup --system forumflow \
    && adduser --system --ingroup forumflow --home /app forumflow

COPY pyproject.toml ./

RUN pip install --no-cache-dir uv \
    && uv sync --no-dev --no-install-project

COPY src ./src
COPY .env.example ./.env.example

RUN chown -R forumflow:forumflow /app

USER forumflow

CMD ["python", "-m", "src.main"]
