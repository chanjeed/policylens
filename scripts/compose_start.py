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
    if action == "restart":
        subprocess.run([*args, "build"], env=env, check=True)
        args.append("RECREATE=--force-recreate")
    if key:
        env["OPENAI_API_KEY"] = key.decode("ascii")
        files = env.get("COMPOSE_FILE") or "compose.yaml"
        args.append(f"COMPOSE_FILE={files}:ops/openai-demo.compose.yaml:ops/openai-copilot.compose.yaml")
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
