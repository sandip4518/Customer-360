# Customer 360 Backend Production Dockerfile
# Build from repository root so local workspace packages (data-engine, ml) are available:
#   docker build -f backend/Dockerfile -t customer360-backend:local .

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN groupadd --system app && useradd --system --gid app --home-dir /app --create-home app

WORKDIR /app

# Install audited PyPI lockfile first for layer caching.
COPY backend/requirements.lock /app/backend/requirements.lock
RUN pip install --no-cache-dir -r /app/backend/requirements.lock

# Copy framework-independent workspace packages and backend source.
COPY data-engine/pyproject.toml data-engine/README.md /app/data-engine/
COPY data-engine/c360_data_engine /app/data-engine/c360_data_engine
COPY ml/pyproject.toml ml/README.md /app/ml/
COPY ml/customer360_ml /app/ml/customer360_ml
COPY backend/pyproject.toml backend/README.md backend/alembic.ini /app/backend/
COPY backend/alembic /app/backend/alembic
COPY backend/app /app/backend/app
COPY backend/scripts /app/backend/scripts

# Install local packages non-editably with --no-deps to respect locked PyPI versions.
RUN pip install --no-cache-dir --no-deps /app/data-engine /app/ml /app/backend \
    && mkdir -p /app/var/uploads /app/var/ml_artifacts \
    && chown -R app:app /app

WORKDIR /app/backend
USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.getenv('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/health/live', timeout=3)"

CMD ["sh", "-c", "exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000}"]
