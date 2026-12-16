"""Make targets for local versioning and confirmed GitHub operations."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import app_version as versions


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def confirm(phrase):
    require(sys.stdin.isatty() and input(f"Type '{phrase}' to proceed: ") == phrase,
            "Cancelled. Interactive confirmation required.")


def local_check(version):
    versions.sync(version)
    for name in ("ops/release_manifest.py", ".github/workflows/release.yml",
                 ".github/workflows/release-manifest.yml"):
        require(Path(name).is_file(), f"Missing {name}")
    run("git", "diff", "--check", "HEAD", "--", "manifest.json",
        "frontend/package.json", "backend/pyproject.toml", ".github/workflows")


def check_origin(branch, sha, version):
    require(not run("git", "status", "--porcelain", "--untracked-files=all"), "Dirty working tree")
    require(run("git", "branch", "--show-current") == branch, f"Switch to {branch}")
    require(run("git", "rev-parse", "HEAD") == sha, "HEAD changed")
    ref = f"refs/heads/{branch}"
    refs = run("git", "ls-remote", "--refs", "origin", ref,
               f"refs/tags/v{version}", f"refs/tags/{version}").splitlines()
    require(f"{sha}\t{ref}" in refs, "HEAD differs from the default branch on origin")
    require(len(refs) == 1, "Version tag already exists on origin")
    require(not run("git", "tag", "--list", version, f"v{version}"), "Local version tag exists")
    tags = run("gh", "api", "--paginate", "repos/{owner}/{repo}/releases?per_page=100",
               "--jq", ".[].tag_name").splitlines()
    require(not {version, f"v{version}"}.intersection(tags), "Release or draft already exists")


def latest(branch, sha):
    runs = json.loads(run("gh", "run", "list", "--workflow", "release.yml",
                          "--branch", branch, "--commit", sha, "--event", "workflow_dispatch",
                          "--limit", "1", "--json", "databaseId,headSha,status,conclusion,url"))
    require(runs and runs[0]["headSha"] == sha, "No verification found for HEAD")
    job = runs[0]
    print(job["status"], job["conclusion"] or "", job["url"])
    return job


def remote(action, version):
    if action in ("release", "release-verify"):
        require(not run("git", "status", "--porcelain", "--untracked-files=all"),
                "Dirty working tree")
    origin = run("git", "remote", "get-url", "origin")
    match = re.fullmatch(r"(?:https://|git@|ssh://git@)([\w.-]+)[:/]([\w.-]+/[\w.-]+)", origin)
    require(match, "Expected a GitHub HTTPS or SSH origin")
    repo = match[1] + "/" + match[2].removesuffix(".git")
    os.environ["GH_REPO"] = repo
    os.environ["GH_HOST"] = match[1]
    tag = f"v{version}"
    if action == "release-download":
        dest = Path(".artifacts/releases") / tag
        run("gh", "release", "download", tag, "--pattern", "release-manifest.json",
            "--dir", str(dest))
        print(dest / "release-manifest.json")
        return

    branch = run("gh", "repo", "view", "--json", "defaultBranchRef", "--jq", ".defaultBranchRef.name")
    sha = run("git", "rev-parse", "HEAD")
    if action == "release-status":
        latest(branch, sha)
        return
    require(action in ("release-verify", "release"), "Unknown action")
    check_origin(branch, sha, version)
    print(repo, branch, sha, tag)
    if action == "release-verify":
        print("Start GitHub Actions including one paid OpenAI evaluation (up to USD 4.60).")
        confirm("VERIFY USD 4.60")
        check_origin(branch, sha, version)
        print(run("gh", "workflow", "run", "release.yml", "--ref", branch,
                  "-f", "failed_gate=none", "-f", "paid_core=true"))
        return

    job = latest(branch, sha)
    require(job["status"] == "completed" and job["conclusion"] == "success",
            "Latest verification has not passed")
    with tempfile.TemporaryDirectory() as directory:
        run("gh", "run", "download", str(job["databaseId"]), "--name",
            "verified-release-manifest", "--dir", directory)
        path = Path(directory) / "release-manifest.json"
        data = json.loads(path.read_text())
        require(data["git_commit"] == sha and data["version"] == version,
                "Verified manifest differs from HEAD or version")
        confirm(f"PUBLISH {tag}")
        check_origin(branch, sha, version)
        require(latest(branch, sha) == job, "Verification changed during confirmation")
        print(run("gh", "release", "create", tag, str(path), "--target", sha,
                  "--title", f"PolicyLens {tag}", "--generate-notes"))


def main(action):
    os.chdir(versions.ROOT)
    version = versions.current()
    if action in ("version-set", "release-download"):
        version = versions.validate(os.environ.get("VERSION", ""))
    if action.startswith("version-") and action != "version-check":
        if action != "version-set":
            index = ["version-major", "version-minor", "version-patch"].index(action)
            parts = list(map(int, version.split(".")))
            parts[index] += 1
            parts[index + 1:] = [0] * (2 - index)
            version = ".".join(map(str, parts))
        versions.sync(version, write=True)
    elif action == "version-check":
        versions.sync(version)
    elif action != "version":
        if action not in ("release-status", "release-download"):
            local_check(version)
        if action != "release-check":
            return remote(action, version)
    print(version)


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except (ValueError, KeyError, OSError, EOFError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
