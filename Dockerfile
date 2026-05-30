# syntax=docker/dockerfile:1
# Update the Python version as needed (e.g. 3.13, 3.14)

# ---- Builder: install dependencies in isolated venv ----
FROM python:3.12-slim-bookworm AS builder
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_HTTP_TIMEOUT=300 UV_HTTP_RETRIES=5

RUN uv venv /opt/venv
ENV VIRTUAL_ENV="/opt/venv"
ENV PATH="/opt/venv/bin:${PATH}"

# pip.conf: generous timeout for large downloads on WSL/VPN networks
COPY pip.conf /etc/pip.conf

COPY requirements.txt pyproject.toml ./
COPY src/ src/
RUN uv pip install --no-cache -r requirements.txt && uv pip install --no-deps --no-cache .

# ---- Runtime: lightweight final image ----
FROM python:3.12-slim-bookworm

# OCI labels -- traceability in registry, CI/CD and vulnerability scanning.
# Values injected via: docker build --build-arg VERSION=1.2.3 ...
ARG BUILD_DATE=unknown
ARG VCS_REF=unknown
ARG VERSION=0.1.0
LABEL org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.source=""

# Do not generate .pyc (avoids writes on read-only filesystem)
ENV PYTHONDONTWRITEBYTECODE=1
# stdout/stderr unbuffered -- logs appear immediately in Docker
ENV PYTHONUNBUFFERED=1

# Non-root user for production security
RUN useradd --create-home --shell /bin/bash appuser

WORKDIR /app

# Copy venv from builder (pip/setuptools removed in builder stage)
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

COPY --chown=appuser:appuser . .

# Default port -- Streamlit serves on 8501.
EXPOSE 8501

# HEALTHCHECK allows Docker to detect unhealthy containers.
# IMPORTANT: uncomment and adjust the port and route for your app (e.g. /health, /healthz).
# If the app does not respond on this route, Docker will restart the container in a loop.
# HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
#   CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')" || exit 1

USER appuser
# exec form: PID 1 = streamlit, recebe SIGTERM diretamente do Docker.
CMD ["streamlit", "run", "src/kv_demo/main.py", "--server.port=8501", "--server.address=0.0.0.0"]
