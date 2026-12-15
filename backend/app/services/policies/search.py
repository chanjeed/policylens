"""Policy metadata filtering and hybrid ranking over a shared set of passages."""

import json
import math
import os
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from functools import lru_cache, partial
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from app.libs.ai import embedding
from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient
from app.privacy import as_date, dataset_root, sanitize_text
from app.observability.telemetry import span

TOKEN = re.compile(r"[a-z0-9]+", re.I)
STOP = set("the a an for of and or to this that with in on is was it which at its be".split())
Embed = Callable[[list[str]], list[list[float]]]
EMBED_BATCH_SIZE = 48


@dataclass(frozen=True)
class Criterion:
    id: str
    text: str
    required_documents: tuple[str, ...]
    page: int
    supporting_pages: tuple[int, ...]
    any_of: tuple[str, ...] = ()


@dataclass(frozen=True)
class Policy:
    id: str
    version: str
    plan_id: str
    title: str
    service_type: str
    service_codes: tuple[str, ...]
    path: str
    effective_date: date
    scope: str
    limitations: str
    criteria: tuple[Criterion, ...]
    source: str = "synthetic"
    record_id: str | None = None

    def matches_service(self, code: str, service_type: str | None) -> bool:
        return code.upper() in self.service_codes and (
            not service_type or service_type.casefold() == self.service_type.casefold()
        )


@dataclass(frozen=True)
class Passage:
    key: str
    document_id: str
    page: int
    text: str


@lru_cache(maxsize=4)
def load_policies(root: Path | None = None) -> tuple[Policy, ...]:
    root = (root or dataset_root()) / "synthetic_policies"
    manifest = json.loads((root / "policy_manifest.json").read_text(encoding="utf-8"))
    titles = {
        f"SYN-{entry['number']:03d}": entry["title"]
        for entry in json.loads((root / "policies.json").read_text(encoding="utf-8"))
    }
    return tuple(
        Policy(
            id=row["policy_id"],
            version=row["version"],
            plan_id=row["plan_id"],
            title=titles[row["policy_id"]],
            service_type=row["service_type"],
            service_codes=tuple(row["service_codes"]),
            path=row["path"],
            effective_date=date.fromisoformat(row["effective_date"]),
            scope=row["scope"],
            limitations=row["limitations"],
            criteria=tuple(
                Criterion(item["criterion_id"], item["criterion_text"], tuple(item["required_documents"]),
                          item["page"], tuple(item.get("supporting_pages", ())), tuple(item.get("any_of", ())))
                for item in row["criteria"]
            ),
        )
        for row in manifest
    )


def demo_titles() -> tuple[str, ...]:
    """Only the bundled service names are trusted exceptions to person-name masking."""
    # Never treat an uploaded title as trusted or read evaluation answers at runtime.
    return (
        "Lumbar MRI", "Cataract Extraction", "Total Knee Arthroplasty", "Epidural Steroid Injection",
        "Botulinum Toxin Injection", "Positive Airway Pressure Device", "Home Oxygen Equipment",
        "Wheelchair Seating", "Wound Care", "Outpatient Physical Therapy", "Shoulder MRI", "Spinal Fusion",
        "Knee Brace", "Home Sleep Apnea Test", "Continuous Glucose Monitor", "Outpatient Occupational Therapy",
        "Outpatient Speech Therapy", "Home Nebulizer", "Compression Garment", "Low Vision Rehabilitation",
    )


def effective_policies(policies: tuple[Policy, ...], plan_id: str, received_at: str | None) -> list[Policy]:
    """Resolve editions before matching codes so a removed code cannot revive an old rule."""
    day = as_date(received_at)
    current: dict[str, Policy] = {}
    for policy in policies:
        if policy.plan_id.casefold() != plan_id.casefold() or (day and day < policy.effective_date):
            continue
        key = policy.id.casefold()
        if key not in current or current[key].effective_date < policy.effective_date:
            current[key] = policy
    return list(current.values())


