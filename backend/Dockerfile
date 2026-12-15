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
RUN python -m pip install --no-cache-dir -e . 'pytest>=8,<10'
COPY backend/ ./
COPY scripts/ /workspace/scripts/
COPY docs/backend/ /workspace/docs/backend/
COPY dataset/synthetic_policies /workspace/dataset/synthetic_policies
USER policylens
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
