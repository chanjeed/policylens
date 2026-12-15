"""Queue planning uses one strict Responses function call and never returns rows."""

import json

import httpx
import pytest

from app.agents.copilot.model import OpenAICopilot
from app.agents.copilot.queue_plan import Change, Deadline
from app.libs.ai.model_client import AnalysisUnavailable
from app.libs.ai.openai_client import OpenAIUnavailable


@pytest.fixture
def remote(monkeypatch, sessions):
    requests, events, output = [], [], []
    client = httpx.Client

    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={
            "status": "completed", "output": output, "usage": {"input_tokens": 42, "output_tokens": 9},
        })

    monkeypatch.setattr(httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(handle), **kw))
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    monkeypatch.setenv("POLICYLENS_OPENAI_MODEL", "gpt-6-luna")

    def generate():
        with sessions() as db:
            model = OpenAICopilot(db=db, audit=events.append)
        return model.generate(
            Change, instructions="Plan a queue read", num_predict=450,
            payload={"question": "Count open cases for reviewer@example.org"},
        )

    return generate, output, requests, events


def call(name="search_cases", **updates):
    arguments = Change(action="search", follow_up=False).model_dump(exclude={"action"})
    return {"type": "function_call", "name": name, "arguments": json.dumps(arguments | updates)}


@pytest.mark.parametrize("action,name", Change.tool_names.items())
def test_one_queue_function(remote, action, name):
    generate, output, requests, events = remote
    deadline = Deadline(op="within", value=2)
    output.extend([{"type": "reasoning"}, call(name, deadline=deadline.model_dump())])
    assert generate() == Change(action=action, follow_up=False, deadline=deadline)

    body, = requests
    assert body["tool_choice"] == "required" and body["parallel_tool_calls"] is False
    assert "text" not in body and body["store"] is False
    assert "example.org" not in body["input"]
    assert {tool["name"] for tool in body["tools"]} == {
        "search_cases", "count_cases", "group_cases", "compare_receipts", "next_page", "clarify", "unsupported",
    }
    for tool in body["tools"]:
        assert tool["type"] == "function" and tool["strict"] is True
        spec = tool["parameters"]
        assert set(spec["properties"]) == set(Change.model_fields) - {"action"}
        assert '"default"' not in json.dumps(spec)
        for obj in [spec, *spec["$defs"].values()]:
            assert obj["additionalProperties"] is False
            assert obj["required"] == list(obj["properties"])
    event, = events
    assert event["status"] == "complete" and event["prompt_eval_count"] == 42 and event["eval_count"] == 9
    assert "reviewer" not in str(event)


@pytest.mark.parametrize("invalid", [
    [], [call(), call()], [call("unknown")], [call() | {"status": "incomplete"}],
    [call(action="count")], [call(extra="private text")], [call(follow_up="false")],
    [call(status="invalid")], [call(deadline={"op": "any"})],
    [call() | {"arguments": "private text"}], [call() | {"arguments": "[]"}],
    [call() | {"arguments": '{"follow_up":false}'}],
    [call() | {"arguments": '{"follow_up":true,' + call()["arguments"][1:]}],
    [{"type": "message", "role": "assistant", "content": [
        {"type": "output_text", "text": Change(action="count", follow_up=False).model_dump_json()},
    ]}],
])
def test_invalid_function_call_is_not_replayed(remote, invalid):
    generate, output, requests, events = remote
    output.extend(invalid)
    with pytest.raises(AnalysisUnavailable) as exc:
        generate()
    assert not isinstance(exc.value, OpenAIUnavailable)
    assert len(requests) == len(events) == 1
    assert events[0]["status"] == "unavailable" and events[0]["eval_count"] == 9
    assert "private text" not in str(exc.value) + str(events)
