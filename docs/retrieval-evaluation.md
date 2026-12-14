# Clinical evidence retrieval • 2026-12-13

Select MedCPT hybrid with MedCPT cross-encoding as the next candidate for reviewer-facing ranking. It placed a relevant page first for 39/60 questions, up from 27/60 without reranking. All three reranked systems tied on first place. MedCPT ranked multiple supporting pages best overall by nDCG@4. MiniLM with reranking offers the same first-hit count with less memory. For maximizing coverage alone, dense MedCPT led at 93.33%. Keep Ollama as the service default pending independent validation.

## Measurements

| BM25 + cosine via reciprocal rank fusion | Top 1 | Recall@4 | nDCG@4 | Median ms | p95 ms | Peak RSS MiB |
|---|---:|---:|---:|---:|---:|---:|
| MiniLM | 50% | 87.50% | .7162 | 13.55 | 16.74 | 405 |
| BGE | 50% | 85.83% | .7125 | 25.23 | 32.11 | 432 |
| MedCPT | 45% | 87.50% | .7004 | 54.30 | 62.98 | 1012 |
| MiniLM + cross | 65% | 87.50% | .7767 | 43.31 | 72.76 | 626 |
| BGE + cross | 65% | 89.17% | .7861 | 51.73 | 67.43 | 793 |
| MedCPT + cross | 65% | 92.50% | .8085 | 78.22 | 90.00 | 1350 |

| Single ranking signal | Top 1 | Recall@4 | nDCG@4 |
|---|---:|---:|---:|
| BM25 | 48.33% | 83.33% | .6889 |
| MiniLM | 45% | 86.67% | .6827 |
| BGE | 51.67% | 90% | .7334 |
| MedCPT | 45% | 93.33% | .7147 |

The benchmark shuffles ten short fictional pages per question across 12 charts. Scores average over 48 single-page and 12 multi-page questions. A page contradicting a criterion can answer the question. Recall counts the fraction of gold pages in the first four per question. Binary nDCG rewards earlier hits. Cross-encoding reorders up to six fused candidates. Timing includes all 72 questions, including 12 without evidence. Abstention, clinical decisions and policy applicability remain untested.

One warm CPU run per configuration on Apple M4 Pro, Python 3.12.13, torch 2.15.0 and transformers 4.57.6. Each timed query re-encodes all ten pages. Peak RSS includes process initialization. Results cover direct synthetic text, local Transformers and BM25. The deployed Ollama runtime, PostgreSQL FTS, masking, OCR, full charts and end-to-end latency require separate validation. Small differences may reflect the 12 selected charts.

## Reproduction and rollback

Install the backend retrieval extra in a dedicated environment. Under POLICYLENS_MODEL_DIR (default .artifacts/retrieval-models relative to the working directory), put each checkpoint's tokenizer, configuration, model weights and a plain text file named revision containing the listed commit. Use safetensors for encoders and pytorch_model.bin for the cross-encoder.

| Directory | Hugging Face repository | Revision |
|---|---|---|
| minilm | sentence-transformers/all-MiniLM-L6-v2 | 1110a243fdf4706b3f48f1d95db1a4f5529b4d41 |
| bge | BAAI/bge-small-en-v1.5 | 5c38ec7c405ec4b44b94cc5a9bb96e735b38267a |
| medcpt-query | ncbi/MedCPT-Query-Encoder | d83a36cc6b8e3a5c5e9d9d6ba156808c1643dcbc |
| medcpt-article | ncbi/MedCPT-Article-Encoder | d05a736da4bb84ee4057b7f7999485be6ed85465 |
| medcpt-cross | ncbi/MedCPT-Cross-Encoder | 71caf65d4927987813984f54c284405a13fcca49 |

From the repository root, run the following with the environment activated.

```sh
export PYTHONPATH="$PWD/backend" OMP_NUM_THREADS=4 MKL_NUM_THREADS=4
export TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1 PYTHONHASHSEED=0
for model in minilm bge medcpt; do python -m evals.run_retrieval "$model"; done
for model in minilm bge medcpt; do python -m evals.run_retrieval "$model" --cross; done
```

For an optional service trial, install the extra in both API and worker environments. Mount identical immutable checkpoints read-only, set POLICYLENS_MODEL_DIR to their absolute parent and POLICYLENS_EMBED_BACKEND to minilm, bge or medcpt in both processes. Restart both and check published editions reach ready. Unset the backend override and restart to return to the original Ollama profile. Generation still uses Ollama. Set POLICYLENS_RERANKER=medcpt on the worker to rerank clinical evidence. Unset it to disable. See [ADR 8](adr/0008-clinical-evidence.md).
