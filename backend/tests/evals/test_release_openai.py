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
        release.ReleaseClient("unused", budget, None).embed(["synthetic"])


def test_refuse_local_and_unverified():
    model = release.ReleaseClient("unused", release.Budget(), None)
    with pytest.raises(SystemExit, match="Unverified"):
        model.generate(Selections, instructions="test", payload={})
    with pytest.raises(SystemExit, match="Local generation"):
        model._post("/api/chat", {}, timeout=1, audit=None)


def test_masked_embedding_and_generation_no_retry(monkeypatch):
    marker = "DemoCanary785"
    calls = []

    def post(self, url, *, json, headers):
        assert marker not in str(json)
        calls.append(url)
        if url.endswith("/embeddings"):
            return httpx.Response(200, request=httpx.Request("POST", url), json={
                "model": release.EMBED, "data": [{"index": 0, "embedding": [0.1] * 1536}],
            })
        assert json["store"] is False
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx.Client, "post", post)
    monkeypatch.setenv("POLICYLENS_OPENAI_BASE_URL", release.BASE)
    budget = release.Budget()
    model = release.ReleaseClient("unused", budget, None)
    assert len(model.embed([marker], identifiers=[marker])[0]) == 1536
    with pytest.raises(SystemExit, match="generation failed"):
        model.generate(Selections, instructions="test", payload={"text": marker},
                       identifiers=[marker], verified_case=True)
    assert calls == [release.BASE + "/embeddings", release.BASE + "/responses"]
    assert 0 < budget.reserved <= release.LIMIT


def test_embedding_error_stops(monkeypatch):
    def fail(*args, **kwargs):
        raise httpx.ReadTimeout("offline")

    monkeypatch.setattr(httpx.Client, "post", fail)
    with pytest.raises(SystemExit, match="embedding failed"):
        release.ReleaseClient("unused", release.Budget(), None).embed(["synthetic"])
