"""Compatibility import for callers predating app.workflows.case_decision."""

from app.workflows.case_decision import decide

__all__ = ["decide"]
