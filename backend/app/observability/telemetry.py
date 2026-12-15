"""Opt-in local tracing. Never record documents, queries, vectors or model I/O."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from decimal import Decimal
from functools import cache
import logging
import math
import os
import re
from threading import Event, Thread
from time import monotonic


logger = logging.getLogger(__name__)
PROGRESS_INTERVAL = 15
_parent = ContextVar("policylens_parent", default=None)
_ROOTS = {"policy.extract", "case.analysis", "rag.index", "rag.search", "embedding.batch", "ollama.resources"}
_KINDS = {
    "openai.responses": "LLM",
    "ollama.chat": "LLM", "embedding.batch": "EMBEDDING", "ollama.embed": "EMBEDDING",
    "rag.retrieve": "RETRIEVER", "rag.lookup": "RETRIEVER", "rag.rank": "RETRIEVER",
    "rag.search": "RETRIEVER", "rag.rerank": "RERANKER",
}
_STAGES = {
    *_ROOTS, *_KINDS, "case.run", "case.save", "case.documents", "case.assess",
    "case.prepare", "case.schema", "case.validate",
    "policy.pdf", "policy.select", "policy.prepare", "ollama.chat",
    "policy.schema", "policy.verify", "policy.save", "policy.progress",
}
_COUNTERS = {
    "cached_input_tokens", "estimated_cost_nano_usd", "input_tokens", "output_tokens", "total_tokens",
    "batch_count", "skipped_batches", "unclassified_count",
    "memory_bytes", "memory_limit_bytes", "elapsed_seconds",
    "document_count", "input_count", "query_count", "passage_count", "hit_count",
    "revision", "page_count", "char_count", "attempt", "num_ctx", "num_predict",
    "prompt_eval_count", "eval_count", "total_duration", "load_duration",
    "prompt_eval_duration", "eval_duration", "criterion_count", "http_status",
}
_ERRORS = {"suggestions_timeout", "suggestions_unavailable", "unreadable_pdf", "ocr_unavailable",
           "analysis_failed", "analysis_retry_limit", "index_unavailable"}


def estimated_cost_nano_usd(
    input_tokens: int, output_tokens: int, cached_input_tokens: int = 0,
) -> int | None:
    """Estimate text inference charges from operator rates. Missing prices mean unknown cost."""
    counts = (input_tokens, output_tokens, cached_input_tokens)
    if any(type(n) is not int or not 0 <= n < 2**31 for n in counts) or cached_input_tokens > input_tokens:
        return None
    input_rate = os.getenv("POLICYLENS_OPENAI_INPUT_USD_PER_MILLION", "")
    output_rate = os.getenv("POLICYLENS_OPENAI_OUTPUT_USD_PER_MILLION", "")
    cached_rate = os.getenv("POLICYLENS_OPENAI_CACHED_INPUT_USD_PER_MILLION") or input_rate
    rates = (input_rate, output_rate, cached_rate)
    if any(not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,9})?", rate) for rate in rates):
        return None
    # One dollar per million tokens is 1,000 nanodollars per token.
    amount = (input_tokens - cached_input_tokens) * Decimal(input_rate)
    amount += output_tokens * Decimal(output_rate) + cached_input_tokens * Decimal(cached_rate)
    return round(amount * 1000)


@cache
def _tracer():
    endpoint = os.getenv("POLICYLENS_PHOENIX_ENDPOINT")
    if not endpoint:
        return None
    local = re.fullmatch(r"http://(?:phoenix|localhost|127\.0\.0\.1|\[::1\]):([0-9]{1,5})/v1/traces", endpoint)
    if not local or not 1 <= int(local[1]) <= 65535:
        logger.warning("Policy tracing disabled. Configure a local Phoenix OTLP HTTP endpoint.")
        return None

    try:
        from opentelemetry.exporter.otlp.proto.http import Compression
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from requests import Session

        class LocalSession(Session):
            def request(self, method, url, **kwargs):
                # The exporter merges OTEL_EXPORTER_OTLP_HEADERS into either
                # session or request headers, including unrelated credentials.
                self.headers.clear()
                self.cookies.clear()
                kwargs["headers"] = {"Content-Type": "application/x-protobuf"}
                kwargs["allow_redirects"] = False
                return super().request(method, url, **kwargs)

        session = LocalSession()
        session.trust_env = False
        exporter = OTLPSpanExporter(
            endpoint=endpoint, session=session, timeout=2, compression=Compression.NoCompression,
        )
        # No global provider or environment-derived resource metadata. The SDK
        # drains the batch processor at normal process exit.
        service = {"api": "policylens-api", "monitor": "policylens-monitor"}.get(
            os.getenv("POLICYLENS_TRACE_ROLE"), "policylens-worker"
        )
        provider = TracerProvider(resource=Resource({
            "service.name": service,
            "openinference.project.name": "policylens",
        }))
        provider.add_span_processor(BatchSpanProcessor(exporter))
        return provider.get_tracer("policylens")
    except Exception:
        logger.warning("Policy tracing disabled. Check the optional OpenTelemetry installation.")
        return None


class Operation:
    """Only accept bounded numeric metadata, known outcomes and trusted identifiers."""

    def __init__(self) -> None:
        self._attributes = {}
        self._failed = False

    def set(self, **attrs) -> None:
        for key, value in attrs.items():
            if key in _COUNTERS and type(value) is int and 0 <= value < 2**63:
                self._attributes[key] = value
            elif key in {"cpu_percent", "memory_percent", "prompt_tokens_per_second", "output_tokens_per_second"}:
                if type(value) in {float, int} and 0 <= value < 2**63 and math.isfinite(value):
                    if key != "memory_percent" or value <= 100:
                        self._attributes[key] = float(value)
            elif key == "timeout_seconds" and type(value) in {float, int} and 0 < value <= 86400:
                self._attributes[key] = value
            elif type(value) is str:
                if key == "policy_version_id" and re.fullmatch(
                    r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", value
                ):
                    self._attributes[key] = value
                elif key == "done_reason" and value in {"length", "stop"}:
                    self._attributes[key] = value
                elif key == "status" and value in {
                    "draft", "failed", "stale", "ready", "retrying", "hit", "miss",
                    "indexed", "on_demand", "keyword", "no_evidence", "fallback",
                    "analyzing", "retrying",
                }:
                    self._attributes[key] = value
                elif key == "model" and re.fullmatch(r"[A-Za-z0-9_./:-]{1,128}", value):
                    self._attributes[key] = value

    def inference_metrics(self, data: dict) -> None:
        """Ollama reports durations in nanoseconds. Missing timing is not zero throughput."""
        self.set(**{key: data.get(key) for key in (
            "prompt_eval_count", "eval_count", "total_duration", "load_duration", "done_reason",
            "prompt_eval_duration", "eval_duration",
        )})
        for prefix, metric in (("prompt_eval", "prompt_tokens_per_second"), ("eval", "output_tokens_per_second")):
            count = self._attributes.get(f"{prefix}_count")
            duration = self._attributes.get(f"{prefix}_duration")
            if count and duration:
                self.set(**{metric: count * 1_000_000_000 / duration})

    def fail(self, error_code: str) -> None:
        self._failed = True
        if type(error_code) is str and error_code in _ERRORS:
            self._attributes["error_code"] = error_code


@contextmanager
def policy_progress(attempt: int, timeout: float) -> Iterator[None]:
    """Publish completed sibling spans while a policy chat request is still open."""
    parent = _parent.get()
    if parent is None or parent[0] != "policy.extract":
        yield
        return

    started = monotonic()
    stop = Event()

    def report():
        with span("policy.progress", attempt=attempt, timeout_seconds=timeout,
                  status="analyzing" if attempt == 1 else "retrying",
                  elapsed_seconds=int(monotonic() - started),
                  policy_version_id=parent[2]):
            pass

    def tick():
        while not stop.wait(PROGRESS_INTERVAL):
            report()

    report()
    thread = Thread(target=copy_context().run, args=(tick,), daemon=True)
    try:
        thread.start()
    except RuntimeError:
        logger.warning("Could not start policy progress reporting. Continuing extraction.")
    try:
        yield
    finally:
        stop.set()
        if thread.is_alive():
            thread.join(timeout=0.2)


@contextmanager
def span(name: str, **attrs) -> Iterator[Operation]:
    operation = Operation()
    parent = _parent.get()
    if name in {"model.prepare", "model.schema"}:
        scope = "case" if parent and parent[0] == "case.assess" else "policy"
        name = name.replace("model", scope)
    if name not in _STAGES or (parent is None and name not in _ROOTS):
        yield operation
        return

    try:
        tracer = _tracer()
        if tracer is not None:
            from opentelemetry.context import Context
            from opentelemetry.trace import StatusCode, set_span_in_context

            # Use an isolated context and explicit start/end so no exception
            # message, traceback or ambient request context can be captured.
            operation.set(**attrs)
            current = tracer.start_span(
                name, context=Context() if parent is None else parent[1],
                attributes={"openinference.span.kind": _KINDS.get(name, "CHAIN")},
            )
            token = _parent.set((name, set_span_in_context(current, Context()), attrs.get("policy_version_id")))
    except Exception:
        logger.warning("Could not start policy tracing. Continuing extraction.")
        tracer = None

    if tracer is None:
        yield operation
        return

    try:
        yield operation
    except BaseException as exc:
        operation._failed = True
        operation._attributes["exception.type"] = type(exc).__name__
        raise
    finally:
        _parent.reset(token)
        try:
            current.set_attributes(operation._attributes)
            current.set_status(StatusCode.ERROR if operation._failed else StatusCode.OK)
            current.end()
        except Exception:
            logger.warning("Could not finish policy tracing. Check the OpenTelemetry configuration.")
