"""Provision the reviewed NCBI checkpoints from internal/design/ai-design.md."""
import argparse
import hashlib
import http.client
import os
import shutil
import tempfile
import urllib.request
from pathlib import Path


MODELS = {
    "query": ("Query", "d83a36cc6b8e3a5c5e9d9d6ba156808c1643dcbc",
              "19d78c0d5eaee2f81e6c47c5425bbadcc0c6af016cbb5da4a000d64e59d6e342"),
    "article": ("Article", "d05a736da4bb84ee4057b7f7999485be6ed85465",
                "a5d5ffe4d8666c1d0aa15f371b94fc3492ca8f927e5621abd4b3ee9fc845b0f3"),
    "cross": ("Cross", "71caf65d4927987813984f54c284405a13fcca49",
              "61d5ccd48869e03500544525fc231641d7daa9ba267b202c82724750038dc1e0"),
}
COMMON = ("config.json", "special_tokens_map.json", "tokenizer.json",
          "tokenizer_config.json", "vocab.txt")


def verify(folder, revision, weights, expected):
    if (folder / "revision").read_text().strip() != revision:
        raise ValueError(f"Unexpected revision in {folder}")
    for name in COMMON:
        if not (folder / name).is_file() or not (folder / name).stat().st_size:
            raise ValueError(f"Missing or empty {folder / name}")
    digest = hashlib.sha256()
    with (folder / weights).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch for {folder / weights}")


def provision(root, check):
    for part, (encoder, revision, expected) in MODELS.items():
        folder = root / f"medcpt-{part}"
        weights = "pytorch_model.bin" if part == "cross" else "model.safetensors"
        if check or (folder.exists() and any(folder.iterdir())):
            verify(folder, revision, weights, expected)
            continue
        root.mkdir(parents=True, exist_ok=True)
        url = f"https://huggingface.co/ncbi/MedCPT-{encoder}-Encoder/resolve/{revision}"
        print(f"Downloading {folder.name}", flush=True)
        with tempfile.TemporaryDirectory(dir=root) as temp:
            stage = Path(temp) / folder.name
            stage.mkdir()
            for name in (*COMMON, weights):
                with urllib.request.urlopen(f"{url}/{name}", timeout=120) as response:
                    with (stage / name).open("xb") as output:
                        shutil.copyfileobj(response, output)
            (stage / "revision").write_text(revision)
            verify(stage, revision, weights, expected)
            stage.rename(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify offline only")
    args = parser.parse_args()
    try:
        provision(Path(os.getenv("POLICYLENS_MODEL_DIR") or ".artifacts/retrieval-models"),
                  args.check)
    except (OSError, ValueError, http.client.HTTPException) as error:
        parser.error(f"{error}. Run make medcpt for missing models. For incompatible "
                     "files, export POLICYLENS_MODEL_DIR to a fresh directory first.")
    print("MedCPT revisions and weight checksums verified.")
