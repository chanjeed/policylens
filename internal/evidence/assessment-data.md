# P1-12 | Data integrity and reproduction

**16 December 2026 · Partial verification.** All five Python verifiers and both PDF audit tests passed on existing local files. Reproduction from a fresh checkout remains unproven. The assessment used the working tree based on `ad4d325`, including local README and Makefile edits. The full local dataset lives outside the copied source snapshot.

## Assignment pp. 4–5

| Item | Observed locally | Verification and limits |
| --- | ---: | --- |
| Synthea members | 2,000 | The same 2,000 distinct patient IDs occur in CSV and FHIR. All 24,040 encounters resolve to a patient, provider and organization. |
| Clinical notes | 4,999 rows | 4,966 contain text. The fax batch links 300 distinct source notes to 258 members. The remaining 4,666 nonempty notes have no batch linkage evidence. |
| Image-only faxes | 300 | Recomputed joins, PDF counts and image-only checks passed. The ten pilot packets are separate. These checks measure file integrity, not field accuracy. |
| Coverage policies | 10 CMS + 20 synthetic | All ten local CMS PDFs matched the pinned SHA-256 digests in `backend/app/integrations/cms.py`. All 60 synthetic criteria have required-document metadata. The synthetic policy guide identifies LLM drafting. |
| Submissions | 5,000 | 2,500 portal and 2,500 FHIR. All submission IDs are distinct. 4,750 cases include 250 with missing information, split equally by missing attachment or diagnosis. There are 250 additional cross-channel retries. 35 distinct fax packets are linked to PA requests. |
| Labelled evaluation | 200 Core | The audit checked expected criteria, recommendations, documents and citations, including 50 separate Edge cases. The policy guide records earlier label corrections. No fresh human review or clinical sign-off was performed. |
| Decision history | 20,000 | 15,509 approved, 3,629 denied and 862 partial. 684 after deadline. Intake and history each cover all 2,000 members. |

The seven Synthea CSVs contain **92,481 rows**. This counts 2,000 patients, 24,040 encounters, 21,639 conditions, 12,800 medications, 30,078 procedures, 962 providers and 962 organizations. No identical rows were found within any one table. The three clinical event tables had zero missing codes or patient–encounter mismatches. Counting the CSVs plus nonempty notes, production faxes, policy PDFs, submissions, Core and historical decisions gives **122,977 units**, about 23% above 100,000. This mixed inventory includes linked records and retries. It excludes duplicate export formats, indexes, manifests, attachments as additional units, pilot faxes and Edge cases. It does not establish 100,000 independent cases.

The PA manifest contains 38 distinct diagnosis codes and 20 synthetic service codes (`SYN-SVC-001` to `SYN-SVC-020`). Services matched plan and policy for every submission. The generator identifies diagnoses as ICD-10-CM. Synthea condition and procedure CSVs use SNOMED CT. MedicationRequest concept coding includes RxNorm in the FHIR export. Independent terminology validation, HCPCS coverage and full HL7 or payer-profile validation remain open.

## Schema extensions observed

- **PA manifest** — `submission_id` and `duplicate_of` preserve retries. `first_received_at` anchors deadlines. `encounter_id`, `encounter_class`, `source_provider_id`, `service_name`, `service_date`, `policy_id`, `plan_id`, `fax_packet_id` and `scenario` preserve join and test context.
- **Policy manifest** — `plan_id`, `service_type`, `path`, `effective_date`, `scope`, `limitations` and `documentation_page` describe the edition. `page`, `supporting_pages` and `any_of` record sources and alternative paths.
- **Historical decisions** — `member_id`, `provider_npi`, `encounter_id`, `plan_id`, `service_code`, `policy_id`, `policy_version` and `urgency` restore context. `received_at`, `due_at`, `turnaround_minutes`, `requested_units`, `approved_units`, `reason`, `criterion_ids` and `case_evidence` support audit and reporting. The dataset guide explains embedded evidence and nullable denial reasons.

The root README documents `service_type`. The remaining extension inventory above has yet to be consolidated into that README as requested on p. 5.

## Recheck from the repository root

```sh
backend/.venv/bin/python -B scripts/verify_fixtures.py
backend/.venv/bin/python -B dataset/verify_cohort.py
backend/.venv/bin/python -B dataset/fax_packets/build.py --output dataset/fax_packets/packets --verify
backend/.venv/bin/python -B dataset/pa_requests/build.py --output dataset/pa_requests/generated --verify
backend/.venv/bin/python -B dataset/historical_decisions/generate.py --verify
(cd backend && .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/evals/test_dataset_audit.py)
```

The last five checks require their respective inputs. Use the [dataset index](../../dataset/README.md) for prerequisites and [synthetic policy guide](../../dataset/synthetic_policies/README.md) for the label audit. Only the synthetic policy and evaluation files ship with the generators and guides. Git does not include the full cohort, MTSamples, CMS originals, generated FAX and PA batches or decision CSV. Reproduction requires supplying these sources and building faxes before submissions. The fax guide specifies macOS fonts. No regeneration, Apple Vision pilot run, external download, model call or fresh stack startup was performed in this check.

A dry run of the [Makefile](../../Makefile) targets confirmed that `make setup` provisions Qwen and all-minilm. The paid startup path configures OpenAI for generation. The base Compose configuration omits the [MedCPT overlay](../../ops/medcpt.compose.yaml). Reproducing the reviewed retrieval setup additionally requires the retrieval build extra and three matching local checkpoints. The generic `make quality` target uses `evals.run_quality`. The paid CI gate uses `evals.release_openai`. Keep the two measurements separate.
