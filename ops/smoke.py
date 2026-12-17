"""Exercise the synthetic-only application on a loopback Compose endpoint."""

from __future__ import annotations

import argparse
import json
import os
import time
from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPCookieProcessor, ProxyHandler, Request, build_opener
from uuid import UUID, uuid4


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    def __init__(self, origin: str) -> None:
        url = urlsplit(origin)
        if (
            url.scheme not in {"http", "https"}
            or url.hostname not in {"127.0.0.1", "::1", "localhost"}
            or url.username or url.password or url.query or url.fragment or url.path not in {"", "/"}
        ):
            raise ValueError("Operation requires a loopback origin")
        self.origin = origin.rstrip("/")
        self.opener = build_opener(ProxyHandler({}), NoRedirect(), HTTPCookieProcessor(CookieJar()))

    def request(self, method: str, path: str, body: dict | None = None) -> tuple[int, bytes]:
        headers = {}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        request = Request(self.origin + path, data=data, headers=headers, method=method)
        with self.opener.open(request, timeout=10) as response:
            return response.status, response.read(8 * 1024 * 1024)

    def login_provider(self) -> None:
        self.api("POST", "/api/session", {"username": "provider"})

    def api(self, method: str, path: str, body: dict | None = None) -> dict:
        status, raw = self.request(method, path, body)
        if status not in {200, 201, 202}:
            raise RuntimeError(f"Unexpected HTTP status {status}")
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError("Expected a JSON object")
        return result


def api_client() -> Client:
    port = os.getenv("POLICYLENS_API_PORT", "8000")
    return Client(f"http://127.0.0.1:{port}")


def wait_for_health(client: Client, timeout: float = 90) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if client.api("GET", "/api/health").get("status") == "ok":
                return
        except (ConnectionError, URLError, ValueError, TimeoutError):
            pass
        time.sleep(1)
    raise TimeoutError("PolicyLens API did not become healthy")


def portal_payload(urgency: str, document: str | None = None) -> dict:
    identifier = uuid4().hex
    payload = {
        "external_id": f"OPS-{identifier}",
        "submission_id": f"OPS-{identifier}",
        "member_id": "SYN-OPS-001",
        "provider_id": "provider-demo",
        "service_code": "SYN-SVC-001",
        "plan_id": "DEMO-HEALTH",
        "policy_id": "SYN-001",
        "diagnosis_codes": ["M54.50"],
        "urgency": urgency,
    }
    if document is not None:
        payload["documents"] = [{"filename": "Synthetic-clinical-note.pdf", "content_base64": document}]
    return payload


def verify_intake(client: Client) -> None:
    client.login_provider()
    payload = portal_payload("expedited")
    first = client.api("POST", "/api/intakes/json", payload)
    second = client.api("POST", "/api/intakes/json", payload)
    case_id = str(UUID(first["id"]))
    if second["id"] != case_id or second["received_at"] != first["received_at"]:
        raise ValueError("Synthetic replay changed the case or receipt time")
    detail = client.api("GET", f"/api/cases/{case_id}")
    if detail["id"] != case_id or detail["urgency"] != "expedited" or not detail.get("due_at"):
        raise ValueError("Case review projection does not match intake")
    print("Synthetic intake, replay, case access and deadline: PASS")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend", action="store_true", help="Check the workbench and API proxy")
    parser.add_argument("--intake", action="store_true", help="Submit a synthetic replay on an isolated stack")
    args = parser.parse_args()
    client = api_client()
    wait_for_health(client)
    print("API and database health: PASS")
    if args.frontend:
        front = Client(f"http://127.0.0.1:{os.getenv('POLICYLENS_UI_PORT', '3000')}")
        wait_for_health(front)
        status, page = front.request("GET", "/")
        if status != 200 or b"PolicyLens" not in page:
            raise ValueError("Review workbench is unavailable")
        print("Review workbench and API proxy: PASS")
    if args.intake:
        verify_intake(client)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (HTTPError, URLError, ValueError, TimeoutError, KeyError, RuntimeError) as error:
        message = f"HTTP {error.code}" if isinstance(error, HTTPError) else type(error).__name__
        raise SystemExit(f"Smoke verification failed: {message}") from None
