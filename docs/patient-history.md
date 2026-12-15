# Synthetic patient history

This demo uses local Synthea patient and simulated authorization files. The API reads PostgreSQL after import. No CSV files need to be served or bundled in the runtime image.

## Import

From backend, with the intended demo database selected, run the following commands. The root must point to the local dataset directory containing the three files below. For a container, mount the files read-only under the corresponding paths.

~~~sh
python -m alembic upgrade head
python -m app.cli.patient_seed --root ../dataset
python -m app.cli.patient_demo --root ../dataset
~~~

- member_history/csv/patients.csv supplies 2,000 identifiers, first and last names, dates of birth and genders.
- historical_decisions/historical_decisions.csv supplies 20,000 decisions. The import stores the service, timestamp, outcome and recorded reason alongside the decision and member keys.
- pa_requests/generated/manifest.jsonl supplies five optional history-only examples. They do not include submitted documents, trigger analysis, or replace live cases.

Repeat imports should report zero additions. The directory import checks for conflicting IDs. Resolve source or target discrepancies before retrying. Keep the additive tables in place if rolling back the API. Downgrading a populated directory is blocked.

## Verify in the workbench

Sign in as Nurse or Physician. Search for PA-99 and open the case overview. Each example uses a dedicated demo reference and the original receipt time. The patient card shows age at receipt, gender, total and latest five prior decisions. No patient name, birth date or member ID is included in this projection. Cases with no matched member have no card. Intake and Provider cannot view the card.

| Reference | Source request | Expected history before receipt |
|---|---|---|
| PA-99399 | PA-00399 | One approved lumbar MRI |
| PA-99421 | PA-00421 | Matched patient, zero prior decisions |
| PA-99422 | PA-00422 | One denied lumbar MRI |
| PA-99435 | PA-00435 | One partial approval for outpatient physical therapy |
| PA-99498 | PA-00498 | Two approvals |

On PA-99422 ask “Has this patient requested an MRI before?” and “Why was the previous request denied?” Compare the service, decision and reason to the card. Ask “What is this patient's age?” and compare with age at receipt. If OpenAI is enabled, each submission may incur a charge. Only use synthetic data.

Historical decisions are fictional. They do not establish eligibility or determine the current recommendation. The simulation includes future dates, so the service excludes decisions at or after receipt or the current time, whichever is earlier.
