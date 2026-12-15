"""Compatibility imports for callers predating app.workflows.case_intake."""

from app.workflows.case_intake import correct_intake, intake_fax, intake_json

__all__ = ["correct_intake", "intake_fax", "intake_json"]
