"""Private JSON pipe for a confirmed review batch."""
from contextlib import redirect_stdout
import json
import sys


def main():
    request = json.load(sys.stdin)
    # Keep library notices out of the response.
    with redirect_stdout(sys.stderr):
        try:
            from evals.run_deepeval import evaluate, metrics

            result = evaluate(request["rows"], metrics(request["judge"]))
        except Exception as exc:
            # Provider messages and tracebacks can contain case data and credentials.
            status = getattr(exc, "status_code", None)
            suffix = f" HTTP {status}" if isinstance(status, int) else ""
            result = {"error": type(exc).__name__ + suffix}
            if result["error"] == "APITimeoutError":
                cause = type(exc.__cause__).__name__
                if cause in {"ReadTimeout", "WriteTimeout", "ConnectTimeout", "PoolTimeout"}:
                    result["phase"] = cause
                elapsed = getattr(exc, "judge_elapsed_ms", None)
                if isinstance(elapsed, int):
                    result["elapsed_ms"] = elapsed
    json.dump(result, sys.stdout, allow_nan=False)


if __name__ == "__main__":
    main()
