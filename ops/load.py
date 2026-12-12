"""Measure a bounded synthetic intake workload on an isolated loopback stack."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from threading import local
from urllib.error import HTTPError, URLError

from smoke import api_client, portal_payload, wait_for_health

sessions = local()


def submit(sequence: int) -> tuple[bool, float, str | None]:
    started = time.perf_counter()
    try:
        if not hasattr(sessions, "client"):
            client = api_client()
            client.api("POST", "/api/session", {"account": "provider"})
            sessions.client = client
        started = time.perf_counter()
        received = sessions.client.api(
            "POST", "/api/intakes/json",
            portal_payload("expedited" if sequence % 4 == 0 else "standard"),
        )
        success = bool(received.get("id") and received.get("due_at"))
        return success, time.perf_counter() - started, None if success else "response_shape"
    except (URLError, ValueError, TimeoutError) as error:
        code = str(error.code) if isinstance(error, HTTPError) else type(error).__name__
        return False, time.perf_counter() - started, code


def measure(requests: int, concurrency: int) -> dict:
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        rows = list(pool.map(submit, range(requests)))
    elapsed = time.perf_counter() - started
    latencies = sorted(seconds for success, seconds, _ in rows if success)
    errors = sorted(error for success, _, error in rows if not success and error is not None)
    return {
        "scope": "synthetic portal receipts without attachments",
        "requested": requests,
        "concurrency": concurrency,
        "received": len(latencies),
        "errors": errors,
        "elapsed_seconds": round(elapsed, 3),
        "successful_receipts_per_second": round(len(latencies) / max(elapsed, 0.001), 3),
        "receipt_p95_seconds": round(latencies[math.ceil(len(latencies) * 0.95) - 1], 3) if latencies else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-isolated-project", action="store_true", required=True)
    parser.add_argument("--requests", type=int, default=12)
    parser.add_argument("--concurrency", type=int, default=2)
    args = parser.parse_args()
    if not re.fullmatch(r"policylens-load-[a-z0-9][a-z0-9-]*", os.getenv("COMPOSE_PROJECT_NAME", "")):
        parser.error("Set COMPOSE_PROJECT_NAME to a dedicated policylens-load-* project")
    if not 1 <= args.concurrency <= 8 or not args.concurrency <= args.requests <= 40:
        parser.error("Use 1–8 workers and up to 40 requests")
    wait_for_health(api_client())
    result = measure(args.requests, args.concurrency)
    print(json.dumps(result, indent=2))
    return int(result["received"] != result["requested"])


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        raise SystemExit(f"Load measurement failed: {type(error).__name__}") from None
