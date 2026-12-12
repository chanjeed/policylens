# PolicyLens dataset

The current dataset uses one [2,000-member Synthea cohort](member_history/README.md). The fax packets, PA submissions, and historical decisions resolve to the member and encounter identifiers in that cohort. PA submissions and historical decisions each include all 2,000 members.

| Assignment data | Current location | Volume |
|---|---|---|
| Members and clinical history | [CSV](member_history/csv/) · [FHIR R4](member_history/fhir/) | 2,000 members, 24,040 encounters, plus conditions, medications, and procedures |
| Clinical notes | [MTSamples source CSV](mtsamples.csv) | 4,999 rows, of which 4,966 have text |
| Scanned fax packets | [Production fixture batch](fax_packets/packets/) · [Regeneration procedure](fax_packets/README.md) | 300 image-only packets with member, encounter, and source-note links |
| Medical policies | [CMS originals](lcd_pdf/) · [CMS source tables](current_lcd/) · [Synthetic policies](synthetic_policies/pdf/) | 10 CMS and 20 synthetic policy PDFs |
| PA requests | [Portal JSONL](pa_requests/generated/portal_requests.jsonl) · [FHIR JSONL](pa_requests/generated/fhir_bundles.jsonl) · [Manifest](pa_requests/generated/manifest.jsonl) | 5,000 submissions, 4,750 cases, 250 cross-channel retries |
| Labelled cases | [Expected results](synthetic_policies/evaluation/labelled_cases.json) · [Evaluation attachments](synthetic_policies/evaluation/attachments/) | 200 cases covering the synthetic policies |
| Historical decisions | [Decision CSV](historical_decisions/historical_decisions.csv) · [Schema and regeneration](historical_decisions/README.md) | 20,000 decisions |

The [fax pilot](fax_packets/pilot/) is a separate 10-packet OCR sample and is outside the 300-packet batch count. MTSamples links to this cohort are recorded for the 300 notes used in the fax batch. The labelled evaluation cases have independent synthetic clinical attachments.

## Verify

Run from the repository root. Start with the cross-dataset join check and then run the format-specific verifiers.

```sh
python3 dataset/verify_cohort.py
python3 dataset/fax_packets/build.py --output dataset/fax_packets/packets --verify
swift dataset/fax_packets/verify_ocr.swift dataset/fax_packets/pilot
python3 dataset/pa_requests/build.py --output dataset/pa_requests/generated --verify
python3 dataset/historical_decisions/generate.py --verify
```

To regenerate intake fixtures, build the fax batch before the PA submissions. Keep their relative directory layout when regenerating to a staging root so the PA payloads retain portable attachment paths.
