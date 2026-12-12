"""Bounded load check for an isolated synthetic Compose API with one worker."""
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

import httpx
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Analysis, Audit, Case, Job
from app.worker import LEASE_SECONDS
from evals.run_quality import nearest_rank_p95

sys.path.insert(0, "/workspace/scripts")
from prepare_demo import raster_page


def run_one(index):
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "request.pdf"
        raster_page("Requested service: Lumbar MRI.\nThe clinical record is incomplete.").save(path)
        document = base64.b64encode(path.read_bytes()).decode()
    with httpx.Client(base_url="http://127.0.0.1:8000/api/", trust_env=False) as client:
        client.post("session", json={"account": "provider"}).raise_for_status()
        started = monotonic()
        intake = client.post("intakes/json", json={
            "external_id": str(uuid4()), "member_id": "SYN-LOAD", "plan_id": "DEMO-HEALTH",
            "diagnosis_codes": ["M54.50"], "service_code": "SYN-SVC-001",
            "urgency": "standard" if index else "expedited",
            "documents": [{"filename": "image.pdf", "content_base64": document}],
        }).raise_for_status().json()
        receipt = monotonic() - started
        case_id = intake["id"]
        claimed = None
        while monotonic() - started < 600:
            with SessionLocal() as db:
                job = db.scalars(select(Job).where(Job.case_id == case_id)).one()
                if job.status == "failed" or job.attempts > 1:
                    raise RuntimeError("Worker failed or retried during load test")
                if job.lease_until and not claimed:
                    claimed = job.lease_until - timedelta(seconds=LEASE_SECONDS)
                if job.status == "completed":
                    received = db.get(Case, case_id).received_at
                    analysis = db.scalars(select(Analysis).where(Analysis.case_id == case_id)).one()
                    assert analysis.result["criteria"] and analysis.result["pages"]
                    finished = analysis.created_at
                    calls = db.scalars(select(Audit).where(
                        Audit.case_id == case_id, Audit.action == "model_call"
                    ).order_by(Audit.created_at)).all()
                    assert all(e.outcome == "recorded" for e in calls)
                    assert {e.details["stage"] for e in calls} == {"embedding", "generation"}
                    break
            sleep(0.5)
        else:
            raise TimeoutError("Worker did not complete")
        assert claimed is not None
        first_model = calls[0].created_at - timedelta(milliseconds=calls[0].details["elapsed_ms"])
        client.post("session", json={"account": "nurse"}).raise_for_status()
        started = monotonic()
        answer = client.post(f"cases/{case_id}/copilot", json={"question": "What evidence is missing?"})
        copilot = monotonic() - started
        assert answer.raise_for_status().json()["answer"]
        return {
            "receipt": receipt, "queue": (claimed - received).total_seconds(),
            "receipt_to_first_model": (first_model - received).total_seconds(),
            "receipt_to_analysis": (finished - received).total_seconds(),
            "copilot": copilot,
            "embedding": sum(e.details["elapsed_ms"] for e in calls if e.details["stage"] == "embedding") / 1000,
            "generation": sum(e.details["elapsed_ms"] for e in calls if e.details["stage"] == "generation") / 1000,
            "generation_tokens": sum(e.details.get("eval_count", 0) for e in calls),
            "input_tokens_reported": sum(e.details.get("prompt_eval_count", 0) for e in calls),
        }


def main():
    report = []
    for concurrency in (1, 2):
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            rows = list(pool.map(run_one, range(2)))
        seconds = {key: round(nearest_rank_p95([r[key] for r in rows]), 3)
                   for key in rows[0] if "tokens" not in key}
        report.append({"requests": len(rows), "concurrency": concurrency, "p95_seconds": seconds,
                       "generation_tokens": sum(r["generation_tokens"] for r in rows),
                       "input_tokens_reported": sum(r["input_tokens_reported"] for r in rows)})
    print(json.dumps(report, indent=2))
    for run in report:
        m = run["p95_seconds"]
        assert m["receipt_to_first_model"] <= 120 and m["receipt_to_analysis"] <= 300 and m["copilot"] <= 8


if __name__ == "__main__":
    main()
