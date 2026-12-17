"""Generation usage from recorded audit events, without prompts or identifiers."""

from datetime import timedelta

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utc
from app.database.models import Audit, now


def _with_estimate(data: dict) -> dict:
    if (data.get("estimated_cost_nano_usd") is not None
            or data.get("provider") != "openai" or data.get("model") != "gpt-6-luna"):
        return data
    inputs = data.get("input_tokens", data.get("prompt_eval_count"))
    outputs = data.get("output_tokens", data.get("eval_count"))
    cached = data.get("cached_input_tokens")
    if not all(type(n) is int and n >= 0 for n in (inputs, outputs, cached)) or cached > inputs:
        return data
    # Standard nano-USD/token, https://developers.openai.com/api/docs/pricing/ (2026-12-17)
    normal, hit, output = (100, 10, 500) if inputs <= 272_000 else (200, 20, 750)
    cost = (inputs - cached) * normal + cached * hit + outputs * output
    return {**data, "estimated_cost_nano_usd": cost}


class Totals(BaseModel):
    inputs: int = 0
    outputs: int = 0
    cached: int | None = None
    measured: int = 0
    records: int = 0
    priced: int = 0
    cost: int = 0  # nano-USD

    def include(self, data: dict) -> None:
        self.records += 1
        inputs = data.get("input_tokens", data.get("prompt_eval_count"))
        outputs = data.get("output_tokens", data.get("eval_count"))
        if all(type(n) is int and n >= 0 for n in (inputs, outputs)):
            self.inputs += inputs
            self.outputs += outputs
            self.measured += 1
            cached = data.get("cached_input_tokens")
            if type(cached) is int and 0 <= cached <= inputs:
                self.cached = (self.cached or 0) + cached
        cost = data.get("estimated_cost_nano_usd")
        if type(cost) is int and cost >= 0:
            self.priced += 1
            self.cost += cost


class Usage(BaseModel):
    current: Totals
    previous: Totals
    buckets: list[Totals]
    per_job: float | None
    priced_jobs: int
    total_jobs: int


def usage(db: Session, days: int) -> Usage:
    end = now()
    window = timedelta(days=days)
    start = end - window
    step = timedelta(hours=1) if days == 1 else timedelta(days=1)
    buckets = [Totals() for _ in range(window // step)]
    current, previous = Totals(), Totals()
    jobs: dict[str, Totals] = {}
    query = select(Audit.created_at, Audit.action, Audit.details).where(
        Audit.action.in_(["model_call", "copilot", "workspace_copilot"]),
        Audit.created_at >= start - window, Audit.created_at < end,
    ).execution_options(yield_per=500)
    for at, action, data in db.execute(query):
        if data.get("stage") in ("embedding", "reranking"):
            continue
        if data.get("stage") != "generation" and not any(
            key in data for key in ("prompt_eval_count", "input_tokens", "estimated_cost_nano_usd", "openai_requests")
        ):
            continue
        data = _with_estimate(data)
        elapsed = utc(at) - start
        if elapsed < timedelta():
            previous.include(data)
            continue
        current.include(data)
        buckets[elapsed // step].include(data)
        if action == "model_call" and data.get("job_id"):
            jobs.setdefault(data["job_id"], Totals()).include(data)
    costs = [job.cost for job in jobs.values() if job.priced == job.records]
    return Usage(current=current, previous=previous, buckets=buckets,
                 per_job=sum(costs) / len(costs) if costs else None,
                 priced_jobs=len(costs), total_jobs=len(jobs))
