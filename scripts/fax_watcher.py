"""Register synthetic fax PDFs from a local folder with the PolicyLens demo API."""

import argparse
import fcntl
import json
import os
import re
import stat
import sys
import time
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4


MAX_DOCUMENT_BYTES = 40 * 1024 * 1024  # app.services.documents.validation
POLL_SECONDS = 5


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _submit(api_url: str, provider_id: str, data: bytes) -> str:
    """Return an empty string on acceptance, otherwise a safe diagnostic."""
    if not data.startswith(b"%PDF-") or len(data) > MAX_DOCUMENT_BYTES:
        return "invalid_or_oversized_pdf"

    boundary = uuid4().hex
    body = b"".join((
        f'--{boundary}\r\nContent-Disposition: form-data; name="provider_id"\r\n\r\n{provider_id}\r\n'
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="fax.pdf"\r\n'
        'Content-Type: application/pdf\r\n\r\n'.encode(),
        data,
        f"\r\n--{boundary}--\r\n".encode(),
    ))
    for delay in (0, 1, 2, 4):
        if delay:
            time.sleep(delay)
        client = build_opener(ProxyHandler({}), NoRedirect(), HTTPCookieProcessor())
        login = Request(
            api_url + "/api/session",
            json.dumps({"username": "intake"}).encode(),
            {"Content-Type": "application/json"},
        )
        upload = Request(api_url + "/api/intakes/fax", body, {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        })
        try:
            with client.open(login, timeout=10) as response:
                if response.status != 200:
                    return "unexpected_login_status"
            with client.open(upload, timeout=60) as response:
                if response.status != 202:
                    return "unexpected_intake_status"
                receipt = json.loads(response.read(1024 * 1024))
                if not isinstance(receipt, dict) or not isinstance(receipt.get("id"), str) or not receipt["id"]:
                    return "invalid_receipt"
                return ""
        except HTTPError as exc:
            exc.close()
            reason = f"http_{exc.code}"
            if exc.code not in (408, 429) and not 500 <= exc.code < 600:
                return reason
        except (OSError, HTTPException):
            reason = "api_unavailable"
        except ValueError:
            return "invalid_receipt"
    return reason


def _snapshot(path: Path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISREG(info.st_mode):
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
    return None


def _move(path: Path, folder: Path) -> Path:
    # Only the watcher holding the root lock writes to the three destination folders.
    destination = folder / path.name
    while os.path.lexists(destination):
        destination = folder / f"{uuid4().hex}.pdf"
    return path.rename(destination)


def _process_batch(root: Path, api_url: str, provider_id: str, settle_seconds: float) -> int:
    pending = {}
    for folder in (root / "processing", root / "incoming"):
        for path in sorted(folder.iterdir()):
            if path.suffix.lower() == ".pdf" and not path.name.startswith("."):
                snapshot = _snapshot(path)
                if snapshot is not None:
                    pending[path] = snapshot
    if pending:
        time.sleep(settle_seconds)

    failed = False
    for path, snapshot in pending.items():
        try:
            if _snapshot(path) != snapshot:
                continue
            if path.parent == root / "incoming":
                path = _move(path, root / "processing")
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as pdf:
                data = pdf.read(MAX_DOCUMENT_BYTES + 1)
            if _snapshot(path) != snapshot:
                continue
            # Resuming after a crash is safe because the API deduplicates by provider and PDF.
            reason = _submit(api_url, provider_id, data)
            if _snapshot(path) != snapshot:
                continue
            _move(path, root / ("error" if reason else "processed"))
            if reason:
                failed = True
                print(f"FAX moved to error ({reason})", file=sys.stderr, flush=True)
            else:
                print("FAX accepted", flush=True)
        except OSError as exc:
            failed = True
            print(f"FAX file operation failed (errno {exc.errno}), retry on next scan", file=sys.stderr)
    return int(failed)


def run_once(root: Path, api_url: str, provider_id: str, *, settle_seconds: float = 1.0) -> int:
    api_url = api_url.rstrip("/")
    local = re.fullmatch(r"https?://(?:127\.0\.0\.1|localhost|\[::1\])(?::([0-9]{1,5}))?", api_url)
    if not local and api_url not in ("http://api:8000", "https://api:8000"):
        raise ValueError("FAX_API_URL must point to loopback or api:8000")
    if local and local[1] and not 1 <= int(local[1]) <= 65535:
        raise ValueError("Invalid FAX_API_URL port")
    if not provider_id.strip() or len(provider_id) > 128 or not provider_id.isprintable():
        raise ValueError("Invalid FAX_PROVIDER_ID")
    for folder in ("incoming", "processing", "processed", "error"):
        path = root / folder
        path.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            raise ValueError("FAX folders cannot be symlinks")
    flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(root / ".watcher.lock", flags, 0o600), "wb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return _process_batch(root, api_url, provider_id, settle_seconds)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(".artifacts/fax"))
    parser.add_argument("--once", action="store_true", help="Scan once and exit")
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error("Run the fax watcher as a non-root user with access to the inbox.")
    api_url = os.getenv("FAX_API_URL", "http://127.0.0.1:8000")
    provider_id = os.getenv("FAX_PROVIDER_ID", "provider-demo")
    while True:
        try:
            status = run_once(args.root, api_url, provider_id)
        except ValueError as exc:
            parser.error(str(exc))
        except BlockingIOError:
            parser.error("Another watcher is scanning this folder")
        except OSError as exc:
            print(f"FAX folder unavailable (errno {exc.errno})", file=sys.stderr)
            status = 1
        if args.once:
            return status
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    sys.exit(main())
