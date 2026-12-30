# syntax=docker/dockerfile:1.7
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /lab

RUN pip install --no-cache-dir \
    "fastapi>=0.115.0,<1.0.0" \
    "uvicorn>=0.32.0,<1.0.0" \
    "httpx>=0.27.2,<1.0.0" \
    "prometheus-client>=0.21.0,<1.0.0" \
    "opentelemetry-api>=1.28.0,<2.0.0" \
    "opentelemetry-sdk>=1.28.0,<2.0.0" \
    "opentelemetry-exporter-otlp-proto-http>=1.28.0,<2.0.0" \
    "psycopg[binary]>=3.2.3,<4.0.0"

RUN groupadd --system labuser && useradd --system --gid labuser --home-dir /lab labuser
COPY services/ ./services/
USER labuser
