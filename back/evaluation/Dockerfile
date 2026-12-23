FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# Workspace-level files — rarely change, maximise layer caching
COPY pyproject.toml uv.lock ./

# Workspace member manifests (uv needs them for resolution)
COPY shared/ ./shared/
COPY evaluation/pyproject.toml ./evaluation/pyproject.toml
COPY llm-gateway/pyproject.toml ./llm-gateway/pyproject.toml
COPY observability/pyproject.toml ./observability/pyproject.toml
# The govllm library is a dependency of this service: its sources are installed
COPY govllm-core/ ./govllm-core/

# Optional extra root certificate (PEM text), for builds behind a TLS-inspecting
# antivirus or proxy: see CONTRIBUTING, "Building images behind a TLS-inspecting
# antivirus". Empty by default. Used only by this uv sync step, never added to the
# image's trust store at runtime. The value shows in the image history: pass a
# public certificate only.
ARG EXTRA_CA_CERT=""

# Install this service's deps from locked versions, its dev group (pytest) included:
# tests/integration/run.sh and `docker exec evaluation python -m pytest` run in this image
RUN if [ -n "$EXTRA_CA_CERT" ]; then \
        printf '%s\n' "$EXTRA_CA_CERT" | cat /etc/ssl/certs/ca-certificates.crt - > /tmp/ca-bundle.pem \
        && export SSL_CERT_FILE=/tmp/ca-bundle.pem; \
    fi \
    && uv sync --frozen --package evaluation --no-install-project \
    && rm -f /tmp/ca-bundle.pem

# Copy service source (invalidates only this layer on code changes)
COPY evaluation/ .

ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONPATH=/app:/app/shared/src

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8003"]
