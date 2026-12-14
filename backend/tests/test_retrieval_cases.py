"""Validate the synthetic retrieval benchmark independently of scoring or models."""

import json
from pathlib import Path

from evals.retrieval_cases import cases


def test_retrieval_packets_are_reproducible_and_cover_synthetic_policies():
    rows = cases()
    assert rows == cases()
    assert len({row["id"] for row in rows}) == len(rows)
    assert len({row["query"] for row in rows}) == len(rows)
    assert sum(bool(row["relevant"]) for row in rows) >= 60
    manifest = Path(__file__).resolve().parents[2] / "dataset/synthetic_policies/policy_manifest.json"
    policies = {item["policy_id"] for item in json.loads(manifest.read_text())}
    topics = {row["id"].rsplit("-", 1)[0] for row in rows}
    assert len(topics) >= 10
    assert topics <= policies


def test_gold_indices_match_packet_bounds_and_do_not_have_a_fixed_position():
    positions = set()
    for row in cases():
        pages = row["passages"]
        gold = row["relevant"]
        assert len(pages) == len(set(pages)) >= 8
        assert all(page.strip() and row["query"] not in page for page in pages)
        assert gold == sorted(set(gold))
        assert all(0 <= index < len(pages) for index in gold)
        assert (not gold) == (row["category"] == "unanswerable")
        assert (len(gold) > 1) == (row["category"] == "multi_page")
        if len(gold) == 1:
            positions.update(gold)
    assert len(positions) >= 8


def test_shuffled_gold_includes_conflicts_denials_and_alternative_pathway():
    evidence = {
        row["id"]: [row["passages"][i] for i in row["relevant"]]
        for row in cases()
    }
    assert evidence["SYN-001-absent"] == []
    assert len(evidence["SYN-001-exception"]) == 1
    assert "dorsiflexion" in evidence["SYN-001-exception"][0]
    assert "stops above" in evidence["SYN-004-right"][0]
    assert "omitted" in evidence["SYN-004-attachment"][0]
    knee = evidence["SYN-003-threshold"]
    assert len(knee) == 2
    assert any("seven full weeks" in page for page in knee)
    assert any("nine completed weeks" in page for page in knee)
