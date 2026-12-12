# Synthetic fax packets

The generator builds two-page, image-only PDFs for PolicyLens OCR testing. It links the local MTSamples corpus to the shared 2,000-member Synthea cohort in [member_history/csv](../member_history/csv/).

Supply a Synthea CSV directory containing `patients.csv`, `encounters.csv`, and `providers.csv`. The patient and provider IDs on each encounter must resolve. The shared cohort assigns its encounters to general-practice providers. A short SNOMED CT crosswalk assigns an intake specialty only when the encounter's reason code identifies a supported specialty. The original provider specialty stays in the manifest. If an export has too few usable matches, the generator reports capacity by specialty before it creates the output directory.

Each packet contains a synthetic cover sheet and a clinical note summarizing topics found in the source record. The generator excludes notes that match common identifier patterns. It only renders terms from a reviewed clinical vocabulary, so names, dates, contact details, and other arbitrary text from the source note cannot appear in the PDF. A topic may have been mentioned in a negated or historical context. The packets are intended for OCR and intake tests.

## Build and verify

Run these commands from the PolicyLens directory on macOS with Python 3.9 or newer, Pillow, pypdf, and the system Arial and Bradley Hand fonts. On the machine that built the included batches, those Python packages are available through `/usr/bin/python3`. A different font directory containing those font files can be supplied with `--fonts`.

```sh
python3 dataset/fax_packets/build.py \
  --synthea-csv dataset/member_history/csv \
  --output dataset/fax_packets/pilot-rebuilt --count 10
swift dataset/fax_packets/verify_ocr.swift dataset/fax_packets/pilot-rebuilt

python3 dataset/fax_packets/build.py \
  --synthea-csv dataset/member_history/csv \
  --output dataset/fax_packets/packets-rebuilt

python3 dataset/fax_packets/build.py \
  --synthea-csv dataset/member_history/csv \
  --output dataset/fax_packets/packets --verify
```

`--count` defaults to 300 and `--seed` defaults to 42. Use a new output directory for a new run. Reusing the seed and inputs preserves the sample and scan effects. Binary PDF reproducibility also depends on the installed fonts and imaging library versions.

`manifest.jsonl` contains one row per PDF with `packet_id`, `synthea_patient_id`, `encounter_id`, `specialty`, `source_note_id`, and `page_count`. The fields `provider_specialty`, `specialty_basis`, and `encounter_reason_code` record how the intake specialty was selected. The packet ID is the filename stem. The source note ID comes from the first, unnamed column of the local MTSamples CSV. Verification recomputes each source join and checks the PDF count, image content, and absence of embedded text.
