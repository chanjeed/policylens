# Synthetic prior authorization requests

The corpus uses patient, historical encounter, and provider identifiers from the shared [2,000-member Synthea cohort](../member_history/csv/) and PolicyLens's 20 synthetic coverage policies. Each case contains a simulated service request and ICD-10-CM indication. The source encounter provides identity and encounter context. The simulated indication does not represent a verified diagnosis for that patient. Provider identifiers are stable, checksum-valid test values with a leading `9` and use a synthetic identifier namespace.

## Output files

- `generated/portal_requests.jsonl` contains one portal form payload per line.
- `generated/fhir_bundles.jsonl` contains one FHIR R4 collection Bundle per line. Each request has a `Claim` with `use: "preauthorization"` and local links to its Patient, Encounter, requesting Organization, insurer, Coverage, and any DocumentReference.
- `generated/manifest.jsonl` contains one expected intake record per payload across both channels. It records the original case ID, submission ID, original receipt and UTC deadline, expected intake status, policy, source references, and the original submission in `duplicate_of` when applicable.
- `generated/attachments/` contains one-page synthetic intake notes. Some submissions reference an existing fax PDF when the patient, encounter, and related service match. All attachment paths are relative to the directory that contains the JSONL files.

The default corpus contains 2,500 portal submissions and 2,500 FHIR submissions. It covers all 2,000 members through 4,750 distinct cases and 250 cross-channel retries. The 250 incomplete cases are split between missing attachment and missing diagnosis. Application-level intake outcomes are recorded separately from source payloads. Deadlines are 72 hours for expedited and 7 calendar days for standard requests, counted from the initial receipt. The fixed simulation start matches the effective date of the synthetic policies.

The notes support ingestion and missing-information testing. They record request facts and contain no approval or denial labels. FHIR references and required fixture fields are checked locally. A formal HL7 or payer-profile validation run is outside the local checks.

## Rebuild and verify

Run from the PolicyLens directory. The generator uses Python 3.9 or newer with ReportLab and pypdf, the same packages as the existing PDF generators. Use an unused directory for a rebuild.

```sh
/usr/bin/python3 dataset/pa_requests/build.py --output dataset/pa_requests/rebuilt
/usr/bin/python3 dataset/pa_requests/build.py --output dataset/pa_requests/generated --verify
```

The default seed is `42`. When staging datasets in a different directory, pass its fax directory with `--fax-packets` and keep the fax and PA directories in the same relative layout. Set `--seed` or `--count` on both generation and verification to change the corpus or create a smaller pilot.
