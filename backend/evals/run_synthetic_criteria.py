"""Measure exact rule text and page matches on local synthetic PDFs without saving drafts."""

import argparse
import json
from collections import Counter
from pathlib import Path

from app.libs.ai.model_client import AnalysisUnavailable
from app.libs.ocr import read_pdf
from app.privacy import dataset_root
from app.services.policies.extraction import extract_policy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=("easy", "unlabelled"), default="unlabelled")
    parser.add_argument("--policy", action="append", help="Policy ID to evaluate, repeatable")
    args = parser.parse_args()
    root = dataset_root() / "synthetic_policies"
    references = json.loads((root / "policy_manifest.json").read_text())
    if args.policy and set(args.policy) - {row["policy_id"] for row in references}:
        parser.error("Unknown policy ID")
    total = Counter()
    for row in references:
        if args.policy and row["policy_id"] not in args.policy:
            continue
        path = root / "variants" / args.variant / Path(row["path"]).name
        pages = [page.text for page in read_pdf(path.read_bytes())]
        try:
            rules = extract_policy(pages, source="synthetic")["criteria"]
        except AnalysisUnavailable as exc:
            print(row["policy_id"], type(exc).__name__, flush=True)
            rules = []
            total["failures"] += 1
        expected = Counter((r["page"], r["criterion_text"]) for r in row["criteria"])
        actual = Counter((r["page"], r["text"]) for r in rules)
        counts = dict(matched=sum((actual & expected).values()), extra=sum((actual - expected).values()),
                      missed=sum((expected - actual).values()))
        total.update(counts)
        print(row["policy_id"], counts, flush=True)
    print("Total", dict(total))


if __name__ == "__main__":
    main()
