"""Read model configuration inside a running service without making inference calls."""

import os
import sys

from app.libs.ai.model_client import OllamaClient, openai_demo_enabled, openai_model


def summary(service):
    local = OllamaClient()
    if service == "api":
        from app.services.auth import demo_accounts_enabled

        remote = os.getenv("POLICYLENS_COPILOT_PROVIDER") == "openai" and demo_accounts_enabled()
        label = "Copilot"
    else:
        remote = openai_demo_enabled()
        label = "Worker"
    generation = f"Ollama / {local.chat_model}"
    if remote:
        generation = f"OpenAI / {openai_model()} (fallback: {generation})"
    print(f"  {label}: {generation}")
    if service == "worker":
        backend = os.getenv("POLICYLENS_EMBED_BACKEND", "ollama")
        embedding = f"Ollama / {local.embed_model}" if backend == "ollama" else backend
        print(f"  Embeddings: {embedding}")
        print(f"  Reranker: {os.getenv('POLICYLENS_RERANKER', 'off')}")


if __name__ == "__main__":
    summary(sys.argv[1])
