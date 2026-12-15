import httpx
import pytest

from app.services.analysis.assessment import Selections
from evals import release_openai as release


def test_fixture_pin(tmp_path):
    release.verify(release.DATASET)
    (tmp_path / "different.pdf").write_bytes(b"changed")
    with pytest.raises(SystemExit, match="Unverified"):
        release.verify(tmp_path)


def test_over_budget_stops_before_post(monkeypatch):
    monkeypatch.setattr(httpx.Client, "post", lambda *a, **kw: pytest.fail("sent over budget"))
    budget = release.Budget()
    budget.reserve(release.LIMIT)
    with pytest.raises(SystemExit, match="spending"):
        release.ReleaseClient("unused", budget, None).generate(
            Selections, instructions="test", payload={}, verified_case=True)


def test_refuse_local_and_unverified():
    model = release.ReleaseClient("unused", release.Budget(), None)
    with pytest.raises(SystemExit, match="Unverified"):
        model.generate(Selections, instructions="test", payload={})
    with pytest.raises(SystemExit, match="Local generation"):
        model._post("/api/chat", {}, timeout=1, audit=None)


def test_masked_embedding_and_generation_no_retry(monkeypatch):
    marker = "DemoCanary785"
    calls = []

    def post(self, url, *, json, headers=None):
        assert marker not in str(json)
        calls.append(url)
        assert json["model"] == "gpt-6-luna"
        assert json["store"] is False
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx.Client, "post", post)
    monkeypatch.setenv("POLICYLENS_OPENAI_BASE_URL", release.BASE)
    budget = release.Budget()
    model = release.ReleaseClient("unused", budget, None)
    assert model.embed_model == "medcpt"
    with pytest.raises(SystemExit, match="generation failed"):
        model.generate(Selections, instructions="test", payload={"text": marker},
                       identifiers=[marker], verified_case=True)
    assert calls == [release.BASE + "/responses"]
    assert 0 < budget.reserved <= release.LIMIT


def test_ollama_embeddings_prohibited():
    with pytest.raises(SystemExit, match="Ollama embeddings prohibited"):
        release.ReleaseClient("unused", release.Budget(), None).embed(["synthetic"])
