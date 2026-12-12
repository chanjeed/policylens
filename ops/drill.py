"""Record a controlled worker outage and recovery in an isolated synthetic stack."""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import time
from pathlib import Path
from uuid import UUID

from smoke import api_client, portal_payload, wait_for_health

FIXTURE = Path("dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-A.pdf")


def compose(*args: str) -> str:
    completed = subprocess.run(
        ["docker", "compose", *args], check=True, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60,
    )
    return completed.stdout.strip()


def query(statement: str) -> list[list[str]]:
    records = compose(
        "exec", "-T", "db", "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-F", "|",
        "-U", "policylens", "-d", "policylens", "-c", statement,
    )
    return [record.split("|") for record in records.splitlines()]


def sql_cases(case_ids: list[str]) -> str:
    # Each value is canonically regenerated from a returned UUID before use in the query.
    return ", ".join("'" + str(UUID(value)) + "'" for value in case_ids)


def states(case_ids: list[str]) -> dict[str, str]:
    return dict(query(
        "SELECT j.case_id, j.status FROM jobs j JOIN cases c ON c.id=j.case_id "
        "AND c.document_version=j.document_version "
        f"WHERE j.case_id IN ({sql_cases(case_ids)}) ORDER BY j.case_id",
    ))


def recover(case_ids: list[str], timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        actual = states(case_ids)
        if len(actual) == len(case_ids) and set(actual.values()) <= {"completed", "failed"}:
            if set(actual.values()) != {"completed"}:
                raise RuntimeError("Analysis failure remained after worker recovery")
            order = [record[0] for record in query(
                "SELECT case_id FROM audit_events WHERE action='analysis' AND outcome='completed' "
                f"AND case_id IN ({sql_cases(case_ids)}) ORDER BY created_at, id",
            )]
            if order != list(reversed(case_ids)):
                raise RuntimeError("The expedited case did not complete first")
            return {"current_jobs": actual, "completion_order": order}
        time.sleep(2)
    raise TimeoutError("Remaining synthetic cases did not recover before the observation deadline")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-isolated-project", action="store_true", required=True)
    parser.add_argument("--timeout", type=float, default=240)
    args = parser.parse_args()
    project = os.getenv("COMPOSE_PROJECT_NAME", "")
    if not re.fullmatch(r"policylens-drill-[a-z0-9][a-z0-9-]*", project):
        parser.error("Set COMPOSE_PROJECT_NAME to a dedicated policylens-drill-* project")
    if not 5 <= args.timeout <= 3600:
        parser.error("Timeout must be between 5 and 3600 seconds")
    if len(compose("ps", "--status", "running", "-q", "worker").splitlines()) != 1:
        raise RuntimeError("The drill requires a running single-worker isolated stack")

    client = api_client()
    wait_for_health(client)
    client.api("POST", "/api/session", {"account": "provider"})
    document = base64.b64encode(FIXTURE.read_bytes()).decode()
    started = time.monotonic()
    case_ids = []
    due_at = []
    compose("stop", "worker")
    try:
        for urgency in ("standard", "expedited"):
            case = client.api("POST", "/api/intakes/json", portal_payload(urgency, document))
            case_ids.append(str(UUID(case["id"])))
            due_at.append(case["due_at"])
        wait_for_health(client, timeout=10)
        while_stopped = states(case_ids)
        if list(while_stopped.values()) != ["queued", "queued"] or due_at[1] >= due_at[0]:
            raise RuntimeError("Queued intake or deadline ordering was not preserved")
    finally:
        compose("start", "worker")

    result = {
        "mode": "synthetic controlled worker outage",
        "intake_available_when_worker_stopped": True,
        "while_stopped": while_stopped,
        "after_restart": recover(case_ids, args.timeout),
        "follow_up": ["smoke", "AI quality gate", "PHI regression checks"],
    }
    result["elapsed_seconds"] = round(time.monotonic() - started, 3)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, subprocess.SubprocessError, RuntimeError, KeyError, ValueError) as error:
        raise SystemExit(f"Recovery drill failed: {type(error).__name__}") from None
