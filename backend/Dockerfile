FROM python:3.12-slim-trixie

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
# Poppler's libgpgme accepts gpg alone instead of the full GnuPG suite.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends gpg poppler-utils tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system policylens \
    && useradd --system --gid policylens --create-home policylens
WORKDIR /workspace/backend
COPY backend/pyproject.toml ./
ARG BACKEND_EXTRAS=""
# The Linux ARM64 PyPI wheels from torch 2.11 onward also install CUDA.
RUN if [ "$BACKEND_EXTRAS" = "[retrieval]" ] || [ "$BACKEND_EXTRAS" = "[retrieval,evaluation]" ]; then \
        set -- torch==2.10.0 transformers==5.27.1; \
    else set --; fi \
    && extras="$BACKEND_EXTRAS" \
    && if [ "$extras" = "[retrieval,evaluation]" ]; then extras="[retrieval]"; fi \
    && python -m pip install --no-cache-dir -e ".${extras}" 'pytest>=8,<10' "$@"
RUN if [ "$BACKEND_EXTRAS" = "[retrieval,evaluation]" ]; then \
        python -m venv /opt/deepeval \
        && /opt/deepeval/bin/python -m pip install --no-cache-dir -e '.[evaluation]' \
        && /opt/deepeval/bin/python -m pip check && python -m pip check; \
    fi
COPY backend/ ./
COPY scripts/ /workspace/scripts/
COPY docs/backend/ /workspace/docs/backend/
COPY dataset/synthetic_policies /workspace/dataset/synthetic_policies
# Mounts are managed by the container runtime. No application tool needs setuid or setgid.
RUN dpkg --purge mount && find /usr -type f -perm /6000 -exec chmod a-s {} +
USER policylens
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
