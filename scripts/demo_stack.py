"""Operate the existing local MedCPT demo without recreating its custom containers."""

import getpass
import json
import os
import subprocess
import sys
import time
import warnings


DB = "policylens-work-5853296-db-1"
OLLAMA = "policylens-work-5853296-ollama-1"
PHOENIX = "policylens-work-5853296-phoenix-1"
API = "policylens-medcpt-1215-api-reviewers"
FRONT = "policylens-medcpt-1215-frontend-reviewers"
WORKER = "policylens-medcpt-1215-worker"
STACK = (DB, OLLAMA, PHOENIX, API, FRONT, WORKER)
LOCAL = {name: name + "-ollama" for name in (API, FRONT, WORKER)}

# Only the symlink survives a container stop. The credential lives on tmpfs.
INSTALL = r"""
import os, sys, tempfile
from pathlib import Path
uid, gid = map(int, sys.argv[1:])
link = Path("/run/secrets/openai_api_key")
target = Path("/dev/shm/policylens-openai-key")
if not any(line.split()[1:3] == ["/dev/shm", "tmpfs"] for line in Path("/proc/mounts").read_text().splitlines()):
    sys.exit("Missing memory-backed /dev/shm")
if link.parent.is_symlink() or link.parent.resolve() != link.parent:
    sys.exit("Unexpected secrets directory")
link.parent.mkdir(mode=0o755, exist_ok=True)
if os.path.lexists(link):
    if not link.is_symlink() or os.readlink(link) != str(target):
        sys.exit("Existing credential is managed outside this command")
else:
    link.symlink_to(target)
key = sys.stdin.buffer.read()
if not key:
    sys.exit("Empty credential")
fd, tmp = tempfile.mkstemp(dir="/dev/shm")
try:
    with os.fdopen(fd, "wb") as out:
        out.write(key)
        out.flush()
        os.fchmod(fd, 0o400)
        os.fchown(fd, uid, gid)
    os.replace(tmp, target)
finally:
    if os.path.exists(tmp):
        os.unlink(tmp)
"""

PROBE = r"""
import os, sys
from pathlib import Path
provider = os.environ.get(sys.argv[1], "ollama")
if provider != "openai":
    print("local")
elif os.environ.get("POLICYLENS_OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/") != "https://api.openai.com/v1":
    print("custom-endpoint")
elif os.environ.get("OPENAI_API_KEY"):
    print("external")
else:
    path = Path("/run/secrets/openai_api_key")
    if path.is_symlink() and os.readlink(path) == "/dev/shm/policylens-openai-key":
        print("loaded" if path.is_file() and os.access(path, os.R_OK) else "missing")
    else:
        print("external" if os.path.lexists(path) else "missing")
"""


def docker(*args, data=None):
    result = subprocess.run(
        ["docker", *args], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"},
    )
    if result.returncode:
        # Never echo a command, its input or container output on failure.
        raise RuntimeError(f"Docker {args[0]} failed. Check Docker Desktop and the installed demo containers.")
    return result.stdout.decode().strip()


def credential():
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            key = getpass.getpass("OpenAI API key (paid), or Enter for local Ollama: ")
    if not key:
        return None
    if not key.isascii() or not key.isprintable() or " " in key:
        raise ValueError("Enter a nonempty API key without whitespace.")
    return key.encode("ascii")


def ensure_local(source, states):
    """Prepare the local variant before stopping the current services."""
    name = LOCAL[source]
    original = json.loads(docker("inspect", source))[0]
    label = "policylens.ollama-source"
    if name in states:
        if docker("inspect", "-f", '{{index .Config.Labels "' + label + '"}}', name) != original["Id"]:
            raise RuntimeError(f"Unexpected or outdated local container: {name}")
        return
    config = original["Config"]
    args = ["create", "--pull=never", "--name", name, "--label", f"{label}={original['Id']}",
            "--workdir", config["WorkingDir"], "--user", config["User"]]
    if original["HostConfig"].get("Init"):
        args.append("--init")
    cmd = config["Cmd"]
    if source == FRONT:
        args.extend(["--network", "container:" + LOCAL[API]])
    else:
        for network in original["NetworkSettings"]["Networks"]:
            if not network.endswith("_openai_demo"):
                args.extend(["--network", network])
        for mount in original["Mounts"]:
            if mount["Type"] != "bind" or mount["RW"] or not mount["Destination"].startswith("/opt/models/"):
                raise RuntimeError("Unexpected model mount. Check the installed demo.")
            args.extend(["--mount", f"type=bind,src={mount['Source']},dst={mount['Destination']},readonly"])
        if source == API:
            for port in (3000, 8000):
                args.extend(["--publish", f"127.0.0.1:{port}:{port}"])
        else:
            # The paid worker's shell entrypoint waits for a key indefinitely.
            cmd = ["python", "-B", "-m", "app.worker"]
    env = dict(item.split("=", 1) for item in config["Env"] if not item.startswith(
        ("OPENAI_", "POLICYLENS_OPENAI_")))
    if source != FRONT:
        env.update(POLICYLENS_GENERATION_PROVIDER="ollama", POLICYLENS_COPILOT_PROVIDER="ollama",
                   POLICYLENS_OLLAMA_URL="http://ollama:11434")
    if any("\n" in value or "\r" in value for value in env.values()):
        raise RuntimeError("Cannot transfer multiline container settings.")
    # Keep the existing database connection out of files, command arguments and logs.
    payload = "".join(f"{key}={value}\n" for key, value in env.items()).encode()
    docker(*args, "--env-file", "/dev/stdin", original["Image"], *cmd, data=payload)
    states[name] = "created"


