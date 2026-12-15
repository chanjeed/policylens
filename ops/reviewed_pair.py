"""Bind an independent rebuild to the exact reviewed images before any gate runs."""
import os
import subprocess

from check_vex import MEDCPT_COMPOSE, PROFILES


def manifest(reference):
    return subprocess.check_output([
        "docker", "image", "inspect", "--platform", "linux/arm64", "--format", "{{.Id}}", reference,
    ], text=True).strip()


def bind(tag):
    pair = PROFILES[MEDCPT_COMPOSE]
    for role, digest in pair.items():
        rebuilt = f"policylens-{role}:{tag}-rebuild"
        expected = manifest(digest)
        actual = manifest(rebuilt)
        print(role, digest, expected, actual, flush=True)
        if not expected.startswith("sha256:") or len(expected) != 71 or actual != expected:
            raise SystemExit(f"Unreviewed {role} manifest, stop before promotion")
    # Attestation timestamps can change the outer index on an identical build.
    # Scan and promote the original pinned pair, retaining both rebuilds for audit.
    for role, digest in pair.items():
        subprocess.run(["docker", "tag", digest, f"policylens-{role}:{tag}"], check=True)


if __name__ == "__main__":
    bind(os.environ["POLICYLENS_IMAGE_TAG"])
