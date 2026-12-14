"""Stable filesystem roots shared by database and dataset defaults."""

from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[2]
ROOT = BACKEND_ROOT.parent
