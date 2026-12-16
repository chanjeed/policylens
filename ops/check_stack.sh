#!/usr/bin/env bash
# M02: run on a synthetic Compose project with the configured models installed.
set -euo pipefail

source scripts/compose_services.sh
worker=$(compose_service_id worker)
POLICYLENS_API_PORT=$(compose_loopback_port api 8000)
POLICYLENS_UI_PORT=$(compose_loopback_port frontend 3000)
export POLICYLENS_API_PORT POLICYLENS_UI_PORT
python3 ops/smoke.py --frontend --intake
docker exec -i "$worker" python - <<'PY'
import json

import httpx
from sqlalchemy import text

from app.database.session import engine
from app.libs.ai.model_client import OllamaClient


with engine.connect() as db:
    db.execute(text("SELECT 1 FROM jobs LIMIT 1"))
    version = db.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")).scalar_one()
    print("Worker database connection and pgvector:", version, flush=True)

client = OllamaClient()
vector, = client.embed(["Synthetic workbench connectivity check."])
if not any(vector):
    raise RuntimeError("Embedding returned only zeroes")
print(client.embed_model, "dimensions:", len(vector), flush=True)
# This synthetic probe checks connectivity only. The full analysis budget is tested separately.
response = httpx.post(
    client.url + "/api/chat",
    json={
        "model": client.chat_model, "stream": False,
        "messages": [{"role": "user", "content": "Return JSON with result equal to ready."}],
        "format": {"type": "object", "properties": {"result": {"enum": ["ready"]}}, "required": ["result"]},
        "options": {"num_ctx": 1024, "num_batch": 32, "num_predict": 32, "temperature": 0},
        "keep_alive": 0,
    },
    timeout=80, trust_env=False,
)
response.raise_for_status()
if json.loads(response.json()["message"]["content"]) != {"result": "ready"}:
    raise RuntimeError("Unexpected response from model connectivity probe")
print(client.chat_model, "connectivity: PASS")
PY
