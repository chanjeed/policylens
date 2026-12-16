"""Record the checked-out application sources and the two release image IDs."""

import ast
import hashlib
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCES = ("manifest.json", "compose.yaml", "backend", "frontend", "scripts",
           "docs/backend", "dataset/synthetic_policies", "ops", ".dockerignore",
           ".github/workflows/release.yml")


def migration_head(paths):
    revisions = set()
    parents = set()
    for path in paths:
        fields = {}
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                target = node.targets[0] if isinstance(node, ast.Assign) else node.target
                if isinstance(target, ast.Name) and target.id in ("revision", "down_revision"):
                    fields[target.id] = ast.literal_eval(node.value)
        revisions.add(fields["revision"])
        parent = fields["down_revision"]
        if parent is not None:
            parents.update([parent] if isinstance(parent, str) else parent)
    heads = revisions - parents
    if len(heads) != 1 or parents - revisions:
        raise ValueError("Expected one Alembic head with all parents present")
    return heads.pop()


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def generate(root, directory):
    ids = (directory / "image-ids.txt").read_text().splitlines()
    if len(ids) != 2 or not all(re.fullmatch(r"sha256:[0-9a-f]{64}", i) for i in ids):
        raise ValueError("Expected API and frontend SHA-256 image IDs in that order")
    app = json.loads((root / "manifest.json").read_text())
    names = subprocess.check_output(
        ["git", "ls-files", "-z", "--", *SOURCES], cwd=root
    ).decode().split("\0")
    files = {}
    migrations = []
    for name in filter(None, names):
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Expected a regular source file: {name}")
        files[name] = sha256(path)
        if path.match("backend/alembic/versions/*.py") and path.name != "__init__.py":
            migrations.append(path)
    if "manifest.json" not in files:
        raise ValueError("Commit manifest.json before releasing")
    result = {
        "name": app["name"],
        "version": app["version"],
        "git_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True
        ).strip(),
        "build_timestamp": datetime.now(timezone.utc).isoformat(),
        "backend": {"sha256": ids[0][7:]},
        "frontend": {"sha256": ids[1][7:]},
        "database": {"revision": migration_head(migrations)},
        "files": files,
    }
    (directory / "release-manifest.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    generate(ROOT, ROOT / ".artifacts/release")
