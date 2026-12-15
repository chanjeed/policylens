"""Simulate FAX arrivals by copying synthetic PDFs to a watched folder."""

import argparse
import math
import os
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile
import time
from uuid import uuid4


DEFAULT_SOURCE = Path(__file__).resolve().parents[1] / "dataset/fax_packets/packets"


def deliver(packet: Path, incoming: Path) -> Path:
    destination = incoming / f"{uuid4().hex}.pdf"
    with packet.open("rb") as source, NamedTemporaryFile(dir=incoming, suffix=".part") as staged:
        shutil.copyfileobj(source, staged)
        staged.flush()
        # Publish the complete copy atomically without overwriting an existing arrival.
        os.link(staged.name, destination)
    return destination


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Directory containing incoming/")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE,
                        help="Directory of PDFs, replayed in filename order and repeated as needed")
    parser.add_argument("--count", type=int, default=1, help="Number of arrivals (default 1)")
    parser.add_argument("--interval", type=float, default=30,
                        help="Seconds between arrivals (default 30, use 0 for a batch)")
    args = parser.parse_args(argv)
    if args.count < 1:
        parser.error("--count must be positive")
    if not math.isfinite(args.interval) or args.interval < 0:
        parser.error("--interval must be finite and non-negative")

    incoming = args.root / "incoming"
    if incoming.is_symlink() or incoming.resolve() == args.source.resolve():
        parser.error("incoming/ must be a separate directory, not a symlink or the source")
    try:
        packets = sorted(p for p in args.source.iterdir()
                         if p.suffix.lower() == ".pdf" and not p.is_symlink() and p.is_file())
        if not packets:
            parser.error("No regular PDF files in --source")
        incoming.mkdir(parents=True, exist_ok=True)
        for index in range(args.count):
            if index and args.interval:
                time.sleep(args.interval)
            arrival = deliver(packets[index % len(packets)], incoming)
            print(arrival.name, flush=True)
    except OSError as exc:
        parser.exit(1, f"FAX simulation failed: {exc.strerror}\n")


if __name__ == "__main__":
    main()
