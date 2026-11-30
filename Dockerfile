# One image for everything: the API, the Celery workers and Beat.
# The command decides what runs (see docker-compose.yml and docs/DOCKER.md).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=120 \
    PIP_RETRIES=8

WORKDIR /app

# Dependencies first: this layer is reused until requirements.txt changes.
# Test-only packages are left out of the image (pytest, moto, aiosqlite).
# ffmpeg comes from the imageio-ffmpeg pip package, no system package is needed.
# The pip cache is kept between builds (cache mount, not part of the image): if the network
# drops in the middle, running the build again continues with what was already downloaded.
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    grep -viE '^(pytest|pytest-asyncio|aiosqlite|moto)' requirements.txt > /tmp/requirements.prod.txt \
    && pip install -r /tmp/requirements.prod.txt \
    && rm /tmp/requirements.prod.txt

# Run as a normal user, never as root.
RUN useradd --create-home --uid 10001 appuser
COPY --chown=appuser:appuser . .
USER appuser

EXPOSE 8000

# Default command = the API. Workers and Beat override it.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
