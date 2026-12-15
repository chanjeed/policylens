"""Check that the walkthrough still opens the intended code and regression tests."""

import ast
from functools import lru_cache
from pathlib import Path
import re

from app.core.paths import ROOT


GUIDE = ROOT / "docs" / "backend"
LINK = re.compile(r'\[([^\]]+)\]\(([^\s)]+)(?:\s+"([^"]+)")?\)')


@lru_cache
def functions(path: Path) -> dict[str, int]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return {
        node.name: node.lineno for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def test_backend_guide_links():
    """Use the visible function name or the test name in the Markdown link title."""
    assert (GUIDE / "README.md").is_file()
    assert (GUIDE / "client-qa.md").is_file()
    errors = []
    for guide in sorted(GUIDE.glob("*.md")):
        for number, line in enumerate(guide.read_text(encoding="utf-8").splitlines(), 1):
            for label, href, title in LINK.findall(line):
                if "://" in href or href.startswith("#"):
                    continue
                location = f"{guide.name}:{number} [{label}]"
                relative, _, anchor = href.partition("#")
                target = (guide.parent / relative).resolve()
                if not target.is_file():
                    errors.append(f"{location} missing {relative}")
                    continue
                if target.suffix != ".py":
                    continue
                name = label.strip("`").removesuffix("()") if label.endswith("()`") else title
                if not name and not anchor and "tests" not in target.parts:
                    continue  # A whole-module reference.
                expected = functions(target).get(name)
                if not expected:
                    errors.append(f"{location} unknown function {name!r} in {relative}")
                elif anchor != f"L{expected}":
                    errors.append(f"{location} use {relative}#L{expected} for {name}")
    assert not errors, "\n" + "\n".join(errors)
