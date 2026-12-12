FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update \
    && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system policylens \
    && useradd --system --gid policylens --create-home policylens
WORKDIR /workspace/backend
COPY backend/pyproject.toml ./
RUN python -m pip install --no-cache-dir -e . 'pytest>=8,<10'
COPY backend/ ./
COPY scripts/ /workspace/scripts/
COPY dataset/synthetic_policies /workspace/dataset/synthetic_policies
USER policylens
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
