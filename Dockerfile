# syntax=docker/dockerfile:1
FROM python:3.13-slim-bookworm AS build

COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY manage.py gunicorn.conf.py ./
COPY tsAdmin ./tsAdmin
COPY tssite ./tssite
COPY web ./web
RUN CI=true SECRET_KEY=build /opt/venv/bin/python manage.py collectstatic --noinput


FROM python:3.13-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --no-create-home app

COPY --from=build /opt/venv /opt/venv
COPY --from=build /app /app

# Datadog APM is off unless the deploy turns it on (DD_TRACE_ENABLED=true plus
# DD_AGENT_HOST, set by infra/files/tanach-deploy.sh), so CI and local runs
# behave as if ddtrace-run were not there.
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DD_TRACE_ENABLED=false

WORKDIR /app
USER app
EXPOSE 8000

CMD ["ddtrace-run", "gunicorn", "tsAdmin.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--access-logfile", "-"]
