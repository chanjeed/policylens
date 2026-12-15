"""Allow external inference only on byte-verified demo inputs.

The fixed fixture directory is shipped in the application image. Never consult
evaluation labels, request metadata or caller-configured dataset paths for trust.
"""

from dataclasses import asdict, replace
from functools import lru_cache
from hashlib import sha256
import json
import logging

from app.core.paths import ROOT
from app.integrations.cms import DOCUMENTS
from app.libs.ai.model_client import AnalysisUnavailable
from app.libs.ocr import read_pdf
from app.services.analysis.passages import policy_passages
from app.services.policies.search import Passage, Policy, load_policies

_DATASET = ROOT / "dataset"
_SYNTHETIC = _DATASET / "synthetic_policies"
_LOG = logging.getLogger(__name__)

# Review fixture changes before replacing these pins. The collection digest
# covers the sorted binary SHA-256 digests, independent of filenames.
_COLLECTIONS = {
    "evaluation/attachments/*.pdf": "176593f93b368fa04510a58c50830a1cf683094b13a26368fd79a97562622e26",
    "pdf/*.pdf": "e5e2e7fcb8cfd9bfafe8dd4f63a2a3c5641ae3f7c542c6bae4a3ac858975ee7b",
    "variants/*/*.pdf": "f82879b3732610c842986296ac1296e27afaee80a72a7a3d08c413b6dfe7c4c8",
}
_CATALOG = "9cd96adfa156f2ae80760f2c699ebcf8200647d4484619cca6a5487c6472dc76"


@lru_cache(maxsize=3)
def _digests(pattern: str) -> frozenset[bytes]:
    try:
        paths = _SYNTHETIC.glob(pattern)
        if pattern == "evaluation/attachments/*.pdf":
            # EDGE is an evaluation-only cohort. Keep the original byte pin unchanged.
            paths = (p for p in paths if not p.match("CASE-SYN-00[1-5]-EDGE[0-9][0-9].pdf"))
        values = sorted(sha256(path.read_bytes()).digest() for path in paths)
    except OSError:
        _LOG.warning("Demo fixture unavailable. Keeping inference local.")
        return frozenset()
    if sha256(b"".join(values)).hexdigest() != _COLLECTIONS[pattern]:
        _LOG.warning("Demo fixture collection failed verification. Keeping inference local.")
        return frozenset()
    return frozenset(values)


def trusted_policy(data: bytes) -> bool:
    """Only known synthetic editions and the public LCDs pinned by the CMS importer."""
    if not isinstance(data, bytes):
        return False
    digest = sha256(data).digest()
    return (
        any(digest.hex() == edition.digest for edition in DOCUMENTS)
        or digest in _digests("pdf/*.pdf")
        or digest in _digests("variants/*/*.pdf")
    )


@lru_cache(maxsize=1)
def _catalog() -> tuple[Policy, ...]:
    policies = load_policies(_DATASET)
    raw = json.dumps([asdict(policy) for policy in policies], sort_keys=True, default=str)
    if sha256(raw.encode()).hexdigest() != _CATALOG:
        _LOG.warning("Demo catalog failed verification. Keeping inference local.")
        return ()
    return policies


@lru_cache(maxsize=20)
def _approved_passages(policy: Policy) -> frozenset[tuple[int, str]]:
    data = (_SYNTHETIC / policy.path).read_bytes()
    if sha256(data).digest() not in _digests("pdf/*.pdf"):
        return frozenset()
    pages = [page.text for page in read_pdf(data)]
    return frozenset((p.page, p.text) for p in policy_passages(policy.id, pages))


def trusted_case(documents: list[dict], policy: Policy, ranked_rules: list[list[Passage]]) -> bool:
    """Only use with the built-in reader and document-only clinical retrieval.

    Database editions have independent storage IDs. Verify their complete
    definitions and retrieved text, including chunks returned from the index.
    """
    if not documents or not ranked_rules:
        return False
    attachments = _digests("evaluation/attachments/*.pdf")
    for document in documents:
        data = document.get("data")
        if not isinstance(data, bytes) or sha256(data).digest() not in attachments:
            return False
    try:
        for fixture in _catalog():
            # The original demo reserved version 1 for two different editions.
            # Only these exact library reissues can match the pinned v1 content.
            expected = fixture
            if (
                fixture.id in {"SYN-001", "SYN-009"} and fixture.version == "1"
                and policy.record_id and policy.path == f"library/{policy.record_id}"
                and policy.version == "1-eval1215"
            ):
                expected = replace(fixture, version="1-eval1215")
            if replace(policy, record_id=None, path=fixture.path) == expected:
                allowed = _approved_passages(fixture)
                return bool(allowed) and all(
                    group and all((p.page, p.text) in allowed for p in group)
                    for group in ranked_rules
                )
    except (OSError, ValueError, TypeError, KeyError, AnalysisUnavailable):
        _LOG.warning("Cannot verify demo policy. Keeping inference local.")
    return False
