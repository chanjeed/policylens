"""Edit manifest.json, run python3 scripts/app_version.py --sync, then commit all three files.

Run without arguments to check that both packages match the application version.
"""

import argparse
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def validate(version):
    if not isinstance(version, str) or not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version):
        raise ValueError("Expected a numeric MAJOR.MINOR.PATCH version")
    return version


def current():
    return validate(json.loads((ROOT / "manifest.json").read_text())["version"])


def sync(version, write=False):
    validate(version)
    manifest = ROOT / "manifest.json"
    app = json.loads(manifest.read_text())

    packages = {
        "frontend/package.json": r'^  "version"\s*:\s*"([^"]+)"',
        "backend/pyproject.toml": r'(?s)\A\s*\[project\][^\[]*?\nversion\s*=\s*"([^"]+)"',
    }
    updates = {}
    for filename, pattern in packages.items():
        path = ROOT / filename
        source = path.read_text()
        match = re.search(pattern, source, re.MULTILINE)
        if not match:
            raise ValueError(f"Cannot locate package version in {filename}")
        if match[1] != version:
            updates[path] = source[:match.start(1)] + version + source[match.end(1):]
            print(f"{filename}: {match[1]} -> {version}")

    if app["version"] != version:
        app["version"] = version
        updates[manifest] = json.dumps(app, indent=2) + "\n"
    if updates and not write:
        raise ValueError("Package versions differ. Run python3 scripts/app_version.py --sync")
    for path, source in updates.items():
        path.write_text(source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sync", action="store_true", help="Update package versions")
    args = parser.parse_args()
    try:
        version = current()
        sync(version, args.sync)
        print(f"PolicyLens {version}")
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
