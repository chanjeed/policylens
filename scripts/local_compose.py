"""Run Compose against an existing local database without writing its password to disk."""

import json
import os
import subprocess
import sys


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def main():
    endpoint = os.getenv("DOCKER_HOST") or docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    if not endpoint.startswith("unix://"):
        sys.exit("Existing database reuse requires a local Docker socket.")
    os.environ.pop("DOCKER_CONTEXT", None)
    os.environ["DOCKER_HOST"] = endpoint
    project = os.environ["COMPOSE_PROJECT_NAME"]
    db = docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={project}",
                "--filter", "label=com.docker.compose.service=db")
    if len(db.splitlines()) != 1:
        sys.exit("Expected exactly one installed Compose database. Check the local project name.")
    values = json.loads(docker("inspect", "--format", "{{json .Config.Env}}", db))
    password = dict(value.split("=", 1) for value in values).get("POSTGRES_PASSWORD")
    if not password:
        sys.exit("Missing database password on installed database.")
    os.environ["POLICYLENS_DB_PASSWORD"] = password
    os.execvp("docker", ["docker", "compose", *sys.argv[1:]])


if __name__ == "__main__":
    main()
