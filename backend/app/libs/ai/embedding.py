"""Optional offline CPU encoders. The default Ollama path never imports torch."""
import os
import re
from functools import lru_cache
from pathlib import Path

from app.libs.ai.model_client import AnalysisUnavailable

FILES = {"minilm": ("minilm",), "bge": ("bge",), "medcpt": ("medcpt-query", "medcpt-article")}


def root():
    return Path(os.environ.get("POLICYLENS_MODEL_DIR", ".artifacts/retrieval-models")).resolve()


def _validate_revision(revision: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F]{40}", revision):
        raise AnalysisUnavailable("Expected an immutable local model revision.")
    return revision


def profile_name():
    name = os.environ.get("POLICYLENS_EMBED_BACKEND", "ollama")
    if name == "ollama":
        return None
    if name not in FILES:
        raise AnalysisUnavailable("Unsupported embedding backend.")
    try:
        revisions = [(root() / part / "revision").read_text().strip() for part in FILES[name]]
    except OSError as exc:
        raise AnalysisUnavailable("Missing local embedding revision.") from exc
    return ":".join([name, "pool1", *map(_validate_revision, revisions)])


def get_encoder(model):
    profile = profile_name()
    return Encoder(profile.split(":")[0]) if profile else None


@lru_cache(maxsize=3)
def load(path: Path, revision: str, cross=False):
    """Cache by immutable checkpoint path and revision."""
    revision = _validate_revision(revision)
    if not path.is_dir():
        raise AnalysisUnavailable("Missing local model directory.")
    from transformers import AutoModel, AutoModelForSequenceClassification, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(path, revision=revision, local_files_only=True)
    factory = AutoModelForSequenceClassification if cross else AutoModel
    network = factory.from_pretrained(
        path, revision=revision, local_files_only=True, use_safetensors=not cross, weights_only=True,
    ).eval()
    return tokenizer, network


def rerank(query, pages, order):
    """Return candidate indices in descending MedCPT relevance order."""
    if not order:
        return []
    try:
        import torch

        path = root() / "medcpt-cross"
        tok, network = load(path, (path / "revision").read_text().strip(), cross=True)
        pairs = [(query, pages[i]) for i in order]
        tokens = tok(pairs, return_tensors="pt", padding=True, truncation=True, max_length=512)
        with torch.inference_mode():
            scores = network(**tokens).logits.flatten()
            if not torch.isfinite(scores).all():
                raise AnalysisUnavailable("Invalid relevance scores.")
            weights = dict(zip(order, scores.tolist(), strict=True))
        return sorted(order, key=weights.get, reverse=True)
    except (ImportError, OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        raise AnalysisUnavailable("Local evidence reranking failed.") from exc


class Encoder:
    def __init__(self, name):
        self.name = name

    def encode(self, texts, *, query):
        try:
            import torch

            parts = FILES[self.name]
            path = root() / parts[0 if query else -1]
            tokenizer, network = load(path, (path / "revision").read_text().strip())
            output = []
            with torch.inference_mode():
                for offset in range(0, len(texts), 8):
                    batch = texts[offset:offset + 8]
                    if self.name == "bge" and query:
                        batch = ["Represent this sentence for searching relevant passages: " + t for t in batch]
                    if self.name == "medcpt" and not query:
                        batch = [("", t) for t in batch]
                    inputs = tokenizer(batch, padding=True, truncation=True, return_tensors="pt",
                                       max_length=256 if self.name == "minilm" else 512)
                    states = network(**inputs).last_hidden_state
                    if self.name == "minilm":
                        mask = inputs.attention_mask.unsqueeze(-1)
                        pooled = (states * mask).sum(1) / mask.sum(1)
                    else:
                        pooled = states[:, 0]
                    if not torch.isfinite(pooled).all() or (pooled.norm(dim=1) == 0).any():
                        raise AnalysisUnavailable("Invalid embedding.")
                    output.extend(torch.nn.functional.normalize(pooled, dim=1).tolist())
            return output
        except (ImportError, OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
            raise AnalysisUnavailable("Local embedding failed. Verify model files and dependencies.") from exc
