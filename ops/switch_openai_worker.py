"""Switch the existing local demo worker from the shell holding OPENAI_API_KEY."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
OLD = "policylens-work-5853296-worker-1"
PROJECT = "policylens-openai-demo-v2"
COMPOSE = ["docker", "compose", "-p", PROJECT, "-f", "-", "-f", "ops/openai-demo.compose.yaml"]


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def main():
    check = sys.argv[1:] == ["--check"]
    if not check and (sys.argv[1:] or not os.getenv("OPENAI_API_KEY", "").strip()):
        sys.exit("Run without arguments from the shell with OPENAI_API_KEY set.")
    os.chdir(ROOT)
    previous = json.loads(docker("inspect", "--format", "{{json .Config}}", OLD))
    if previous["WorkingDir"] != "/workspace/phase4/backend":
        sys.exit("Unexpected worker layout. Check the running stack.")
    settings = dict(item.split("=", 1) for item in previous["Env"] if item.startswith("POLICYLENS_"))
    if not settings.get("POLICYLENS_DATABASE_URL"):
        sys.exit("Missing worker database configuration.")
    settings["POLICYLENS_DATASET_ROOT"] = "/workspace/phase4/dataset"
    env = {**os.environ, **settings}
    config = json.dumps({
        "services": {"worker": {
            "image": previous["Image"], "command": ["python", "-B", "-m", "app.worker"],
            "init": True, "environment": list(settings), "networks": ["internal", "tracing"],
            "volumes": [
                f"{ROOT}/backend/app:/workspace/phase4/backend/app:ro",
                f"{ROOT}/dataset/synthetic_policies:/workspace/phase4/dataset/synthetic_policies:ro",
            ],
        }},
        "networks": {name: {"external": True, "name": "policylens-work-5853296_" + name}
                     for name in ("internal", "tracing")},
    })

    def compose(*args):
        subprocess.run(COMPOSE + list(args), input=config, text=True, env=env, check=True)

    compose("config", "--quiet")
    if check:
        compose("run", "--rm", "--no-deps", "--pull", "never", "-T", "worker",
                "python", "-B", "-c",
                "from app import worker; from app.libs.ai.model_client import openai_demo_enabled, _api_key; "
                "from app.libs.ai.provenance import _catalog; "
                "assert openai_demo_enabled() and _api_key() and len(_catalog()) == 20")
        print("Compose configuration valid. No worker changes.")
        return
    if docker("ps", "-aq", "--filter", "label=com.docker.compose.project=" + PROJECT):
        sys.exit("Demo container already exists. Check its status before switching.")
    if docker("inspect", "--format", "{{.State.Running}}", OLD) != "true":
        sys.exit("Original worker is not running.")
    try:
        docker("stop", "--time", "120", OLD)
        compose("up", "-d", "--pull", "never", "--no-build", "worker")
        time.sleep(3)
        compose("exec", "-T", "worker", "python", "-B", "-c",
                "from app.libs.ai.model_client import openai_demo_enabled, _api_key; "
                "from app.libs.ai.provenance import _catalog; "
                "assert openai_demo_enabled() and _api_key() and len(_catalog()) == 20")
    except BaseException:
        try:
            compose("stop", "worker")
        finally:
            docker("start", OLD)
        raise
    print("OpenAI demo worker ready. No paid inference requested by this check.")


if __name__ == "__main__":
    main()