def policy_candidates(*, plan_id: str, service_code: str | None, service_type: str | None = None,
                      received_at: str | None = None, policies: tuple[Policy, ...] | None = None) -> list[Policy]:
    if not service_code or not plan_id:
        return []
    catalog = load_policies() if policies is None else policies
    return [
        policy for policy in effective_policies(catalog, plan_id, received_at)
        if policy.matches_service(service_code, service_type)
    ]


def tokens(text: str) -> list[str]:
    return [term for term in TOKEN.findall(text.casefold()) if term not in STOP]


def bm25(query: str, texts: list[str]) -> list[float]:
    documents = [tokens(text) for text in texts]
    query_terms = set(tokens(query))
    frequencies = Counter(term for doc in documents for term in set(doc) & query_terms)
    average = sum(map(len, documents)) / len(documents) if documents else 0
    scores = []
    for document in documents:
        counts = Counter(document)
        denominator = 1.2 * (0.25 + 0.75 * len(document) / (average or 1))
        scores.append(sum(
            math.log1p((len(documents) - frequencies[term] + 0.5) / (frequencies[term] + 0.5))
            * counts[term] * 2.2 / (counts[term] + denominator)
            for term in query_terms if counts[term]
        ))
    return scores


def _term_overlap(query: str, texts: list[str]) -> list[float]:
    terms = set(tokens(query))
    return [sum(1 for token in tokens(text) if token in terms) for text in texts]


def _cosine(left: list[float], right: list[float]) -> float:
    norm = math.sqrt(sum(value * value for value in left) * sum(value * value for value in right))
    return sum(a * b for a, b in zip(left, right, strict=True)) / norm if norm else 0.0


def _vector(values: list[float]) -> str:
    return "[" + ",".join(format(float(value), ".8g") for value in values) + "]"


def _postgres_scores(query: str, query_vector: list[float], texts: list[str],
                     vectors: list[list[float]], mode: str) -> tuple[list[float], list[float]]:
    from sqlalchemy import text
    from sqlalchemy.exc import SQLAlchemyError

    try:
        from app.database.session import engine

        values = []
        parameters = {"qvec": _vector(query_vector)}
        lexical_sql = "NULL"
        if mode == "fts":
            parameters["query"] = " OR ".join(dict.fromkeys(tokens(query)))
            lexical_sql = "ts_rank(to_tsvector('english', body), websearch_to_tsquery('english', :query))"
        for index, (body, vector) in enumerate(zip(texts, vectors, strict=True)):
            values.append(f"({index}, CAST(:body{index} AS TEXT), CAST(:vec{index} AS vector))")
            parameters[f"body{index}"] = body if mode == "fts" else None
            parameters[f"vec{index}"] = _vector(vector)
        statement = text(
            f"SELECT idx, {lexical_sql}, "
            "1.0 - (embedding <=> CAST(:qvec AS vector)) "
            "FROM (VALUES " + ", ".join(values) + ") AS passages(idx, body, embedding) ORDER BY idx"
        )
        # Use the service engine so there is one connection pool per process.
        database = engine() if callable(engine) else engine
        with database.connect() as connection:
            rows = connection.execute(statement, parameters).all()
    except (ImportError, SQLAlchemyError):
        raise AnalysisUnavailable("PostgreSQL passage ranking is unavailable.") from None
    lexical = bm25(query, texts) if mode == "bm25" else [float(row[1] or 0.0) for row in rows]
    return lexical, [
        float(row[2]) if row[2] is not None and math.isfinite(row[2]) else 0.0 for row in rows
    ]


