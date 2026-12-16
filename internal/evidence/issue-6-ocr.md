# Issue #6 OCR evaluation on synthetic faxes

**On December 15, 2026, OCR processed 10 originals and 50 derived forms without processing errors.** Counts exclude the [three earlier cases](m17-ocr.json). The [results by condition](issue-6-ocr.json) record denominators, correct answers, missed fields and low-confidence flags per field. Omitted counters are zero.

## Extraction results

| Cohort | Field | Correct | Accuracy | Gap from 90% (points) |
|---|---|---:|---:|---:|
| Originals | Member ID | 5/10 | 50% | −40 |
| Originals | Encounter date | 7/10 | 70% | −20 |
| Originals | Specialty | 10/10 | 100% | +10 |
| Derived | Member ID | 48/50 | 96% | +6 |
| Derived | Provider ID | 33/50 | 66% | −24 |
| Derived | Service code | 48/50 | 96% | +6 |
| Derived | Service date | 50/50 | 100% | +10 |
| Derived | Urgency | 50/50 | 100% | +10 |
| Derived | Diagnosis code when present | 30/40 | 75% | −15 |

Originals scored 22/30 (73.3%) and populated fields on derived forms scored 259/290 (89.3%). All 10 omitted diagnosis codes produced no extraction and a missing flag. These counted separately as correct missing-field detections under the JSON `missing` condition and were excluded from extraction accuracy. Normal and rotated forms each scored 60/60, noisy forms 53/60, low-quality forms 36/60 and populated fields on incomplete forms 50/50. OCR missed seven provider IDs under noise and ten under low quality. It also missed all ten low-quality diagnosis codes.

## Urgency and human review

All 25 expedited requests were detected and correctly classified. None of the 25 standard requests was read as expedited. With standard intake, however, five low-quality expedited requests retained the 168-hour standard deadline because of insufficient confidence. The other 20 switched to 72 hours. All five had urgency review flags. Classification accuracy alone misses this deadline risk.

Confidence averages word confidence across the page. It does not measure certainty for a particular string. All extracted fields below 0.82 received review flags (15 original and 36 derived). Missed fields count separately. [Boundary tests](../../backend/tests/evals/test_fax_quality.py) show that scores from 0.82 inclusive to 0.85 exclusive trigger neither a low-confidence flag nor expedited handling. Operations must decide when to require confirmation. The evaluation left product deadlines and decision settings unchanged.

## Selection and ground truth

- All ten [pilot](../../dataset/fax_packets/README.md) originals used their existing image-based covers and clinical records, including generated skew and grain. Ground truth came from synthetic patient IDs and specialties in manifest.jsonl and START dates in encounters.csv joined by encounter_id. Fields without ground truth, including urgency, were excluded.
- For comparisons, the [existing demo](../../scripts/prepare_demo.py) renderer produced image-only covers for variant A of synthetic cases 001–010 in sequence. Each case appeared under five conditions with identical content. These 50 examples represent ten repeated cases.
- Ground truth used each case's service code, a three-digit synthetic member ID, the demo provider ID and diagnosis code, and a January 2026 day matching the case number. Odd cases were expedited and even cases standard. Only the missing condition omitted the diagnosis line and required both no extraction and a missing flag. All forms included urgency.
- Normal forms used 1650×2200 grayscale pixels at 200 dpi. Separate transformations rotated the page three degrees on white, blended 32% uniform noise seeded by case number, or downsampled to 375×500 pixels at unchanged paper size.

## Reproduction

Base revision 40adfe3 used Linux arm64, Tesseract 5.5.0, Poppler 25.03.0 and Pillow 13.0.0. Start at the repository root. Omit `--pilot` to rerun derived forms alone if originals are unavailable.

```sh
cd backend
PYTHONPATH=.. OMP_THREAD_LIMIT=1 python -m evals.run_fax_quality --pilot
```

The [evaluation code](../../backend/evals/run_fax_quality.py) forces OCR on every page. It normalizes case, repeated spaces and list order before matching and includes processing failures in denominators. Gaps equal accuracy minus 90% in percentage points. The initial review low-confidence flag measures the need for human review. Worker escalation from standard intake measures deadline handling. Actual reviewer action and final processing deadlines were outside the evaluation.
