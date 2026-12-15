"""Per-request progress callbacks never receive tool arguments or outputs."""
from contextvars import ContextVar

listener = ContextVar("copilot_progress", default=None)
stopped = ContextVar("copilot_stopped", default=None)


def report(stage):
    callback = listener.get()
    if callback:
        callback(stage)
