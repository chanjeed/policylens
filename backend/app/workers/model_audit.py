"""Record allowlisted metadata about analysis model calls."""

import os
import re

from app.libs.ai.model_client import openai_model
from app.services.audit import audit

MASKED_PROMPT_LABELS = {
    "structured assessment with evidence omitted",
    "coverage criteria assessment with clinical evidence omitted",
    "evidence passage embedding with clinical text omitted",
}


def _metadata(event: dict) -> dict:
    # Record only approved metadata from the masked model boundary.
    details = {
        key: value for key, value in event.items()
        if key in {"characters", "input_chars", "page_count", "elapsed_ms", "token_count",
                   "input_tokens", "output_tokens", "total_tokens", "prompt_eval_count", "eval_count",
                   "input_count", "page", "attempt", "cached_input_tokens", "estimated_cost_nano_usd"}
        and type(value) is int and 0 <= value < 2**63
    }
    if type(event.get("success")) is bool:
        details["success"] = event["success"]
    reason = event.get("fallback_reason")
    if isinstance(reason, str) and re.fullmatch(
        r"credential_(unavailable|invalid)|timeout|transport|http_(401|408|429|5[0-9]{2})", reason
    ):
        details["fallback_reason"] = reason
    provider = event.get("provider")
    if provider in ("openai", "ollama"):
        details["provider"] = provider
        if provider == "openai":
            configured = openai_model()
        elif event.get("stage") == "embedding":
            configured = os.getenv("POLICYLENS_EMBED_MODEL", "all-minilm")
        else:
            configured = os.getenv("POLICYLENS_CHAT_MODEL", "qwen2.5:7b")
        if event.get("model") == configured and re.fullmatch(r"[A-Za-z0-9_./:-]{1,128}", configured):
            details["model"] = configured
    if event.get("stage") in {"generation", "embedding", "reranking"}:
        details["stage"] = event["stage"]
    prompt = event.get("masked_prompt")
    if isinstance(prompt, str) and prompt in MASKED_PROMPT_LABELS:
        details["masked_prompt"] = prompt
    fingerprint = event.get("prompt_fingerprint")
    if isinstance(fingerprint, str) and re.fullmatch("[0-9a-f]{64}", fingerprint):
        details["prompt_fingerprint"] = fingerprint
    return details


def audit_model_call(session_factory, event: dict, *, job_id: str, case_id: str) -> None:
    _record(session_factory, event, case_id=case_id, job_id=job_id)


def audit_policy_call(session_factory, event: dict, *, policy_version_id: str, revision: int) -> None:
    _record(session_factory, event, case_id=None, policy_version_id=policy_version_id, revision=revision)


def _record(session_factory, event: dict, *, case_id: str | None, **context) -> None:
    details = {**_metadata(event), **context}
    if case_id is None:
        details["masked_prompt"] = "policy criteria extraction with source text omitted"
    failed = event.get("status") == "unavailable" or event.get("success") is False
    with session_factory.begin() as db:
        audit(
            db, actor_id="analysis-worker", actor_role="system", action="model_call",
            case_id=case_id, outcome="failed" if failed else "recorded",
            details=details,
        )
