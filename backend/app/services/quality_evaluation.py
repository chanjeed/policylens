"""Run a configurable synthetic evaluation using the CLI scorer."""

from collections.abc import Callable
import json
import logging
import os
from threading import Lock, Thread
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, model_validator

from app.cli.import_quality import import_report
from app.database.models import QualityRun
from app.database.session import SessionLocal
from app.libs.ai.model_client import AnalysisUnavailable, openai_demo_enabled, openai_model
from app.services.analysis.pipeline import analyze_case
from evals.run_quality import DATASET, measure_run


class Settings(BaseModel, extra="forbid"):
    dataset: Literal["core", "edge"] = "core"
    search_mode: Literal["bm25"] = "bm25"
    case_limit: int | None = Field(default=None, ge=1, le=200, strict=True)

    @property
    def size(self):
        return 200 if self.dataset == "core" else 50

    @model_validator(mode="after")
    def valid_limit(self):
        if self.case_limit and self.case_limit > self.size:
            raise ValueError("Case limit exceeds dataset size")
        return self


class EvaluationStatus(BaseModel):
    state: Literal["idle", "running", "stopping", "saving", "saved", "stopped", "failed"] = "idle"
    job_id: UUID | None = None
    settings: Settings = Field(default_factory=Settings)
    local_model: str = Field(default_factory=lambda: os.getenv("POLICYLENS_CHAT_MODEL", "qwen2.5:7b"))
    completed: int = 0
    total: int = 200
    run_id: str | None = None
    external_model: str | None = None


class Evaluation:
    """One active run in the single-process demo API."""

    def __init__(self):
        self.lock = Lock()
        self.status = EvaluationStatus()

    def snapshot(self) -> EvaluationStatus:
        with self.lock:
            model = openai_model() if openai_demo_enabled() else None
            return self.status.model_copy(update={"external_model": model})

    def start(self, settings: Settings) -> EvaluationStatus | None:
        with self.lock:
            if self.status.state in ("running", "stopping", "saving"):
                return None
            self.status = EvaluationStatus(state="running", job_id=uuid4(), settings=settings,
                                           total=settings.case_limit or settings.size,
                                           external_model=openai_model() if openai_demo_enabled() else None)
            try:
                Thread(target=self._execute, name="quality-evaluation", daemon=True).start()
            except RuntimeError:
                self.status.state = "failed"
                raise
            return self.status.model_copy()

    def stop(self, job_id: UUID) -> EvaluationStatus | None:
        with self.lock:
            if self.status.job_id != job_id or self.status.state not in ("running", "stopping"):
                return None
            self.status.state = "stopping"
            return self.status.model_copy()

    def _progress(self, completed: int, total: int) -> bool:
        with self.lock:
            self.status.completed = completed
            self.status.total = total
            if self.status.state == "stopping" or completed == total:
                self.status.state = "saving"
                return False
            return True

    def _execute(self):
        try:
            run_id = evaluate(self.status.settings, self._progress)
        except Exception as exc:
            logging.getLogger(__name__).error("Evaluation failed (%s)", type(exc).__name__)
            with self.lock:
                self.status.state = "failed"
            return
        with self.lock:
            self.status.run_id = run_id
            self.status.state = "stopped" if self.status.completed < self.status.total else "saved"


evaluation = Evaluation()


def evaluate(settings: Settings, progress: Callable[[int, int], bool]) -> str | None:
    filename = "labelled_cases.json" if settings.dataset == "core" else "edge_cases.json"
    labels = json.loads((DATASET / "evaluation" / filename).read_text())
    if len(labels) != settings.size:
        raise ValueError("Incomplete evaluation dataset")
    total = settings.case_limit or settings.size
    if not progress(0, total):
        return None

    def tracked_labels():
        for count, label in enumerate(labels[:total], 1):
            yield label
            # measure_run requests the next label after scoring the previous one.
            if not progress(count, total):
                break

    run = measure_run(tracked_labels(), DATASET, settings.search_mode, analyze_case,
                      dataset_name=settings.dataset, unavailable=(AnalysisUnavailable,))
    with SessionLocal.begin() as db:
        import_report(db, {"runs": [run]})
        if run["cases"] < total:
            row = db.get(QualityRun, run["run_id"])
            row.summary = {**row.summary, "stopped": True, "requested_cases": total}
    return run["run_id"]
