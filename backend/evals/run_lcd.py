"""Evaluate local LCD PDFs without seeding, writing drafts, or logging source text."""

import json
from collections import Counter
import unicodedata
from time import perf_counter

from app.core.paths import ROOT
from app.integrations.cms import DOCUMENTS, cms_policies
from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient
from app.libs.ocr import read_pdf
from app.services.policies.extraction import input_pages
from app.workflows.policy_extraction import extract_policy
from app.services.policies.lcd_candidates import candidates


# One literal probe per demo review prompt. These are not clinical gold labels.
PROBES = {
    "L33274": ["chronic anal fissure", "inadequate response to conservative"],
    "L33312": ["sling/solid seat/back", "significant postural asymmetries"],
    "L33558": ["tolerable change in glasses", "primary cause of decreased visual function",
               "Snellen visual acuity alone"],
    "L33718": ["in-person clinical evaluation by the treating practitioner", "15 events per hour",
               "instruction from the supplier"],
    "L33797": ["ordered and evaluated", "55 mm Hg", "home setting will improve"],
    "L33906": ["radiculopathy", "quality of life or function", "Pain duration of at least four"],
    "L34220": ["red flags", "conservative management lasting at least four weeks", "medical decision-making"],
    "L34428": ["supervision", "frequency and duration", "objective and measurable"],
    "L36575": ["Advanced joint disease", "trauma or arthritis", "unsuccessful conservative therapy"],
    "L37228": ["Venous insufficiency ulcers", "Selective debridement should only be done",
               "appropriate healing is not achieved"],
}


def normalized(text):
    return " ".join(text.split())


def probe_hits(reference, pages, selections):
    def fold(text):
        return normalized(unicodedata.normalize("NFKC", text)).casefold()

    probes = PROBES[reference["policy_id"]]
    hits = 0
    for rule, probe in zip(reference["criteria"], probes, strict=True):
        page = rule["page"]
        if fold(probe) not in fold(pages[page - 1]):
            raise ValueError(f"Check the evaluation anchor on page {page}: {probe}")
        hits += any(n == page and fold(probe) in fold(t) for n, t in selections)
    return hits


def measure(path, reference):
    model = OllamaClient()
    started = perf_counter()
    pages = [page.text for page in read_pdf(path.read_bytes())]
    parsed = perf_counter()
    try:
        draft = extract_policy(pages, model=model)
        error = None
    except AnalysisUnavailable as exc:
        draft, error = {"criteria": []}, type(exc).__name__
    elapsed = perf_counter() - started
    # The reference is only consulted after inference. These are selected indications,
    # not an exhaustive clinical annotation of all provisions.
    targets = {rule["page"] for rule in reference["criteria"]}
    legacy = input_pages(pages)
    pool = candidates(pages)
    lookup = {(p.page, normalized(p.text)): i for i, p in enumerate(pool, 1)}
    rules = draft["criteria"]
    ids = [lookup[(r["page"], normalized(r["text"]))] for r in rules]
    return {
        "id": reference["policy_id"], "pages": len(pages),
        "seconds": round(elapsed, 2), "parse_seconds": round(parsed - started, 2),
        "calls": model.total_calls, "error": error, "candidates": len(pool), "selected": ids,
        "categories": dict(Counter(r.get("category", "Unclassified") for r in rules)),
        "metadata": {k: draft.get(k) == reference[k] for k in ("policy_id", "version", "effective_date")},
        "targets": sorted(targets), "old_pages": sorted(targets.intersection(legacy)),
        "probes": len(reference["criteria"]),
        "old_hits": probe_hits(reference, pages, list(legacy.items())),
        "candidate_hits": probe_hits(reference, pages, list(lookup)),
        "selected_hits": probe_hits(reference, pages, [(r["page"], r["text"]) for r in rules]),
        "candidate_pages": sorted(targets & {p.page for p in pool}),
        "selected_pages": sorted(targets & {r["page"] for r in rules}),
        "verbatim": sum(r["text"] in pages[r["page"] - 1] for r in rules),
    }


if __name__ == "__main__":
    sources = list(cms_policies(ROOT / "dataset"))
    if len(sources) != len(DOCUMENTS):
        raise SystemExit("Install all matching local CMS PDF editions before evaluating.")
    for path, reference in sources:
        print(json.dumps(measure(path, reference)), flush=True)
