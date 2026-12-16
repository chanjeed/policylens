"""Guard the synthetic feedback catalog and its approval boundary."""

import json
from shutil import copyfile

import pytest

from app.cli.import_quality import import_report
from app.services import feedback_fixtures as catalog
from evals.run_quality import measure_run


def test_catalog_checks_pdf_and_policy_before_review(tmp_path, monkeypatch):
    root = catalog.DATA
    original = catalog.fixtures()[0]
    for name in ("policy_manifest.json", "evaluation/feedback_cases.json", original["attachment"]):
        target = tmp_path / name
        target.parent.mkdir(exist_ok=True, parents=True)
        copyfile(root / name, target)
    policy = next(p for p in json.loads((root / "policy_manifest.json").read_text())
                  if p["policy_id"] == original["policy_id"])
    policy_file = tmp_path / policy["path"]
    policy_file.parent.mkdir()
    copyfile(root / policy["path"], policy_file)
    monkeypatch.setattr(catalog, "DATA", tmp_path)
    path = tmp_path / "evaluation/feedback_cases.json"
    row = json.loads(path.read_text())[0]
    path.write_text(json.dumps([row]))
    assert catalog.fixtures()[0]["digest"] == original["digest"]
    policy_file.write_bytes(policy_file.read_bytes() + b"\n")
    assert catalog.fixtures()[0]["digest"] != original["digest"]
    for rows in ([row, row], [dict(row, attachment="../other.pdf")],
                 [dict(row, expected_recommendation="pend_for_review")]):
        path.write_text(json.dumps(rows))
        with pytest.raises(ValueError):
            catalog.fixtures()
    row["expected_criteria"][0]["citation"]["excerpt"] = "Not on the cited page"
    path.write_text(json.dumps([row]))
    with pytest.raises(ValueError):
        catalog.fixtures()


def test_feedback_import_requires_accepted_example(sessions):
    label = {k: v for k, v in catalog.fixtures()[0].items() if k != "digest"}
    run = measure_run([label], catalog.DATA, "bm25", lambda **kw: {"recommendation": "manual_review"},
                      dataset_name="feedback")
    with sessions.begin() as db:
        with pytest.raises(ValueError):
            import_report(db, {"runs": [run]})
