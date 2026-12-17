"""Bounded load check. Stop the service worker before using --timed-worker."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

import httpx
from sqlalchemy import select

from app.database.session import SessionLocal
from app.services.analysis import pipeline as pipeline
from app.database.models import Analysis, Audit, Case, Job, now
from app.workers.processor import LEASE_SECONDS, process_once
from evals.run_quality import nearest_rank_p95

sys.path.insert(0, "/workspace/scripts")
from prepare_demo import raster_page


def timed_worker(stop, timings):
    # A single consumer, in this test process only. Keep real OCR, DB and model calls.
    read, extract = pipeline._read_documents, pipeline._extract_fields

    def timed_read(*args, **kwargs):
        started = monotonic()
        source, flags = read(*args, **kwargs)
        timings["read"] = monotonic() - started
        assert len(source) == 2 and all(page.source == "ocr" for _, page in source)
        return source, flags

    def timed_extract(source, fields, *, case, **kwargs):
        extract(source, fields, case=case, **kwargs)
        timings[case["id"]] = (now(), timings.pop("read"))

    with patch.object(pipeline, "_read_documents", timed_read), patch.object(pipeline, "_extract_fields", timed_extract):
        while not stop.is_set():
            if not process_once():
                stop.wait(1)


def run_one(index, timings=None):
    ref = uuid4().hex
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "request.pdf"
        page = raster_page(f"Requested service: Lumbar MRI.\nThe clinical record is incomplete.\nReference: {ref}")
        extra = [raster_page("Diagnosis codes: M54.50\nSupporting records are pending.")] if timings is not None else []
        page.save(path, save_all=True, append_images=extra)
        document = base64.b64encode(path.read_bytes()).decode()
    with httpx.Client(base_url="http://127.0.0.1:8000/api/", trust_env=False) as client:
        client.post("session", json={"username": "provider"}).raise_for_status()
        started = monotonic()
        intake = client.post("intakes/json", json={
            "external_id": ref, "member_id": "SYN-LOAD-" + ref, "plan_id": "DEMO-HEALTH",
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
        client.post("session", json={"username": "nurse"}).raise_for_status()
        started = monotonic()
        answer = client.post(f"cases/{case_id}/copilot", json={"question": "What evidence is missing?"})
        copilot = monotonic() - started
        assert answer.raise_for_status().json()["answer"]
        measured = {}
        if timings is not None:
            extracted, reading = timings.pop(case_id)
            assert received <= claimed <= extracted <= finished
            measured = {"pdf_read_and_ocr": reading, "receipt_to_extraction": (extracted - received).total_seconds()}
        return {
            **measured,
            "receipt": receipt, "queue": (claimed - received).total_seconds(),
            "receipt_to_first_model": (first_model - received).total_seconds(),
            "receipt_to_analysis": (finished - received).total_seconds(),
            "copilot": copilot,
            "embedding": sum(e.details["elapsed_ms"] for e in calls if e.details["stage"] == "embedding") / 1000,
            "generation": sum(e.details["elapsed_ms"] for e in calls if e.details["stage"] == "generation") / 1000,
            "generation_tokens": sum(e.details.get("eval_count", 0) for e in calls),
            "input_tokens_reported": sum(e.details.get("prompt_eval_count", 0) for e in calls),
        }


def measure(count, timings):
    report = []
    for concurrency in (1, 2):
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            rows = list(pool.map(lambda i: run_one(i, timings), range(count)))
        seconds = {key: round(nearest_rank_p95([r[key] for r in rows]), 3)
                   for key in rows[0] if "tokens" not in key}
        report.append({"requests": len(rows), "concurrency": concurrency, "p95_seconds": seconds,
                       "generation_tokens": sum(r["generation_tokens"] for r in rows),
                       "input_tokens_reported": sum(r["input_tokens_reported"] for r in rows)})
        for name, limit in (("receipt_to_extraction" if timings is not None else "receipt_to_first_model", 120),
                            ("receipt_to_analysis", 300), ("copilot", 8)):
            if nearest_rank_p95([r[name] for r in rows]) > limit:
                raise RuntimeError(f"{name} exceeded {limit}s with concurrency {concurrency}")
    print(json.dumps(report, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timed-worker", action="store_true")
    parser.add_argument("--requests", type=int, default=2)
    parser.add_argument("--confirm-isolated-project", action="store_true")
    args = parser.parse_args()
    if not __debug__ or not 2 <= args.requests <= 40:
        parser.error("Use 2–40 requests per group and enable assertions")
    if not args.timed_worker:
        return measure(args.requests, None)
    if not args.confirm_isolated_project:
        parser.error("Use an isolated project with its service worker stopped")
    with SessionLocal() as db:
        if db.scalar(select(Job.id).where(Job.status.in_(("queued", "running", "failed")))):
            raise RuntimeError("Use an idle database")
    stop = Event()
    timings = {}
    with ThreadPoolExecutor(max_workers=1) as executor:
        worker = executor.submit(timed_worker, stop, timings)
        try:
            run_one(0, timings)  # Exclude one warm-up from both groups.
            measure(args.requests, timings)
        finally:
            stop.set()
            worker.result()


if __name__ == "__main__":
    main()
