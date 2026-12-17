"""Single API process, one paid Core evaluation at a time."""
from bisect import bisect_right
from datetime import datetime, timezone
from functools import lru_cache
from importlib.util import find_spec
import logging
import multiprocessing
import os
import re
from threading import Thread
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models.quality import DeepEvalRun
from app.database.session import SessionLocal
from app.libs.ai.model_client import AnalysisUnavailable, _api_key
from evals import release_openai as release
from evals.run_deepeval import JudgeTimeout

METRICS = {
    "faithfulness", "contextual_precision", "contextual_recall",
    "contextual_relevancy", "answer_relevancy",
}
FAILED = "Evaluation failed. Check model access, budget and service logs before retrying."
TIMED_OUT = "The judge request timed out. Check provider usage before retrying. A new run starts from case 1."


class Start(BaseModel, extra="forbid"):
    case_limit: int = Field(strict=True, ge=1, le=200)
    confirmed_generator: str
    confirmed_judge: str


class Run(BaseModel, from_attributes=True):
    id: str
    started_at: datetime
    state: str
    completed: int
    total: int
    criteria: int
    generator: str
    judge: str
    means: dict[str, float]
    score_counts: dict[str, list[int]] | None
    error: str | None


class History(BaseModel):
    generator: str
    judge: str | None
    blocked: str | None
    total: int
    page: int
    page_size: int
    active: Run | None
    history: list[Run]


@lru_cache(maxsize=1)
def fixture_error():
    try:
        release.verify(release.DATASET)
    except (OSError, SystemExit):
        return "Core dataset verification failed. Review the release fixtures before running."


def configuration():
    judge = os.getenv("POLICYLENS_DEEPEVAL_JUDGE", "").strip()
    if not re.fullmatch(r"gpt-[a-zA-Z0-9.-]{1,120}", judge):
        return None, "Configure an OpenAI judge with POLICYLENS_DEEPEVAL_JUDGE."
    if error := fixture_error():
        return judge, error
    from evals.run_deepeval import SCORER

    if (not os.access(SCORER, os.X_OK) and find_spec("deepeval") is None
            or any(find_spec(module) is None for module in ("torch", "transformers"))):
        return judge, "Install the evaluation and retrieval extras on the API server."
    try:
        _api_key()
    except AnalysisUnavailable:
        return judge, "Configure the OpenAI credential on the API server."
    return judge, None


def history(db: Session, page: int, page_size: int):
    judge, blocked = configuration()
    total = db.scalar(select(func.count()).select_from(DeepEvalRun)) or 0
    page = min(page, max(1, (total + page_size - 1) // page_size))
    runs = db.scalars(select(DeepEvalRun)
                      .order_by(DeepEvalRun.started_at.desc(), DeepEvalRun.id.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    # The launch guard and progress indicator must also work on older pages.
    active = db.scalar(select(DeepEvalRun).where(DeepEvalRun.state == "running"))
    return History(generator=release.CHAT, judge=judge, blocked=blocked,
                   page=page, page_size=page_size, total=total, active=active,
                   history=[Run.model_validate(row) for row in runs])


def recover(db: Session):
    db.execute(update(DeepEvalRun).where(DeepEvalRun.state == "running").values(
        state="failed", error="API restarted during evaluation. Check usage before retrying."))


def start(db: Session, request: Start):
    judge, blocked = configuration()
    if blocked or request.confirmed_judge != judge or request.confirmed_generator != release.CHAT:
        raise HTTPException(409, "deepeval_unavailable_or_confirmation_changed")
    row = DeepEvalRun(id=str(uuid4()), started_at=datetime.now(timezone.utc), state="running",
                      total=request.case_limit, generator=release.CHAT, judge=judge)
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "deepeval_in_progress") from None
    run = Run.model_validate(row)
    try:
        Thread(target=execute, args=(run,), daemon=True, name="deepeval").start()
    except RuntimeError:
        row.state, row.error = "failed", FAILED
        db.commit()
        raise HTTPException(503, "deepeval_start_failed") from None
    return run


def _child(total, judge, pipe):
    # Spawn isolates SDK configuration and model settings from normal API requests.
    from evals.medcpt_review import run_review
    from evals.run_deepeval import score_batch

    try:
        os.environ.update(DEEPEVAL_TELEMETRY_OPT_OUT="YES", OPENAI_API_KEY=_api_key(),
                          OPENAI_BASE_URL=release.BASE, HF_HUB_OFFLINE="1")
        release.verify(release.DATASET)
        run_review(total, judge, True, score_batch, progress=pipe.send)
    except JudgeTimeout:
        pipe.send(None)
    except (Exception, SystemExit) as exc:
        logging.getLogger(__name__).error("DeepEval child failed (%s)", type(exc).__name__)
        raise SystemExit(1) from None
    finally:
        pipe.close()


def batches(run):
    ctx = multiprocessing.get_context("spawn")
    reader, writer = ctx.Pipe(duplex=False)
    process = ctx.Process(target=_child, args=(run.total, run.judge, writer), daemon=True)
    with reader, writer:
        process.start()
        writer.close()
        try:
            for _ in range(run.total):
                batch = reader.recv()
                if batch is None:
                    raise JudgeTimeout()
                yield batch
            process.join()
            if process.exitcode:
                raise RuntimeError("Scoring failed")
        finally:
            if process.is_alive():
                process.terminate()
                process.join()


PERCENT_CUTOFFS = tuple(i / 100 for i in range(1, 101))


def record_scores(row, batch):
    if not batch or any(set(scores) != METRICS or not all(0 <= v <= 1 for v in scores.values())
                        for scores in batch):
        raise ValueError("Invalid metric batch")
    counts = {key: list(values) for key, values in (row.score_counts or {}).items()}
    means = {}
    for key in METRICS:
        bins = counts.setdefault(key, [0] * 101)
        for scores in batch:
            # Compare directly to cutoffs so e.g. 0.29 never falls into the 28% bin.
            bins[bisect_right(PERCENT_CUTOFFS, scores[key])] += 1
        total = row.means.get(key, 0) * row.criteria + sum(scores[key] for scores in batch)
        means[key] = total / (row.criteria + len(batch))
    row.means = means
    row.score_counts = counts
    row.criteria += len(batch)
    row.completed += 1


def execute(run):
    failure = FAILED
    try:
        for batch in batches(run):
            with SessionLocal.begin() as db:
                row = db.get(DeepEvalRun, run.id)
                if row.state != "running":
                    return
                record_scores(row, batch)
    except Exception as exc:
        logging.getLogger(__name__).error("DeepEval failed (%s)", type(exc).__name__)
        if isinstance(exc, JudgeTimeout):
            failure = TIMED_OUT
        success = False
    else:
        success = True
    with SessionLocal.begin() as db:
        row = db.get(DeepEvalRun, run.id)
        if row.state == "running":
            if success and row.completed == row.total:
                row.state = "saved"
            else:
                row.state, row.error = "failed", failure
