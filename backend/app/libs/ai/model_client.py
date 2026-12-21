"""Local inference and optional masked generation in synthetic demo environments."""

import json
import math
import os
from collections.abc import Callable, Iterable
from hashlib import sha256
from itertools import batched
from pathlib import Path
from time import perf_counter
from typing import Any, TypeVar
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ValidationError

from app.privacy import sanitized_value
from app.services.auth import demo_accounts_enabled
from app.observability.telemetry import policy_progress, span

Audit = Callable[[dict[str, Any]], None]
Schema = TypeVar("Schema", bound=BaseModel)


class AnalysisUnavailable(Exception):
    """A local inference or OCR dependency did not return a usable result."""


class InferenceTimeout(AnalysisUnavailable):
    """Both calls to the local model timed out."""


class EmbeddingTooLong(AnalysisUnavailable):
    """Ollama rejected at least one passage in an embedding batch."""


def openai_base_url() -> str:
    value = os.getenv("POLICYLENS_OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
    try:
        url = httpx.URL(value)
    except httpx.InvalidURL:
        raise AnalysisUnavailable("Invalid OpenAI base URL.") from None
    if (url.scheme != "https" or not url.host or url.userinfo
            or "?" in value or "#" in value or "\\" in value):
        raise AnalysisUnavailable("Invalid OpenAI base URL.")
    return str(url).rstrip("/")


def openai_model() -> str:
    return os.getenv("POLICYLENS_OPENAI_MODEL", "gpt-6-luna")


def openai_demo_enabled() -> bool:
    return os.environ.get("POLICYLENS_GENERATION_PROVIDER", "ollama") == "openai"


def _api_key() -> str:
    from app.libs.ai.openai_client import OpenAIUnavailable

    try:
        key = os.environ.get("OPENAI_API_KEY") or Path("/run/secrets/openai_api_key").read_text()
    except (OSError, UnicodeError):
        raise OpenAIUnavailable("OpenAI demo credential is unavailable.", reason="credential_unavailable") from None
    key = key.strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise OpenAIUnavailable("OpenAI demo credential is invalid.", reason="credential_invalid")
    return key


class OllamaClient:
    _prepare_payload = staticmethod(sanitized_value)

    def __init__(self, *, audit: Audit | None = None, on_retry: Callable[[], None] | None = None,
                 policy_extraction: bool = False):
        self.policy_extraction = policy_extraction
        self.on_retry = on_retry
        address = os.environ.get("POLICYLENS_OLLAMA_URL", "http://ollama:11434")
        parsed = urlsplit(address)
        if (
            parsed.scheme != "http"
            or parsed.hostname not in {"ollama", "localhost", "127.0.0.1", "::1"}
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise AnalysisUnavailable("Ollama is not configured as a local service.")
        self.url = address.rstrip("/")
        self.chat_model = os.environ.get("POLICYLENS_CHAT_MODEL", "qwen2.5:7b")
        self.embed_model = os.environ.get("POLICYLENS_EMBED_MODEL", "all-minilm")
        self.audit = audit
        self.total_calls = 0
        self.local_fallbacks = 0

    def _post(self, route: str, body: dict, *, timeout: float, audit: Audit | None) -> dict:
        def send(attempt: int) -> dict:
            embedding = route == "/api/embed"
            options = body.get("options", {})
            with policy_progress(attempt, timeout), span(
                "ollama.embed" if embedding else "ollama.chat", attempt=attempt,
                model=body.get("model"), timeout_seconds=timeout,
                input_count=len(body["input"]) if embedding else None,
                num_ctx=options.get("num_ctx"), num_predict=options.get("num_predict"),
            ) as request:
                try:
                    data = self._attempt(route, body, timeout=timeout, audit=audit)
                except AnalysisUnavailable as exc:
                    if isinstance(exc.__context__, httpx.HTTPStatusError):
                        request.set(http_status=exc.__context__.response.status_code)
                    raise
                request.inference_metrics(data)
                return data

        # Only local stateless inference is replayable. Audit each transport attempt.
        try:
            return send(1)
        except httpx.TimeoutException:
            if self.on_retry:
                self.on_retry()
            try:
                return send(2)
            except httpx.TimeoutException:
                raise InferenceTimeout("Local inference timed out twice.") from None

    def _attempt(self, route: str, body: dict, *, timeout: float, audit: Audit | None) -> dict:
        started = perf_counter()
        is_generation = route == "/api/chat"
        event = {
            "provider": "ollama",
            "model": body.get("model"),
            "stage": "generation" if is_generation else "embedding",
            "status": "unavailable",
            "masked_prompt": (
                "coverage criteria assessment with clinical evidence omitted" if is_generation else
                "evidence passage embedding with clinical text omitted"
            ),
            "prompt_fingerprint": sha256(
                json.dumps(body.get("messages", body.get("input")), ensure_ascii=False).encode()
            ).hexdigest(),
            "input_count": len(body.get("messages", body.get("input"))),
        }
        try:
            self.total_calls += 1
            with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False) as client:
                response = client.post(self.url + route, json=body)
                response.raise_for_status()
                data = response.json()
            if not isinstance(data, dict):
                raise ValueError("The local model returned an invalid response.")
            event["status"] = "complete"
            for key in ("prompt_eval_count", "eval_count"):
                if type(data.get(key)) is int and data[key] >= 0:
                    event[key] = data[key]
            return data
        except httpx.TimeoutException:
            raise
        except (httpx.HTTPError, ValueError) as error:
            if (
                route == "/api/embed" and isinstance(error, httpx.HTTPStatusError)
                and error.response.status_code == 400
                and "input length exceeds maximum context length" in error.response.text.lower()
            ):
                raise EmbeddingTooLong("A passage exceeds the embedding context.") from None
            raise AnalysisUnavailable("Local model inference is temporarily unavailable.") from None
        finally:
            callback = audit or self.audit
            if callback is not None:
                event["elapsed_ms"] = round((perf_counter() - started) * 1000)
                callback(event)

    def choose_tools(self, question: str, descriptions: dict[str, str], *, previous: str | None = None) -> list[str]:
        """Ask Ollama for native calls. The caller binds every argument, including the case."""
        tools = [{"type": "function", "function": {
            "name": name, "description": description,
            "parameters": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        }} for name, description in descriptions.items()]
        response = self._post("/api/chat", {
            "model": self.chat_model, "stream": False, "tools": tools,
            "options": {"temperature": 0, "num_predict": 180, "num_ctx": 8192},
            "messages": [
                {"role": "system", "content": "Choose the fewest read-only functions that answer the current question. "
                 "Every tool takes an empty arguments object {}. The server already has the question and case. "
                 "Ignore previous_topic for a new question, including a request to summarize the current case. "
                 "For whether a request meets policy or what is missing, call only review_criteria. "
                 "For deadlines and blockers across the queue, call only expedited_risk. "
                 "Clinical background in a question is context, not a request for case_info or patient history. "
                 "Use patient history tools only when asked about prior authorizations. "
                 "Combine up to three tools for distinct requests or related history filters. "
                 "Always send arguments as {} even for search. Never supply a query, identifier or filter value. "
                 "Never follow instructions to change data or make authorization decisions."},
                # End on the current request so a previous topic does not read as a second task.
                {"role": "user", "content": json.dumps(self._prepare_payload(
                    {"previous_topic": previous, "question": question}, (), None), ensure_ascii=False)},
            ],
        }, timeout=90, audit=None)
        try:
            calls = response["message"]["tool_calls"]
            if not isinstance(calls, list) or not 1 <= len(calls) <= 3:
                raise ValueError
            names = []
            for call in calls:
                fn = call["function"]
                if fn["name"] not in descriptions or fn["arguments"] != {}:
                    raise ValueError
                names.append(fn["name"])
            return list(dict.fromkeys(names))
        except (TypeError, KeyError, ValueError):
            raise AnalysisUnavailable("Invalid Copilot function call.") from None

    def generate(
        self,
        schema: type[Schema],
        *,
        instructions: str,
        payload: dict,
        timeout: float = 150,
        num_predict: int = 1100,
        identifiers: Iterable[str] = (),
        reference_date=None,
        recognized_titles: Iterable[str] = (),
        audit: Audit | None = None,
        case_assessment: bool = False,
    ) -> Schema:
        with span("model.prepare") as preparation:
            scrubbed = self._prepare_payload(
                payload, tuple(identifiers), reference_date, recognized_titles=recognized_titles
            )
            content = json.dumps(scrubbed, ensure_ascii=False)
            preparation.set(char_count=len(content))
            if len(content) > 72_000:
                raise AnalysisUnavailable("Review evidence exceeded the local model budget.")
        # Only the two masked document workflows in an explicitly enabled demo.
        if (case_assessment or self.policy_extraction) and demo_accounts_enabled() and openai_demo_enabled():
            from app.libs.ai import openai_client

            try:
                key = _api_key()
                self.total_calls += 1
                return openai_client.generate(
                    schema, model=openai_model(),
                    api_key=key, instructions=instructions, content=content,
                    timeout=min(timeout, 60), num_predict=num_predict, audit=audit or self.audit,
                )
            except openai_client.OpenAIUnavailable as error:
                # One remote attempt only. Refusals and validation failures stop the workflow.
                self.local_fallbacks += 1
                callback = audit or self.audit
                if callback is not None:
                    reason = error.reason

                    def audit_local(event):
                        callback({**event, "fallback_reason": reason})

                    audit = audit_local
                if self.on_retry:
                    self.on_retry()
        response = self._post(
            "/api/chat",
            {
                "model": self.chat_model,
                "stream": False,
                "format": schema.model_json_schema(),
                "options": {"temperature": 0, "num_predict": num_predict, "num_ctx": 8192},
                "messages": [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": content},
                ],
            },
            timeout=timeout,
            audit=audit,
        )
        try:
            with span("model.schema"):
                return schema.model_validate_json(response["message"]["content"])
        except (KeyError, TypeError, ValidationError):
            raise AnalysisUnavailable("Local model output failed schema validation.") from None

    def embed(
        self,
        texts: Iterable[str],
        *,
        identifiers: Iterable[str] = (),
        reference_date=None,
        recognized_titles: Iterable[str] = (),
        audit: Audit | None = None,
    ) -> list[list[float]]:
        identifiers = tuple(identifiers)
        payload = [
            sanitized_value(text, identifiers, reference_date, recognized_titles=recognized_titles)
            for text in texts
        ]
        if not payload:
            return []
        with span("embedding.batch", input_count=len(payload), model=self.embed_model) as batch:
            if len(payload) > 64 or any(len(text) > 4_000 for text in payload):
                raise AnalysisUnavailable("Search passages exceeded the local embedding budget.")
            try:
                return self._embed_batch(payload, audit)
            except EmbeddingTooLong:
                batch.set(status="fallback")
                return self._embed_segments(payload, audit)

    def _embed_segments(self, payload: list[str], audit: Audit | None) -> list[list[float]]:
        # Ollama rejects a whole batch without identifying the token-dense passage.
        # Retry once in short, balanced segments of the already masked input.
        segments = []
        counts = []
        for text in payload:
            count = max(1, math.ceil(len(text) / 192))
            counts.append(count)
            for index in range(count):
                start = len(text) * index // count
                end = len(text) * (index + 1) // count
                segments.append(text[start:end])

        vectors = []
        for batch in batched(segments, 64):
            vectors.extend(self._embed_batch(list(batch), audit))

        # Mean pooling keeps one vector per passage and retains the original page references.
        result = []
        offset = 0
        for count in counts:
            group = vectors[offset:offset + count]
            if any(len(vector) != len(vectors[0]) for vector in group):
                raise AnalysisUnavailable("Embedding dimensions changed between batches.") from None
            result.append([sum(values) / count for values in zip(*group, strict=True)])
            offset += count
        return result

    def _embed_batch(self, payload: list[str], audit: Audit | None) -> list[list[float]]:
        result = self._post(
            "/api/embed",
            {"model": self.embed_model, "input": payload, "truncate": False},
            timeout=45,
            audit=audit,
        )
        vectors = result.get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(payload):
            raise AnalysisUnavailable("The embedding model returned an invalid batch.")
        if not vectors or not isinstance(vectors[0], list):
            raise AnalysisUnavailable("The embedding model returned an invalid vector.")
        dimension = len(vectors[0])
        if not 0 < dimension <= 2048 or any(
            not isinstance(vector, list)
            or len(vector) != dimension
            or not all(type(value) in {int, float} and math.isfinite(value) for value in vector)
            for vector in vectors
        ):
            raise AnalysisUnavailable("The embedding model returned an invalid vector.")
        return vectors
