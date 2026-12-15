"""One non-replayed Responses request after routing and masking in model_client."""

from hashlib import sha256
import re
from time import perf_counter

import httpx

from app.libs.ai.model_client import AnalysisUnavailable, Audit, Schema
from app.observability import telemetry


class OpenAIUnavailable(AnalysisUnavailable):
    """Transient provider failure eligible for local fallback."""


def _strict_schema(node: dict) -> dict:
    # Keep length checks in Pydantic. Some Structured Outputs models reject
    # string length limits and defaults, and all properties must be required.
    for key in ("default", "minLength", "maxLength"):
        node.pop(key, None)
    if node.get("type") == "object":
        node["additionalProperties"] = False
        node["required"] = list(node["properties"])
    for key in ("properties", "$defs"):
        for child in node.get(key, {}).values():
            _strict_schema(child)
    for child in node.get("anyOf", []):
        _strict_schema(child)
    if "items" in node:
        _strict_schema(node["items"])
    return node


def _usage(usage: dict) -> dict:
    counts = {
        "prompt_eval_count": usage["input_tokens"],
        "eval_count": usage["output_tokens"],
        "cached_input_tokens": (usage.get("input_tokens_details") or {}).get("cached_tokens", 0),
    }
    if any(type(n) is not int or not 0 <= n < 2**31 for n in counts.values()):
        raise ValueError
    if counts["cached_input_tokens"] > counts["prompt_eval_count"]:
        raise ValueError
    cost = telemetry.estimated_cost_nano_usd(
        counts["prompt_eval_count"], counts["eval_count"], counts["cached_input_tokens"]
    )
    if cost is not None:
        counts["estimated_cost_nano_usd"] = cost
    return counts


def generate(
    schema: type[Schema], *, model: str, api_key: str, instructions: str,
    content: str, timeout: float, num_predict: int, audit: Audit | None,
) -> Schema:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", model) or model.startswith("sk-"):
        raise AnalysisUnavailable("Invalid OpenAI model configuration.")
    body = {
        "model": model, "instructions": instructions, "input": content,
        "store": False, "tools": [], "max_output_tokens": num_predict,
        "text": {"format": {
            "type": "json_schema", "name": schema.__name__, "strict": True,
            "schema": _strict_schema(schema.model_json_schema()),
        }},
    }
    if model == "gpt-6-luna":
        body["reasoning"] = {"effort": "low"}
    started = perf_counter()
    event = {
        "provider": "openai", "model": model, "stage": "generation", "status": "unavailable",
        "masked_prompt": "coverage criteria assessment with clinical evidence omitted",
        "prompt_fingerprint": sha256((instructions + "\0" + content).encode()).hexdigest(),
        "input_count": 2,
    }
    with telemetry.policy_progress(1, timeout), telemetry.span(
        "openai.responses", attempt=1, model=model, timeout_seconds=timeout, num_predict=num_predict,
    ) as request:
        try:
            with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False) as client:
                response = client.post(
                    "https://api.openai.com/v1/responses", json=body,
                    headers={"Authorization": f"Bearer {api_key}"},
                )
            request.set(http_status=response.status_code)
            if response.status_code in (408, 429) or response.is_server_error:
                raise OpenAIUnavailable("OpenAI inference is temporarily unavailable.")
            if not response.is_success:
                raise AnalysisUnavailable("OpenAI rejected the inference request.")
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError
            if data.get("usage") is not None:
                counts = _usage(data["usage"])
                event.update(counts)
                request.set(**counts)
            if data["status"] != "completed":
                raise ValueError
            messages = [item for item in data["output"] if item["type"] != "reasoning"]
            message, = messages
            if message["type"] != "message" or message["role"] != "assistant":
                raise ValueError
            part, = message["content"]
            if part["type"] == "refusal":
                raise AnalysisUnavailable("OpenAI declined the inference request.")
            if part["type"] != "output_text":
                raise ValueError
            result = schema.model_validate_json(part["text"], strict=True)
            event["status"] = "complete"
            return result
        except httpx.TransportError:
            raise OpenAIUnavailable("OpenAI transport is temporarily unavailable.") from None
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            raise AnalysisUnavailable("OpenAI returned an invalid response.") from None
        finally:
            if audit is not None:
                event["elapsed_ms"] = round((perf_counter() - started) * 1000)
                audit(event)
