# Use a single Synthea cohort for the PolicyLens dataset

## Purpose / Big Picture

The 300 fax packets, 5,000 PA submissions, and 20,000 historical decisions should all join to the 2,000 synthetic patients in `dataset/member_history/csv`. The dataset index should let a reader find inputs, generated records, and verification commands under `dataset/`.

## Progress

- [x] Confirm the new Synthea CSV contains the required fields and can supply 300 fax packets.
- [x] Point generators to the new cohort and rebuild their output in a staging directory.
- [x] Verify all joins, publish the new outputs, and update the dataset index.

## Surprises & Discoveries

The new cohort labels its clinicians as general practice. The fax builder's existing encounter-reason mapping still yields 481 usable note and encounter pairs. PA stores relative paths to its fax attachments, so staged fax and PA outputs need the same layout as the final dataset.

## Decision Log

Keep existing published output paths. During regeneration mirror `fax_packets/packets` and `pa_requests/generated` under the same staging root. Verify both before moving the prior generated data and the old Synthea sample to a rollback location.

## Outcomes & Retrospective

Published all regenerated artifacts under the canonical dataset paths. The final cross-dataset check resolved all identities. The PA and historical datasets cover all 2,000 members. The 300 fax packets cover 258 members and 35 packets are linked from PA. Vision OCR passed for the 10-packet pilot. The previous cohort is archived at the path printed by publication in the PolicyLens user cache.

## Context and Orientation

`fax_packets/build.py` produces image-only scanned PDFs from MTSamples and Synthea encounter links. `pa_requests/build.py` creates portal, FHIR, and manifest data. `historical_decisions/generate.py` generates final-decision CSV records and reuses the PA provider identifier mapping. The new cohort was exported as matching CSV and FHIR R4 datasets.

## Plan of Work

Set the three generators to use `dataset/member_history/csv` by default. Provide a PA fax input override for the staging directory. Add `dataset/README.md` to identify all assignment data categories and the regeneration order.

## Concrete Steps

From the repository root, build fax pilot and packet folders under a temporary staging root. Run `dataset/pa_requests/build.py --output <stage>/pa_requests/generated --fax-packets <stage>/fax_packets/packets` with Python. Run `dataset/historical_decisions/generate.py --output <stage>/historical_decisions/historical_decisions.csv`. Run the generators in verification mode and verify cross-file joins. Move the verified artifacts to the canonical paths together.

## Validation and Acceptance

All fax, PA and history member and encounter IDs must resolve in the new cohort. Validate the 300 fax manifests and image-only PDFs, 5,000 submissions and duplicate relationships, and 20,000 decisions with policy and date fields. The 200 evaluation cases and 30 policy PDFs should remain discoverable in the index. Use sample OCR to check the fax image contains its expected identifier.

## Idempotence and Recovery

The staged outputs are disposable and seed 42 preserves generation choices for the same inputs. Retain the previous cohort and published files in a rollback directory until the replacement passes verification. Restore previous paths if publication fails.

## Artifacts and Notes

Final paths are `dataset/fax_packets/packets`, `dataset/fax_packets/pilot`, `dataset/pa_requests/generated`, and `dataset/historical_decisions/historical_decisions.csv`.

## Interfaces and Dependencies

Use the existing Python 3.9 or newer, Pillow, pypdf, and ReportLab dependencies. macOS Vision OCR is available to validate the fax pilot.

Final revision records the successful rebuild, the published-path checks, and the preserved rollback copy.
