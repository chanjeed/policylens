"""Case workflow operations."""

from .analysis_jobs import requeue_job, retry_analysis
from .documents import add_document
from .duplicates import reconcile_fax, resolve_duplicate

__all__ = [
    "add_document", "correct_intake", "decide", "intake_fax", "intake_json",
    "reconcile_fax", "requeue_job", "resolve_duplicate", "retry_analysis",
]


def __getattr__(name: str):
    """Load legacy commands on demand so workflows can import case services first."""
    if name == "decide":
        from app.workflows.case_decision import decide

        return decide
    if name in {"correct_intake", "intake_fax", "intake_json"}:
        from app.workflows import case_intake

        return getattr(case_intake, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
