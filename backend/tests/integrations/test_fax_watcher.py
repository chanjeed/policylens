"""Folder intake through the real demo session and multipart FAX endpoints."""

from http.client import HTTPMessage
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from urllib.error import URLError
from urllib.request import HTTPHandler
from urllib.response import addinfourl

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import select

from app.database.models import Audit, Case, Document, Job, Submission
from app.main import app


@pytest.fixture
def pdf():
    stream = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=400)
    writer.write(stream)
    return stream.getvalue()


@pytest.fixture
def watch(tmp_path, sessions, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3]))
    from scripts import fax_watcher

    (tmp_path / "incoming").mkdir()
    monkeypatch.setattr(fax_watcher, "time", SimpleNamespace(sleep=lambda seconds: None))
    monkeypatch.delenv("POLICYLENS_SECURE_COOKIE", raising=False)
    with TestClient(app) as client:
        def dispatch(handler, request):
            # Only replace the socket transport. The watcher must manage its own cookies.
            client.cookies.clear()
            reply = client.request(
                request.get_method(), request.full_url,
                headers=dict(request.header_items()), content=request.data,
            )
            headers = HTTPMessage()
            for name, value in reply.headers.multi_items():
                headers[name] = value
            response = addinfourl(BytesIO(reply.content), headers, request.full_url, reply.status_code)
            response.msg = reply.reason_phrase
            return response

        monkeypatch.setattr(HTTPHandler, "http_open", dispatch)
        yield lambda: fax_watcher.run_once(tmp_path, "http://127.0.0.1:8000", "provider-other")


def test_fax_registration_and_restart_after_commit(watch, tmp_path, pdf, sessions):
    incoming = tmp_path / "incoming" / "synthetic.PDF"
    incoming.write_bytes(pdf)
    assert watch() == 0
    assert not incoming.exists()
    assert [p.read_bytes() for p in (tmp_path / "processed").iterdir()] == [pdf]

    # Simulate a restart after the API accepted a fax but before it was archived.
    pending = tmp_path / "processing" / "pending.pdf"
    pending.write_bytes(pdf)
    assert watch() == 0
    assert not pending.exists()
    assert [p.read_bytes() for p in (tmp_path / "processed").iterdir()] == [pdf, pdf]
    with sessions() as db:
        case = db.scalars(select(Case)).one()
        assert case.provider_id == "provider-other"
        assert db.execute(select(Submission.case_id, Submission.channel)).one() == (case.id, "fax")
        assert db.execute(select(Document.filename, Document.data)).one() == ("fax.pdf", pdf)
        assert db.execute(select(Job.case_id, Job.status)).one() == (case.id, "queued")


def test_bad_fax_isolated_without_blocking_valid_files(watch, tmp_path, pdf, sessions):
    incoming = tmp_path / "incoming"
    (incoming / "bad.pdf").write_bytes(b"invalid")
    (incoming / "valid.pdf").write_bytes(pdf)
    (incoming / ".partial.pdf").write_bytes(pdf)
    (incoming / "note.txt").write_bytes(b"ignore")
    assert watch() == 1
    assert sorted(p.name for p in incoming.iterdir()) == [".partial.pdf", "note.txt"]
    assert [p.read_bytes() for p in (tmp_path / "error").iterdir()] == [b"invalid"]
    assert [p.read_bytes() for p in (tmp_path / "processed").iterdir()] == [pdf]
    with sessions() as db:
        assert db.scalars(select(Document.data)).all() == [pdf]


def test_changing_fax_waits_for_next_scan(watch, tmp_path, pdf, sessions, monkeypatch):
    from scripts import fax_watcher

    incoming = tmp_path / "incoming" / "writing.pdf"
    incoming.write_bytes(pdf[:12])
    with monkeypatch.context() as patch:
        patch.setattr(fax_watcher.time, "sleep", lambda seconds: incoming.write_bytes(pdf))
        assert watch() == 0
    assert incoming.read_bytes() == pdf
    with sessions() as db:
        assert db.scalar(select(Case)) is None
    assert watch() == 0
    assert [p.read_bytes() for p in (tmp_path / "processed").iterdir()] == [pdf]


def test_denied_login_is_not_retried(watch, tmp_path, pdf, sessions, monkeypatch):
    monkeypatch.setenv("POLICYLENS_DEMO_ACCOUNTS", "0")
    (tmp_path / "incoming" / "scan.pdf").write_bytes(pdf)
    assert watch() == 1
    assert [p.read_bytes() for p in (tmp_path / "error").iterdir()] == [pdf]
    with sessions() as db:
        assert db.execute(select(Audit.action, Audit.outcome)).one() == ("login", "denied")
        assert db.scalar(select(Case)) is None


@pytest.mark.parametrize("failures", [1, 4])
def test_fax_retries_transient_upload_failures(watch, tmp_path, pdf, sessions, monkeypatch, failures):
    dispatch = HTTPHandler.http_open
    attempts = 0

    def flaky_upload(handler, request):
        nonlocal attempts
        if request.selector == "/api/intakes/fax":
            attempts += 1
            if attempts <= failures:
                raise URLError("temporarily offline")
        return dispatch(handler, request)

    monkeypatch.setattr(HTTPHandler, "http_open", flaky_upload)
    (tmp_path / "incoming" / "scan.pdf").write_bytes(pdf)
    exhausted = failures == 4
    assert watch() == (1 if exhausted else 0)
    assert attempts == (4 if exhausted else 2)
    destination = tmp_path / ("error" if exhausted else "processed")
    assert [p.read_bytes() for p in destination.iterdir()] == [pdf]
    assert not any((tmp_path / "processing").iterdir())
    with sessions() as db:
        assert db.scalars(select(Document.data)).all() == ([] if exhausted else [pdf])
