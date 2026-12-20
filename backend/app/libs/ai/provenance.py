"""Check catalog integrity for the legacy worker startup diagnostic only."""

from dataclasses import asdict
from functools import lru_cache
from hashlib import sha256
import json
import logging

from app.core.paths import ROOT
from app.services.policies.search import Policy, load_policies

_DATASET = ROOT / "dataset"
_LOG = logging.getLogger(__name__)
_CATALOG = "9cd96adfa156f2ae80760f2c699ebcf8200647d4484619cca6a5487c6472dc76"


@lru_cache(maxsize=1)
def _catalog() -> tuple[Policy, ...]:
    policies = load_policies(_DATASET)
    raw = json.dumps([asdict(policy) for policy in policies], sort_keys=True, default=str)
    if sha256(raw.encode()).hexdigest() != _CATALOG:
        _LOG.warning("Demo catalog failed verification.")
        return ()
    return policies
