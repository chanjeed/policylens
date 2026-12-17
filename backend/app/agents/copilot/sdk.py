"""One-turn planning only. Database rows never enter the SDK conversation."""
import asyncio
from dataclasses import dataclass, field
import json
import time

from agents import (Agent, ModelSettings, OpenAIChatCompletionsModel,
                    OpenAIResponsesModel, RunConfig, Runner, RunContextWrapper, function_tool)
from agents.exceptions import AgentsException
from openai import (APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI,
                    DefaultAsyncHttpx2Client, OpenAIError)
from openai.types.shared import Reasoning
from pydantic import ValidationError

from app.libs.ai.model_client import AnalysisUnavailable, _api_key, openai_base_url, openai_model
from app.observability import telemetry
from app.libs.ai.openai_client import OpenAIUnavailable, fallback_reason
from .queue_plan import Change
from .progress import stopped
from .workspace import Plan, TOOLS


@dataclass
class CopilotContext:
    scope: str
    instructions: str
    allowed: set[str]
    selections: list = field(default_factory=list)

    def accept(self, name, plan):
        if name not in self.allowed or len(self.selections) >= (3 if self.scope == "case" else 1):
            raise AnalysisUnavailable("Invalid tool selection.")
        self.selections.append(plan)
        return "Selected"


def enabled(name):
    return lambda ctx, agent: name in ctx.context.allowed


def case_tool(name, description):
    @function_tool(name_override=name, description_override=description,
                   is_enabled=enabled(name), failure_error_function=None)
    async def select(ctx: RunContextWrapper[CopilotContext]) -> str:
        return ctx.context.accept(name, name)
    return select


@function_tool(is_enabled=enabled("queue_read"), failure_error_function=None)
async def queue_read(ctx: RunContextWrapper[CopilotContext], change: Change) -> str:
    """Select a validated queue operation and requested filters."""
    return ctx.context.accept("queue_read", change)


@function_tool(is_enabled=enabled("workspace_read"), failure_error_function=None)
async def workspace_read(ctx: RunContextWrapper[CopilotContext], plan: Plan) -> str:
    """Choose a listed workspace read and its filters."""
    if plan.tool != "unsupported" and plan.tool not in TOOLS[ctx.context.scope]:
        raise AnalysisUnavailable("Invalid scope.")
    return ctx.context.accept("workspace_read", plan)


async def select(model, context, payload, descriptions):
    luna = isinstance(model, OpenAIResponsesModel) and model.model == "gpt-6-luna"
    agent = Agent[CopilotContext](
        name="PolicyLens", model=model,
        instructions=lambda ctx, agent: ctx.context.instructions,
        tools=[queue_read, workspace_read, *[case_tool(k, v) for k, v in descriptions.items()]],
        tool_use_behavior="stop_on_first_tool",
        model_settings=ModelSettings(tool_choice="required", store=False, max_tokens=1024,
                                     reasoning=Reasoning(effort="low") if luna else None),
    )
    result = Runner.run_streamed(agent, payload, context=context, max_turns=1,
                                 run_config=RunConfig(tracing_disabled=True))
    try:
        async for _ in result.stream_events():
            pass
    except asyncio.CancelledError:
        result.cancel()
        raise
    if not context.selections:
        raise AnalysisUnavailable("No tool selected.")
    return result.context_wrapper.usage


async def run(client, remote, context, content, descriptions):
    start = time.monotonic()
    async with AsyncOpenAI(
        api_key=_api_key() if remote else "ollama",
        base_url=openai_base_url() if remote else client.url + "/v1",
        max_retries=0, timeout=60,
        http_client=DefaultAsyncHttpx2Client(trust_env=False, follow_redirects=False),
    ) as api:
        model = (OpenAIResponsesModel(openai_model(), api) if remote
                 else OpenAIChatCompletionsModel(client.chat_model, api))
        task = asyncio.create_task(select(model, context, content, descriptions))
        stop = stopped.get()
        try:
            async with asyncio.timeout(90):
                while stop and not task.done():
                    if stop.is_set():
                        raise AnalysisUnavailable("Cancelled")
                    await asyncio.wait([task], timeout=0.2)
                usage = await task
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
    cached = getattr(usage.input_tokens_details, "cached_tokens", 0) or 0
    event = dict(provider="openai" if remote else "ollama",
                 elapsed_ms=int((time.monotonic()-start)*1000), prompt_eval_count=usage.input_tokens,
                 eval_count=usage.output_tokens, cached_input_tokens=cached)
    if remote:
        event["model"] = openai_model()
        cost = telemetry.estimated_cost_nano_usd(usage.input_tokens, usage.output_tokens, cached)
        if cost is not None:
            event["estimated_cost_nano_usd"] = cost
    if client.audit:
        client.audit(event)


def plan(client, scope, instructions, payload, descriptions=None):
    from .model import OpenAICopilot
    descriptions = descriptions or {}
    allowed = set(descriptions) if scope == "case" else {
        "queue_read" if scope == "queue" else "workspace_read"}
    context = CopilotContext(scope, instructions, allowed)
    content = json.dumps(client._prepare_payload(payload), ensure_ascii=False)
    if len(content) > 72000:
        raise AnalysisUnavailable("Input exceeds budget.")
    remote = isinstance(client, OpenAICopilot) and not client.fallback_reason
    while True:
        try:
            asyncio.run(run(client, remote, context, content, descriptions))
            break
        except (AgentsException, OpenAIError, ValidationError, TimeoutError, OpenAIUnavailable) as exc:
            reason = None
            if isinstance(exc, OpenAIUnavailable):
                reason = exc.reason
            elif isinstance(exc, APIStatusError):
                reason = fallback_reason(exc.status_code)
            elif isinstance(exc, (TimeoutError, APITimeoutError)):
                reason = "timeout"
            elif isinstance(exc, APIConnectionError):
                reason = "transport"
            if not remote or not reason or context.selections:
                raise AnalysisUnavailable(type(exc).__name__) from None
            client.switch_local(reason)
            remote = False
            context = CopilotContext(scope, instructions, allowed)
    return list(dict.fromkeys(context.selections)) if scope == "case" else context.selections[0]
