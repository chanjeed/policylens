"""Record allowlisted metadata about analysis model calls."""

import re

from app.services.audit import audit

MASKED_PROMPT_LABELS = {
    "coverage criteria assessment with clinical evidence omitted",
    "evidence passage embedding with clinical text omitted",
}


def audit_model_call(session_factory, event: dict, *, job_id: str, case_id: str) -> None:
    # Record only approved metadata from the masked model boundary.
    details = {
        key: value for key, value in event.items()
        if key in {"characters", "input_chars", "page_count", "elapsed_ms", "token_count",
                   "input_tokens", "output_tokens", "total_tokens", "prompt_eval_count", "eval_count",
                   "input_count", "page", "attempt", "success"}
        and type(value) in {int, bool}
    }
    if event.get("stage") in {"generation", "embedding", "reranking"}:
        details["stage"] = event["stage"]
    prompt = event.get("masked_prompt")
    if isinstance(prompt, str) and prompt in MASKED_PROMPT_LABELS:
        details["masked_prompt"] = prompt
    fingerprint = event.get("prompt_fingerprint")
    if isinstance(fingerprint, str) and re.fullmatch("[0-9a-f]{64}", fingerprint):
        details["prompt_fingerprint"] = fingerprint
    details["job_id"] = job_id
    failed = event.get("status") == "unavailable" or event.get("success") is False
    with session_factory.begin() as db:
        audit(
            db, actor_id="analysis-worker", actor_role="system", action="model_call",
            case_id=case_id, outcome="failed" if failed else "recorded",
            details=details,
        )
