"""Synthetic within-chart page retrieval. Run once per encoder in a fresh process."""
import argparse
import json
import math
import os
import resource
import statistics
import sys
from time import perf_counter

from app.libs.ai.embedding import FILES, get_encoder, profile_name, rerank, root
from app.services.policies.search import Passage, bm25, fuse
from evals.retrieval_cases import cases


def metrics(order, gold):
    dcg = lambda k: 1 / math.log2(k + 2)
    hits = [k for k, idx in enumerate(order[:4]) if idx in gold]
    return dict(top1=int(0 in hits), recall4=len(hits) / len(gold),
                ndcg4=sum(map(dcg, hits)) / sum(map(dcg, range(min(4, len(gold))))))


def run(name, cross):
    os.environ["POLICYLENS_EMBED_BACKEND"] = name
    encoder = get_encoder(None)
    encoder.encode(["warm up"], query=True)
    encoder.encode(["warm up"], query=False)
    if cross:
        rerank("test", ["warm up"], [0])
    timings, results = [], {}
    for item in cases():
        q, pages, gold = item["query"], item["passages"], item["relevant"]
        start = perf_counter()
        vec, = encoder.encode([q], query=True)
        docs = encoder.encode(pages, query=False)
        semantic = [sum(x*y for x, y in zip(vec, doc, strict=True)) for doc in docs]
        lexical = bm25(q, pages)
        passages = [Passage(str(i), "packet", i+1, t) for i, t in enumerate(pages)]
        hybrid = [int(p.key) for p in fuse(passages, lexical, semantic, 6)]
        if cross:
            hybrid = rerank(q, pages, hybrid)
        timings.append((perf_counter() - start) * 1000)
        if gold:
            orders = {"bm25": sorted(range(len(pages)), key=lexical.__getitem__, reverse=True),
                      "dense": sorted(range(len(pages)), key=semantic.__getitem__, reverse=True),
                      "hybrid_cross" if cross else "hybrid": hybrid}
            for label, order in orders.items():
                results.setdefault(label, []).append(metrics(order, gold))
    summary = {k: {m: round(statistics.mean(row[m] for row in rows), 4) for m in rows[0]}
               for k, rows in results.items()}
    print(json.dumps(dict(profile=profile_name(), scored=len(results["dense"]), timed=len(timings),
                          cross=(root() / "medcpt-cross/revision").read_text().strip() if cross else None,
                          median_ms=round(statistics.median(timings), 2),
                          p95_ms=round(sorted(timings)[math.ceil(.95*len(timings))-1], 2),
                          rss_mib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss /
                                        (1048576 if sys.platform == "darwin" else 1024)), scores=summary)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("backend", choices=FILES)
    parser.add_argument("--cross", action="store_true")
    args = parser.parse_args()
    run(args.backend, args.cross)
