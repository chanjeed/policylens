"""Check both entry points before the application has populated the import cache."""

import subprocess
import sys

import pytest

from app.core.paths import BACKEND_ROOT


@pytest.mark.parametrize("first", ["app.workflows.copilot", "app.agents.copilot.agent"])
def test_copilot_import_order(first):
    # conftest imports the API, so only a fresh interpreter exercises module initialization.
    subprocess.run(
        [sys.executable, "-B", "-c", f"""
import {first}
from app.agents.copilot.agent import retrieve, run
from app.workflows import copilot

assert run is copilot.run
assert retrieve is copilot.retrieve
"""],
        cwd=BACKEND_ROOT,
        check=True,
    )
