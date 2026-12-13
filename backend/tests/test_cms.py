"""Check the optional, local Medicare source set without downloading any files."""

from datetime import date
from pathlib import Path

from pypdf import PdfReader
import pytest

from app.cms import DOCUMENTS, cms_policies


def test_missing_unknown_and_changed_files_are_not_seeded(tmp_path, caplog):
    assert list(cms_policies(tmp_path)) == []
    directory = tmp_path / "lcd_pdf"
    directory.mkdir()
    (directory / "unknown.pdf").write_bytes(b"unrecognized")
    (directory / DOCUMENTS[0].filename).write_bytes(b"changed")
    assert list(cms_policies(tmp_path)) == []
    assert "Skipping changed LCD edition" in caplog.text


def test_local_editions_match_source_and_criteria_pages():
    root = Path(__file__).resolve().parents[2] / "dataset"
    installed = {doc.filename for doc in DOCUMENTS if (root / "lcd_pdf" / doc.filename).is_file()}
    if not installed:
        pytest.skip("The optional Medicare PDF collection is absent")

    sources = list(cms_policies(root))
    assert {path.name for path, _ in sources} == installed
    for path, policy in sources:
        reader = PdfReader(path)
        header = " ".join(" ".join(page.extract_text().split()) for page in reader.pages[:4])
        policy_id = policy["policy_id"]
        assert policy["source"] == "cms"
        assert policy["plan_id"] == "MEDICARE"
        assert policy["service_codes"] == [f"LCD-{policy_id}"]
        assert f"lcdid={policy_id[1:]}&ver={policy['version']}" in header
        effective = date.fromisoformat(policy["effective_date"])
        assert f"Revision Effective Date For services performed on or after {effective:%m/%d/%Y}" in header
        assert len(policy["criteria"]) >= 2
        for rule in policy["criteria"]:
            assert 1 <= rule["page"] <= len(reader.pages)
            assert reader.pages[rule["page"] - 1].extract_text().strip()
