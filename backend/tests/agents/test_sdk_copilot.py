import asyncio
import json

from agents import Model
from openai.types.responses import Response, ResponseCompletedEvent, ResponseFunctionToolCall
import pytest

from app.agents.copilot.sdk import CopilotContext, select


class FakeModel(Model):
    def __init__(self, calls):
        self.calls = calls
        self.requests = []

    async def get_response(self, **kwargs):
        raise AssertionError("Expected streaming")

    async def stream_response(self, *args, **kwargs):
        tools = kwargs.get("tools") if "tools" in kwargs else args[3]
        self.requests.append({tool.name for tool in tools})
        output = [ResponseFunctionToolCall(type="function_call", call_id=str(i),
                  name=name, arguments=json.dumps(arguments))
                  for i, (name, arguments) in enumerate(self.calls)]
        yield ResponseCompletedEvent(type="response.completed", sequence_number=1,
            response=Response.model_construct(id="test", output=output, usage=None, status="completed"))


@pytest.mark.parametrize("scope,calls", [
    ("case", [("a", {}), ("b", {})]),
    ("queue", [("queue_read", {"change": {"action": "count", "follow_up": False}})]),
    ("library", [("workspace_read", {"plan": {"tool": "search", "terms": [], "status": ""}})]),
    ("policy", [("workspace_read", {"plan": {"tool": "criteria", "terms": [], "status": ""}})]),
    ("operations", [("workspace_read", {"plan": {"tool": "trend", "terms": [], "status": ""}})]),
])
def test_one_turn(scope, calls):
    allowed = {name for name, _ in calls}
    context = CopilotContext(scope, "test", allowed)
    model = FakeModel(calls)
    asyncio.run(select(model, context, "test", {"a": "A", "b": "B"}))
    assert model.requests == [allowed]
    assert len(context.selections) == len(calls)


@pytest.mark.parametrize("remote_failure", [None, 401, 429, 503])
def test_local_sdk_transport(monkeypatch, sessions, remote_failure):
    from types import SimpleNamespace
    import httpx2
    from app.agents.copilot import sdk

    requests = []
    def respond(request):
        if str(request.url) == "https://api.openai.com/v1/responses":
            assert remote_failure and not requests
            requests.append("remote")
            return httpx2.Response(remote_failure, json={"error": {"message": "simulated failure"}})
        assert str(request.url) == "http://localhost:11434/v1/chat/completions"
        data = json.loads(request.content)
        requests.append(data)
        assert data["stream"] is True
        assert [t["function"]["name"] for t in data["tools"]] == ["a"]
        delta = {"role": "assistant", "tool_calls": [{"id": "one", "index": 0,
                 "type": "function", "function": {"name": "a", "arguments": "{}"}}]}
        chunks = [{"id": "test", "created": 1, "object": "chat.completion.chunk", "model": "test",
                   "choices": [{"delta": part, "index": 0, "finish_reason": finish}]}
                  for part, finish in [(delta, None), ({}, "tool_calls")]]
        return httpx2.Response(200, headers={"content-type": "text/event-stream"},
            text="".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n")

    factory = sdk.DefaultAsyncHttpx2Client
    monkeypatch.setattr(sdk, "DefaultAsyncHttpx2Client",
        lambda **kw: factory(transport=httpx2.MockTransport(respond), **kw))
    if remote_failure:
        from app.agents.copilot.model import copilot_model
        monkeypatch.setenv("POLICYLENS_COPILOT_PROVIDER", "openai")
        monkeypatch.delenv("POLICYLENS_OPENAI_BASE_URL", raising=False)
        monkeypatch.setenv("OPENAI_API_KEY", "test-only")
        metrics = {}
        with sessions() as db:
            client = copilot_model(metrics, db)
            client.url = "http://localhost:11434"
            assert sdk.plan(client, "case", "test", {"question": "Status?"}, {"a": "A"}) == ["a"]
        assert len(requests) == 2 and requests[0] == "remote"
        assert metrics["provider"] == "ollama"
        assert metrics["fallback_reason"] == f"http_{remote_failure}"
        return
    client = SimpleNamespace(chat_model="test", url="http://localhost:11434", audit=None)
    ctx = CopilotContext("case", "test", {"a"})
    asyncio.run(sdk.run(client, False, ctx, "test", {"a": "A"}))
    assert len(requests) == 1 and ctx.selections == ["a"]


@pytest.mark.parametrize("base", [None, "https://gateway.example/team/v1/"])
def test_remote_sdk_transport(monkeypatch, base):
    if base is None:
        monkeypatch.delenv("POLICYLENS_OPENAI_BASE_URL", raising=False)
    else:
        monkeypatch.setenv("POLICYLENS_OPENAI_BASE_URL", base)
    expected = "https://gateway.example/team/v1" if base else "https://api.openai.com/v1"
    from types import SimpleNamespace
    import httpx2
    from app.agents.copilot import sdk

    requests = []
    def respond(request):
        assert str(request.url) == expected + "/responses"
        body = json.loads(request.content)
        requests.append(body)
        assert body["stream"] and body["store"] is False
        assert [item["name"] for item in body["tools"]] == ["a"]
        output = [{"id": "fc_1", "type": "function_call", "call_id": "call_1",
                   "name": "a", "arguments": "{}", "status": "completed"}]
        event = {"type": "response.completed", "sequence_number": 1,
                 "response": {"id": "resp_1", "object": "response", "output": output,
                              "model": "test", "status": "completed", "usage": None}}
        return httpx2.Response(200, headers={"content-type": "text/event-stream"},
            text=f"event: response.completed\ndata: {json.dumps(event)}\n\n")

    factory = sdk.DefaultAsyncHttpx2Client
    monkeypatch.setattr(sdk, "_api_key", lambda: "mock")
    monkeypatch.setattr(sdk, "DefaultAsyncHttpx2Client",
        lambda **kw: factory(transport=httpx2.MockTransport(respond), **kw))
    ctx = CopilotContext("case", "test", {"a"})
    asyncio.run(sdk.run(SimpleNamespace(audit=None), True, ctx, "test", {"a": "A"}))
    assert len(requests) == 1 and ctx.selections == ["a"]


def test_stop_cancels_inflight_sdk(monkeypatch):
    from threading import Event
    from types import SimpleNamespace
    from app.agents.copilot import sdk
    from app.agents.copilot.progress import stopped

    stop = Event()
    cleaned = Event()
    async def wait(*args):
        stop.set()
        try:
            await asyncio.sleep(10)
        finally:
            cleaned.set()

    monkeypatch.setattr(sdk, "select", wait)
    token = stopped.set(stop)
    try:
        client = SimpleNamespace(chat_model="test", url="http://localhost:11434")
        with pytest.raises(sdk.AnalysisUnavailable, match="Cancelled"):
            asyncio.run(sdk.run(client, False, None, "test", {}))
        assert cleaned.is_set()
    finally:
        stopped.reset(token)
