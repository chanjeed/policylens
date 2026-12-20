# Copilot evidence search comparison · 2026-12-18

The local demo uses BM25 plus MedCPT query and document encoders and the MedCPT cross-encoder. The new configuration found more relevant pages but also returned more incorrect citations. This is a synthetic test of search_evidence. It does not validate patient care or the complete Copilot.

## Retrieval

Run `python -m evals.copilot_search` from backend in an isolated process with the local model directory, Ollama all-minilm and four OpenMP threads. The script changes process settings and performs local retrieval only. Each of the 72 shuffled synthetic questions in evals/retrieval_cases.py has a ten-page packet and its corresponding policy. Each configuration ran once per question after warm-up, with rotating order. Clinical and policy texts were ranked separately. Each group supplied up to two candidates. Reranking used up to six per group. Search scoring excludes 12 unanswerable questions. Latency includes all 72.

| Metric | all-minilm | MedCPT without reranking | MedCPT with reranking |
|---|---:|---:|---:|
| Correct first clinical page | 30/60 | 27/60 | 39/60 |
| Any correct page in top two | 47/60 | 47/60 | 51/60 |
| All required pages in top two | 40/60 | 40/60 | 46/60 |
| Retrieved gold pages | 49/72 | 49/72 | 55/72 |
| Search median (ms) | 453 | 322 | 574 |
| Search P95 (ms) | 4487 | 1918 | 2628 |

## Citation selection

The first six policy packets in fixture order supplied the same 36 questions per arm, including six unanswerable questions. Only the baseline and reranked variant used GPT-6 Luna. The existing select_sources prompt and Selection schema received masked candidates and a question, with no previous turn. No labels were sent. The two arms alternated order. The server verified source indices and excerpts with verified_excerpts. Compare unique clinical page numbers to the gold set. Exclude policy pages and any independent checklist additions. An empty set matches only when no page answers the question.

| Metric | all-minilm | MedCPT with reranking |
|---|---:|---:|
| Exact clinical page set | 24/36 | 26/36 |
| Correct cited pages / cited pages | 22/23 | 25/30 |
| Correct cited pages / required pages | 22/36 | 25/36 |
| No clinical citation when unanswerable | 6/6 | 5/6 |
| Median search + selection (ms) | 1901 | 2157 |
| P95 search + selection (ms) | 6026 | 4722 |

Combined times add separately timed retrieval and GPT selection with verification for each question. Excluded steps include routing, database lookup, initial document preparation, checklist rendering and UI. Some measurements overlapped other local processes. One baseline selection took 37.2 seconds. These single-run timings do not establish a production SLA. P95 uses the nearest rank.

SYN-007-absent asks for an oxygen saturation number. The reranked variant cited a page confirming that a reading qualified, without a numerical value. A real citation can still fail to answer a question. Before production, validate abstention on more missing-value questions.

Artifacts in `.artifacts/copilot-ab-20261218/` include rank.jsonl and quotes.jsonl (zero-based scoring indices) and comparison.csv (one-based pages). 72 responses used 26,805 input and 5,581 output tokens. Estimated cost at the release script rates was USD 0.005471, excluding discounts. Reservation USD 0.0829799. No automatic repeats.
