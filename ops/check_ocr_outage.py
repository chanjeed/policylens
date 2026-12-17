"""Run via stdin in an isolated synthetic API container with its worker stopped."""

from datetime import datetime, timedelta
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

import httpx
from sqlalchemy import select

from app.database.session import SessionLocal
from app.database.models import Analysis, Audit, Case, Job
from app.workers.processor import MAX_ATTEMPTS, process_once

sys.path.insert(0, "/workspace/scripts")
from prepare_demo import raster_page


def submit(client, urgency):
    ref = f"OCR-DRILL-{uuid4().hex}"
    cover = raster_page(
        f"PolicyLens synthetic FAX\nRequest reference: {ref}\nUrgency: {urgency}\n"
        "Requested service: SYN-SVC-001\nDiagnosis codes: M54.50"
    )
    note = raster_page("Lumbar MRI requested. Supporting documentation is incomplete.")
    pdf = BytesIO()
    cover.save(pdf, "PDF", append_images=[note], save_all=True, resolution=200)
    response = client.post("intakes/fax", files={"file": ("fax.pdf", pdf.getvalue(), "application/pdf")},
                           data={"external_id": ref, "urgency": urgency})
    response.raise_for_status()
    assert response.status_code == 202
    item = response.json()
    assert item["urgency"] == urgency
    return item


def outage():
    with SessionLocal() as db:
        if db.scalar(select(Job.id).where(Job.status.in_(("queued", "running", "failed")))):
            raise RuntimeError("Start with an idle isolated database")
    poppler = shutil.which("pdftoppm")
    if not poppler or not shutil.which("tesseract"):
        raise RuntimeError("Install both OCR tools before the drill")
    rows = []
    with TemporaryDirectory() as directory, httpx.Client(
        base_url="http://127.0.0.1:8000/api/", trust_env=False, timeout=30
    ) as client:
        client.post("session", json={"username": "provider"}).raise_for_status()
        # Only this short-lived worker process loses Tesseract. No system files change.
        Path(directory, "pdftoppm").symlink_to(poppler)
        os.environ["PATH"] = directory
        assert shutil.which("tesseract") is None
        standard = submit(client, "standard")
        assert process_once()
        with SessionLocal() as db:
            job = db.scalars(select(Job).where(Job.case_id == standard["id"])).one()
            assert job.status == "queued" and job.attempts == 1 and job.error_code == "analysis_unavailable"
        expedited = submit(client, "expedited")
        cases = [standard, expedited]
        ids = [item["id"] for item in cases]
        timeout = monotonic() + 120
        while monotonic() < timeout:
            with SessionLocal() as db:
                jobs = db.scalars(select(Job).where(Job.case_id.in_(ids))).all()
                if len(jobs) == 2 and all(j.status == "failed" for j in jobs):
                    break
            if not process_once():
                sleep(0.25)
        else:
            raise TimeoutError("Expected both jobs to exhaust their retries")
        client.get("health").raise_for_status()
        with SessionLocal() as db:
            for item, hours in zip(cases, (168, 72), strict=True):
                case = db.get(Case, item["id"])
                job = db.scalars(select(Job).where(Job.case_id == case.id)).one()
                assert case.received_at == datetime.fromisoformat(item["received_at"])
                assert case.deadline_at == datetime.fromisoformat(item["due_at"]) == case.received_at + timedelta(hours=hours)
                assert case.status == "needs_review" and case.document_version == job.document_version == 1
                assert job.attempts == MAX_ATTEMPTS and job.error_code == "analysis_unavailable"
                assert not db.scalar(select(Analysis.id).where(Analysis.case_id == case.id))
                events = db.scalars(select(Audit.outcome).where(
                    Audit.case_id == case.id, Audit.action == "analysis"
                ).order_by(Audit.created_at)).all()
                assert events == ["retry_scheduled"] * (MAX_ATTEMPTS - 1) + ["failed"]
                rows.append({"id": case.id, "version": job.document_version, "urgency": case.urgency,
                             "received": item["received_at"], "deadline": item["due_at"],
                             "case_status": case.status, "attempts": job.attempts, "error": job.error_code,
                             "events": events})
    print(json.dumps({"scope": "Synthetic two-page FAX, Tesseract missing from worker PATH",
                      "api_healthy": True, "cases": rows}, indent=2))


if __name__ == "__main__":
    if not __debug__ or sys.argv[1:] != ["--confirm-isolated-project"]:
        raise SystemExit("Use --confirm-isolated-project with assertions enabled")
    outage()