def _scores(queries: list[str], texts: list[str], vectors: list[list[float]], mode: str):
    corpus = vectors[len(queries):]
    database_url = os.environ.get("POLICYLENS_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
    for query, query_vector in zip(queries, vectors[:len(queries)], strict=True):
        if database_url.startswith(("postgresql:", "postgresql+")):
            lexical, semantic = _postgres_scores(query, query_vector, texts, corpus, mode)
        else:
            lexical = bm25(query, texts) if mode == "bm25" else _term_overlap(query, texts)
            semantic = [_cosine(query_vector, vector) for vector in corpus]
        yield lexical, semantic


def embedding_functions(model: OllamaClient, **settings) -> tuple[Embed, Embed | None]:
    """Return document and optional query encoders. Ollama masks its own mixed batches."""
    encoder = embedding.get_encoder(model)
    if encoder is None:
        return partial(model.embed, **settings), None
    audit = settings.pop("audit", None) or getattr(model, "audit", None)

    def encode(texts: list[str], *, query: bool) -> list[list[float]]:
        masked = [sanitize_text(text, **settings) for text in texts]
        if not masked:
            return []
        if len(masked) > 64 or any(len(text) > 4_000 for text in masked):
            raise AnalysisUnavailable("Search passages exceeded the local embedding budget.")
        started = perf_counter()
        status = "unavailable"
        try:
            model.total_calls += 1
            with span("embedding.batch", input_count=len(masked)):
                vectors = encoder.encode(masked, query=query)
            status = "complete"
            return vectors
        finally:
            if audit is not None:
                audit({
                    "stage": "embedding", "status": status, "input_count": len(masked),
                    "masked_prompt": "evidence passage embedding with clinical text omitted",
                    "prompt_fingerprint": sha256(json.dumps(masked, ensure_ascii=False).encode()).hexdigest(),
                    "elapsed_ms": round((perf_counter() - started) * 1000),
                })

    return partial(encode, query=False), partial(encode, query=True)


def rank_passages(
    queries: list[str],
    passages: list[Passage],
    embed: Embed,
    *,
    embed_queries: Embed | None = None,
    mode: str = "fts",
    limit: int = 4,
) -> list[list[Passage]]:
    return rank_with_queries(queries, passages, embed, embed_queries=embed_queries, mode=mode, limit=limit)[0]


def rank_with_queries(
    queries: list[str], passages: list[Passage], embed: Embed,
    *, mode: str, limit: int = 4, embed_queries: Embed | None = None,
) -> tuple[list[list[Passage]], list[list[float]]]:
    """Fuse lexical and vector ranks, retaining query vectors for indexed policy lookup."""
    with span("rag.rank", query_count=len(queries), passage_count=len(passages)):
        if mode not in {"fts", "bm25"}:
            raise ValueError("Unknown search mode.")
        if not passages:
            return [[] for _ in queries], []
        texts = [passage.text for passage in passages]
        vectors = _encode_search_inputs(queries, texts, embed, embed_queries)
        output = []
        for lexical, semantic in _scores(queries, texts, vectors, mode):
            output.append(fuse(passages, lexical, semantic, limit))
        return output, vectors[:len(queries)]


def _encode_search_inputs(
    queries: list[str], texts: list[str], embed: Embed, embed_queries: Embed | None,
) -> list[list[float]]:
    """Keep query vectors first, even when a single encoder handles mixed batches."""
    if embed_queries:
        groups = ((embed_queries, queries), (embed, texts))
    else:
        groups = ((embed, [*queries, *texts]),)
    vectors = []
    for encode, inputs in groups:
        for offset in range(0, len(inputs), EMBED_BATCH_SIZE):
            vectors.extend(encode(inputs[offset:offset + EMBED_BATCH_SIZE]))
    return vectors


def fuse(passages: list[Passage], lexical: list[float], semantic: list[float], limit: int) -> list[Passage]:
    """Reciprocal rank fusion shared by stored policy and transient case search."""
    ordinal = lambda index: (passages[index].document_id, passages[index].page, passages[index].key)
    lexical_order = sorted(range(len(passages)), key=lambda index: (-lexical[index], ordinal(index)))
    semantic_order = sorted(range(len(passages)), key=lambda index: (-semantic[index], ordinal(index)))
    fused = Counter()
    for source, ordering in ((lexical, lexical_order), (semantic, semantic_order)):
        for rank, index in enumerate(ordering, 1):
            if source[index] > 0:
                fused[index] += 1 / (60 + rank)
    ordering = sorted(fused, key=lambda index: (-fused[index], ordinal(index)))
    return [passages[index] for index in ordering[:limit]]
