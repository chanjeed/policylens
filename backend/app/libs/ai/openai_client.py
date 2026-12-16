"""One non-replayed Responses request after routing and masking in model_client."""

from hashlib import sha256
import json
import re
from time import perf_counter

import httpx

from app.libs.ai.model_client import AnalysisUnavailable, Audit, Schema, openai_base_url
from app.observability import telemetry


class OpenAIUnavailable(AnalysisUnavailable):
    """Availability or credential failure eligible for a local attempt."""

    def __init__(self, message="OpenAI unavailable.", *, reason="transport"):
        super().__init__(message)
        self.reason = reason


def fallback_reason(status: int) -> str | None:
    if status in (401, 408, 429) or 500 <= status < 600:
        return f"http_{status}"
    return None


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


def _output_format(schema: type[Schema], actions: dict[str, str]) -> dict:
    spec = schema.model_json_schema()
    if not actions:
        return {"tools": [], "text": {"format": {
            "type": "json_schema", "name": schema.__name__, "strict": True,
            "schema": _strict_schema(spec),
        }}}

    # The selected function alone determines the action.
    del spec["properties"]["action"]
    parameters = _strict_schema(spec)
    return {
        "tool_choice": "required", "parallel_tool_calls": False,
        "tools": [
            {"type": "function", "name": name, "strict": True, "parameters": parameters,
             "description": f"Select the {action} action for the authorized queue."}
            for name, action in actions.items()
        ],
    }


def _unique_fields(pairs: list[tuple]) -> dict:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError
    return fields


def _parse_output(schema: type[Schema], message: dict, actions: dict[str, str]) -> Schema:
    if actions:
        if message["type"] != "function_call" or message.get("status", "completed") != "completed":
            raise ValueError
        action = actions[message["name"]]
        arguments = json.loads(message["arguments"], object_pairs_hook=_unique_fields)
        if not isinstance(arguments, dict) or "action" in arguments:
            raise ValueError
        result = schema.model_validate({"action": action, **arguments}, strict=True)
        # Strict tools require even nullable fields and nested defaults on the wire.
        if result.model_dump(exclude_unset=True) != result.model_dump():
            raise ValueError
        return result

    if message["type"] != "message" or message["role"] != "assistant":
        raise ValueError
    part, = message["content"]
    if part["type"] == "refusal":
        raise AnalysisUnavailable("OpenAI declined the inference request.")
    if part["type"] != "output_text":
        raise ValueError
    return schema.model_validate_json(part["text"], strict=True)


def generate(
    schema: type[Schema], *, model: str, api_key: str, instructions: str,
    content: str, timeout: float, num_predict: int, audit: Audit | None,
) -> Schema:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", model) or model.startswith("sk-"):
        raise AnalysisUnavailable("Invalid OpenAI model configuration.")
    tool_names = getattr(schema, "tool_names", None)
    actions = {name: action for action, name in (tool_names or {}).items()}
    body = {
        "model": model, "instructions": instructions, "input": content,
        "store": False, "max_output_tokens": num_predict,
        **_output_format(schema, actions),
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
                    f"{openai_base_url()}/responses", json=body,
                    headers={"Authorization": f"Bearer {api_key}"},
                )
            request.set(http_status=response.status_code)
            reason = fallback_reason(response.status_code)
            if reason:
                event["fallback_reason"] = reason
                raise OpenAIUnavailable(reason=reason)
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
            result = _parse_output(schema, message, actions)
            event["status"] = "complete"
            return result
        except httpx.TransportError as error:
            reason = "timeout" if isinstance(error, httpx.TimeoutException) else "transport"
            event["fallback_reason"] = reason
            raise OpenAIUnavailable(reason=reason) from None
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            raise AnalysisUnavailable("OpenAI returned an invalid response.") from None
        finally:
            if audit is not None:
                event["elapsed_ms"] = round((perf_counter() - started) * 1000)
                audit(event)
