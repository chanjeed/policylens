"""Select inference before changing the running Compose services."""

import getpass
import os
import subprocess
import sys

from demo_stack import credential


def main(action, make):
    key = credential() if os.getenv("OPENAI_API_KEY") or sys.stdin.isatty() else None
    env = os.environ.copy()
    env.pop("OPENAI_API_KEY", None)
    args = [make, "--no-print-directory"]
    if key:
        files = (env.get("COMPOSE_FILE") or "compose.yaml").split(":")
        for overlay in ("ops/openai-demo.compose.yaml", "ops/openai-copilot.compose.yaml",
                        "ops/deepeval.compose.yaml"):
            if overlay not in files:
                files.append(overlay)
        args.append("COMPOSE_FILE=" + ":".join(files))
    if action == "restart":
        subprocess.run([*args, "build"], env=env, check=True)
        args.append("RECREATE=--force-recreate")
    elif key:
        # Existing installations may have a retrieval-only API image.
        subprocess.run([*args, "_build-api"], env=env, check=True)
    if key:
        env = {**env, "OPENAI_API_KEY": key.decode("ascii")}
    os.execvpe(make, [*args, "_compose-start"], env)


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        sys.exit("Cancelled. Use an interactive terminal for hidden key entry.")
    except ValueError as error:
        sys.exit(str(error))
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
