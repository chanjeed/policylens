"""Sample one local PolicyLens Ollama container from the host."""

import argparse
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from app.observability.telemetry import span


def _container(value: str) -> str:
    if not re.fullmatch(r"policylens(?:-[a-z0-9][a-z0-9_-]*)?-ollama-1", value):
        raise ValueError("Expected a PolicyLens Ollama container name")
    return value


def _memory_bytes(value: str) -> int:
    match = re.fullmatch(r"([0-9]{1,19}(?:\.[0-9]+)?)\s*(?:([KMGTPE])(i?))?B", value.strip(), re.I)
    if not match:
        raise ValueError("Invalid memory usage")
    number, prefix, binary = match.groups()
    base = 1024 if binary else 1000
    power = "KMGTPE".index(prefix.upper()) + 1 if prefix else 0
    size = round(Decimal(number) * base**power)
    if size >= 2**63:
        raise ValueError("Invalid memory size")
    return size


def _percent(value: str, maximum: float) -> float:
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?%", value):
        raise ValueError("Invalid percentage")
    number = float(value[:-1])
    if number > maximum:
        raise ValueError("Out-of-range percentage")
    return number


def parse_stats(raw: str) -> dict[str, float | int]:
    row = json.loads(raw)
    if not isinstance(row, dict) or not all(
        isinstance(row.get(key), str) for key in ("CPUPerc", "MemUsage", "MemPerc")
    ):
        raise ValueError("Invalid Docker stats")
    used, limit = row["MemUsage"].split("/")
    memory_limit = _memory_bytes(limit)
    if not memory_limit:
        raise ValueError("No running container stats")
    return {
        "cpu_percent": _percent(row["CPUPerc"], 2**63 - 1),
        "memory_bytes": _memory_bytes(used),
        "memory_limit_bytes": memory_limit,
        "memory_percent": _percent(row["MemPerc"], 100),
    }


def collect_stats(container: str) -> dict[str, float | int]:
    # Explicit --host overrides the selected context, including SSH contexts.
    socket = Path.home() / ".docker/run/docker.sock"
    if not socket.is_socket():
        socket = Path("/var/run/docker.sock")
    result = subprocess.run(
        ["docker", "--host", f"unix://{socket}", "stats", "--no-stream",
         "--format", "{{json .}}", _container(container)],
        env={"PATH": os.environ.get("PATH", os.defpath)},
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=10, check=True,
    )
    return parse_stats(result.stdout)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True, type=_container)
    parser.add_argument("--interval", type=float, default=5, help="Seconds between samples")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args(argv)
    if not 1 <= args.interval <= 86400:
        parser.error("--interval must be between 1 and 86400 seconds")

    os.environ["POLICYLENS_TRACE_ROLE"] = "monitor"
    try:
        while True:
            started = time.monotonic()
            try:
                stats = collect_stats(args.container)
            except (ValueError, OSError, subprocess.SubprocessError):
                print("Cannot sample Ollama. Check local Docker and container status.", file=sys.stderr)
                if args.once:
                    return 1
            else:
                with span("ollama.resources", **stats):
                    print(json.dumps(stats), flush=True)
                if args.once:
                    return 0
            time.sleep(max(0, args.interval - (time.monotonic() - started)))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