def probe(name):
    setting = "POLICYLENS_COPILOT_PROVIDER" if name in (API, LOCAL[API]) else "POLICYLENS_GENERATION_PROVIDER"
    return docker("exec", name, "python", "-B", "-c", PROBE, setting)


def configure(name, key):
    state = probe(name)
    if name == WORKER and state in {"local", "external"}:
        print(f"Worker configuration retained ({state}).")
        return
    if state not in {"missing", "loaded"}:
        raise RuntimeError(f"{name}: {state}. Refusing to override the existing provider or secret.")
    ids = docker("exec", name, "python", "-B", "-c", "import os; print(os.getuid(),os.getgid())")
    docker("exec", "-i", "-u", "0", name, "python", "-B", "-c", INSTALL, *ids.split(), data=key)
    docker("exec", name, "python", "-B", "-c", "from app.libs.ai.model_client import _api_key; _api_key()")


def wait_ready(name, container):
    checks = {
        DB: ["pg_isready", "-U", "policylens", "-d", "policylens"],
        API: ["python", "-B", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/api/health',timeout=2)"],
        FRONT: ["node", "-e", "fetch('http://127.0.0.1:3000/').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"],
        OLLAMA: ["ollama", "list"],
    }
    if name not in checks:
        return
    for attempt in range(45):
        try:
            docker("exec", container, *checks[name])
            return
        except RuntimeError:
            time.sleep(1)
    raise RuntimeError(f"{name} did not become ready. Check make status and retry make start.")


def run(action):
    if action not in {"start", "stop", "restart", "restart-copilot", "status"}:
        raise ValueError("Unknown demo command.")
    endpoint = os.getenv("DOCKER_HOST") or docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    if not endpoint.startswith("unix://"):
        raise RuntimeError("Only local Docker sockets are supported.")
    os.environ.pop("DOCKER_CONTEXT", None)
    os.environ["DOCKER_HOST"] = endpoint
    states = dict(line.split() for line in docker("ps", "-a", "--format", "{{.Names}} {{.State}}").splitlines())
    if action == "status":
        for name in (*STACK, *LOCAL.values()):
            if name in LOCAL.values() and name not in states:
                continue
            if name in LOCAL and states.get(name) != "running" and states.get(LOCAL[name]) == "running":
                continue
            state = states.get(name, "missing")
            mode = probe(name) if name in (API, WORKER, LOCAL[API], LOCAL[WORKER]) and state == "running" else ""
            print(name, state, mode)
        return
    targets = (API, FRONT) if action == "restart-copilot" else STACK
    for name in targets:
        if states.get(name) not in {"running", "exited", "created"}:
            raise RuntimeError(f"Missing or unavailable container: {name}. Check make status.")
    if action == "restart-copilot" and states.get(DB) != "running":
        raise RuntimeError("Start the full demo with make start first.")
    selected = {}
    if action != "stop":
        key = credential()
        if key is None:
            for name in targets:
                if name in LOCAL:
                    ensure_local(name, states)
                    selected[name] = LOCAL[name]
    if action != "stop" and key is not None:
        if states[API] == "running" and probe(API) not in {"missing", "loaded"}:
            raise RuntimeError("Check make status. This API does not use the managed OpenAI credential.")
        if WORKER in targets and states[WORKER] == "running" and probe(WORKER) == "custom-endpoint":
            raise RuntimeError("Check the worker endpoint before restarting.")
    for role in reversed(targets):
        for name in (role, LOCAL.get(role)):
            if name and states.get(name) == "running" and (action != "start" or name != selected.get(role, role)):
                print("Stopping", name, flush=True)
                docker("stop", name)
                states[name] = "exited"
    if action == "stop":
        return
    for role in targets:
        name = selected.get(role, role)
        if states[name] != "running":
            print("Starting", name, flush=True)
            docker("start", name)
        if name in (API, WORKER):
            configure(name, key)
        wait_ready(role, name)
    mode = "Ollama (local)" if key is None else "OpenAI (credential loaded)"
    if action == "restart-copilot":
        mode += " for Copilot only. Worker unchanged"
    print(f"PolicyLens ready at http://localhost:3000/ with {mode}.")


if __name__ == "__main__":
    try:
        run(sys.argv[1] if len(sys.argv) == 2 else "")
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        sys.exit("Cancelled. Run from an interactive terminal for hidden entry.")
    except (OSError, ValueError, RuntimeError) as exc:
        sys.exit(str(exc))
