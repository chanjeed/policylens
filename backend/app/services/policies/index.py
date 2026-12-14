"""Index immutable public policy editions. Never persist patient embeddings."""

from datetime import timedelta
from hashlib import sha256
from itertools import batched
import logging
import math
import os

from sqlalchemy import exists, or_, select, text, update
from sqlalchemy.orm import Session

from app.libs.ai import embedding
from app.services.analysis.passages import MAX_PASSAGES, PASSAGE_LENGTH, policy_passages
from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient
from app.database.models import PolicyChunk, PolicyVersion, now
from app.services.policies.search import (
    Passage, _cosine, _term_overlap, _vector, bm25, demo_titles, embedding_functions, fuse, tokens,
)
from app.services.audit import audit
from app.observability.telemetry import span

logger = logging.getLogger(__name__)


def profile() -> str:
    # Change the prefix when splitting, sanitization or pooling semantics change.
    name = embedding.profile_name()
    if name is None:
        # Keep existing Ollama editions readable, including after a rollback.
        name = os.getenv("POLICYLENS_EMBED_MODEL", "all-minilm")
        return f"v1:{PASSAGE_LENGTH}:" + sha256(name.encode()).hexdigest()
    return f"v2:{PASSAGE_LENGTH}:" + sha256(name.encode()).hexdigest()


def _ready(edition, key):
    # A whole edition is committed in one transaction. Ordinal 0 is the ready marker.
    return exists().where(PolicyChunk.edition == edition, PolicyChunk.profile == key, PolicyChunk.ordinal == 0)


def index_status(db: Session, row: PolicyVersion) -> str:
    if row.status != "published":
        return "inactive"
    try:
        key = profile()
    except AnalysisUnavailable:
        # Keep the edition and keyword preview accessible during model setup.
        return "retrying"
    if db.scalar(select(_ready(row.id, key))):
        return "ready"
    if row.index_error:
        return "retrying"
    return "building" if row.index_due_at else "queued"


def process_index_once(session_factory) -> bool:
    """A lease avoids holding a transaction during embedding."""
    try:
        key = profile()
    except AnalysisUnavailable:
        logger.warning("Policy indexing unavailable. Check the embedding backend and model revisions.")
        return False
    instant = now()
    lease = instant + timedelta(minutes=15)
    with session_factory.begin() as db:
        row = db.execute(
            select(PolicyVersion.id, PolicyVersion.pages).where(
                PolicyVersion.status == "published",
                ~_ready(PolicyVersion.id, key),
                or_(PolicyVersion.index_due_at.is_(None), PolicyVersion.index_due_at <= instant),
            ).order_by(PolicyVersion.created_at).limit(1).with_for_update(skip_locked=True)
        ).first()
        if row is None:
            return False
        edition, pages = row
        target = update(PolicyVersion).where(PolicyVersion.id == edition)
        db.execute(target.values(index_due_at=lease, index_error=False))

    with span("rag.index", page_count=len(pages)) as operation:
        chunks = []
        try:
            passages = policy_passages(edition, pages)
            if not passages:
                raise AnalysisUnavailable("No excerpts to index.")
            embed, _ = embedding_functions(OllamaClient(), recognized_titles=demo_titles())
            dimensions = None
            for batch in batched(passages, 48):
                vectors = embed([p.text for p in batch])
                for passage, vector in zip(batch, vectors, strict=True):
                    if dimensions is None:
                        dimensions = len(vector)
                    if len(vector) != dimensions or not any(vector):
                        raise AnalysisUnavailable("Invalid policy vector.")
                    chunks.append(PolicyChunk(
                        edition=edition, profile=key, ordinal=len(chunks),
                        page=passage.page, body=passage.text, embedding=vector,
                    ))
        except AnalysisUnavailable:
            logger.warning("Policy indexing unavailable. Retrying after one minute.")
            chunks = []

        with session_factory.begin() as db:
            # Background progress must not change the admin's optimistic edit revision.
            changed = db.execute(target.where(PolicyVersion.index_due_at == lease,
                                              PolicyVersion.status == "published").values(
                index_due_at=None if chunks else now() + timedelta(minutes=1), index_error=not chunks,
            ))
            if not changed.rowcount:
                operation.set(status="stale")
                return True
            db.add_all(chunks)
            outcome = "ready" if chunks else "retrying"
            audit(db, actor_id="analysis-worker", actor_role="system", action="policy_index",
                  outcome=outcome,
                  details={"policy_version_id": edition, "passages": len(chunks)})
        operation.set(status=outcome, passage_count=len(chunks))
        if not chunks:
            operation.fail("index_unavailable")
    return True


def search_index(db: Session, edition: str, queries: list[str], vectors: list[list[float]],
                 *, pages: set[int] | None = None, mode: str = "fts", limit: int = 4) -> list[list[Passage]] | None:
    """None means use the existing bounded on-demand path while the index is unavailable."""
    with span("rag.lookup", query_count=len(queries)) as operation:
        results = _lookup(db, edition, queries, vectors, pages=pages, mode=mode, limit=limit)
        operation.set(status="hit" if results is not None else "miss")
        return results


def _lookup(db: Session, edition: str, queries: list[str], vectors: list[list[float]],
            *, pages: set[int] | None, mode: str, limit: int) -> list[list[Passage]] | None:
    key = profile()
    if not db.scalar(select(_ready(edition, key))):
        return None
    conditions = [PolicyChunk.edition == edition, PolicyChunk.profile == key]
    if pages is not None:
        conditions.append(PolicyChunk.page.in_(pages))
    postgres = db.get_bind().dialect.name == "postgresql"
    output = []
    for query, vector in zip(queries, vectors, strict=True):
        columns = [PolicyChunk.ordinal, PolicyChunk.page, PolicyChunk.body]
        if postgres:
            columns.extend([
                text("ts_rank(to_tsvector('english', body), websearch_to_tsquery('english', :words))"),
                text("1.0 - (embedding <=> CAST(:query_vector AS vector))"),
            ])
        else:
            columns.append(PolicyChunk.embedding)
        statement = select(*columns).where(*conditions).order_by(PolicyChunk.ordinal)
        if pages is not None:
            statement = statement.limit(MAX_PASSAGES + 1)
        rows = db.execute(statement, {"words": " OR ".join(dict.fromkeys(tokens(query))),
                                      "query_vector": _vector(vector)}).all()
        if not rows or (pages is not None and len(rows) > MAX_PASSAGES):
            return None
        passages = [Passage(f"P{r.ordinal+1}", edition, r.page, r.body) for r in rows]
        bodies = [p.text for p in passages]
        if postgres:
            lexical = [float(r[3] or 0) for r in rows]
            semantic = [float(r[4]) if r[4] is not None and math.isfinite(r[4]) else 0.0 for r in rows]
        else:
            lexical = _term_overlap(query, bodies)
            semantic = [_cosine(vector, r[3]) for r in rows]
        if mode == "bm25":
            lexical = bm25(query, bodies)
        output.append(fuse(passages, lexical, semantic, limit))
    return output
