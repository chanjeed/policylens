# Extraction evaluation for 10 CMS LCDs

## ID selection versus classification of all candidates

Both methods used the same model and the same 10 document versions, once each. We excluded a partial run interrupted when the shared model stopped and reran classification in full in a temporary, network-isolated container. CPU load varied across runs. The comparison covers drafts before human selection and saving and excludes review time.

| LCD | Selection (s) | Classification (s) | Selection matches | Classification matches | Selection citations | Classification citations |
|---|---:|---:|---:|---:|---:|---:|
| L33274 | 83.65 | 73.70 | 2/2 | 2/2 | 9 | 12 |
| L33312 | 85.01 | 80.96 | 2/2 | 2/2 | 9 | 24 |
| L33558 | 38.85 | 36.28 | 2/3 | 3/3 | 2 | 10 |
| L33718 | 179.72 | 180.04 | 2/3 | 3/3 | 12 | 50 |
| L33797 | 211.00 | 184.27 | 3/3 | 3/3 | 11 | 55 |
| L33906 | 84.00 | 75.66 | 2/3 | 3/3 | 8 | 21 |
| L34220 | 80.40 | 74.48 | 2/3 | 3/3 | 6 | 21 |
| L34428 | 389.64 | 339.42 | 2/3 | 3/3 | 12 | 95 |
| L36575 | 64.60 | 54.74 | 3/3 | 3/3 | 5 | 15 |
| L37228 | 134.09 | 129.04 | 1/3 | 3/3 | 11 | 36 |
| Total | 1350.96 | 1228.59 | 21/28 | 28/28 | 85 | 339 |

Mean time fell from 135.10 to 122.86 seconds and median time from 84.51 to 78.31 seconds. Each method made 16 inference calls. Classification yielded 95 coverage conditions, 106 limitations, 67 documentation items, 71 context items and 0 unclassified items. Source matches were 339/339 and metadata matches were 30/30. Target phrase recall reflects the effect of retaining all candidates. Classification accuracy, clinical precision and recall after human selection remain unmeasured. The publication limit remains 12 items.

The current evaluation command runs classification. The following measurements document the earlier ID selection method.

## ID selection details

On 2026-12-14, each document ran once, sequentially, on a local CPU with Ollama 0.11.10 and qwen2.5:7b (845dbda0ea48). Timing started when PDF reading began and ended when draft extraction finished. It excludes queue and database processing.

| LCD | Pages | Inference calls | Seconds | Original input matches | New candidate matches | Final matches | Citations |
|---|---:|---:|---:|---:|---:|---:|---:|
| L33274 | 56 | 1 | 83.65 | 0 | 2 | 2 | 9 |
| L33312 | 26 | 1 | 85.01 | 2 | 2 | 2 | 9 |
| L33558 | 14 | 1 | 38.85 | 3 | 3 | 2 | 2 |
| L33718 | 28 | 2 | 179.72 | 3 | 3 | 2 | 12 |
| L33797 | 30 | 2 | 211.00 | 3 | 3 | 3 | 11 |
| L33906 | 63 | 1 | 84.00 | 3 | 3 | 2 | 8 |
| L34220 | 18 | 1 | 80.40 | 1 | 3 | 2 | 6 |
| L34428 | 58 | 4 | 389.64 | 3 | 3 | 2 | 12 |
| L36575 | 18 | 1 | 64.60 | 3 | 3 | 3 | 5 |
| L37228 | 35 | 2 | 134.09 | 2 | 3 | 1 | 11 |
| Total | 346 | 16 | 1350.96 | 23 | 28 | 21 | 85 |

We checked 28 phrases corresponding to demo conditions, requiring both the designated page and phrase to match. We replayed the selected IDs from the measured run to compute totals. Only input coverage was compared with the older method. Final draft phrase recall was 75%. Clinical accuracy, precision and speedup over the older method remain unmeasured.

All 30 ID, version and effective date fields matched. All 85 citations matched their pages after whitespace normalization. The final selection for L34220 missed medical decision-making on page 10. The 200-page test used synthetic text only.

## Rerun

Place the target versions in the repository’s `dataset/lcd_pdf` directory and run the following in an environment with the dependencies and model ready.

```sh
cd backend
POLICYLENS_OLLAMA_URL=http://127.0.0.1:11434 python -m evals.run_lcd
```
