# Fax extraction | 16 December 2026

**793/858 correct (92.42%) on three labelled fields.** All 286 eligible synthetic packets completed without extraction exceptions. P95 was 14.144 seconds per packet. The aggregate clears 90% on this subset. Representativeness and first-use independence are unverified. The evaluator excludes pilot overlap by packet, patient, encounter and note. Prior use of this cohort prevents a claim of blind validation.

| Holdout field | Correct | Accuracy | Errors |
| --- | ---: | ---: | ---: |
| Member ID | 259/286 | 90.56% | 27 |
| Service date | 248/286 | 86.71% | 38 |
| Specialty | 286/286 | 100% | 0 |

The holdout lacks labels for diagnosis, provider, service code, urgency and supporting findings. Its scorer does not split misses from incorrect values. The three portable fixtures scored 18/18 across six fields.

## Separate stress tests

The original ten pilot covers scored 27/30 (member 8, date 9, specialty 10). One date was undetected and one low-confidence date was flagged. Original and new diagnosis variants each scored 6/10 with four misses each.

Normal, rotated and low-resolution sheets each scored 60/60. Noise scored 53/60, with seven undetected provider IDs. Missing-field sheets scored 60/60 including ten intentionally absent diagnoses correctly routed for review. Excluding those ten gives 283/290 present fields across 50 sheets. All 25 expedited examples left standard status in the simulation. See [human confirmation limits](assessment-privacy.md). The [earlier evaluation](issue-6-ocr.md) recorded 22/30 and 259/290 on another revision. No causal attribution is possible.

## Reproduce

Use the [historical snapshot](assessment-manifest.txt) with the local dataset mounted at the repository root. From backend, include the root and backend on PYTHONPATH and run these commands with OMP_THREAD_LIMIT=1. Compare the [aggregate results](assessment-results.json) by cohort. No thresholds or extraction logic changed during measurement.

```sh
python -B -m evals.run_extraction --cohort-holdout
python -B -m evals.run_extraction
python -B -m evals.run_fax_quality --pilot --diagnosis-variants
```
