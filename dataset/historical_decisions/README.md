# Historical prior authorization decisions

`historical_decisions.csv` contains 20,000 simulated cases with one final reviewer decision per case. Case IDs start with `PA-HIST-`. Member and encounter IDs cover all patients in the shared [2,000-member Synthea cohort](../member_history/csv/). Provider identifiers use the same synthetic NPI mapping as the intake dataset. The history uses source identifiers for the joins. The service assignment, policy version, findings, decisions, quantities, and timestamps are simulated.

The synthetic history begins on or after the applicable policy effective dates and uses April 1, 2027 UTC as the simulation cutoff. This is a fictional clock for the dataset. Both expedited and standard cases are included. A small share of simulated decisions exceed their deadlines so turnaround reports can be tested.

Approval and denial refer to the complete request. Partial decisions refer to a subset of requested therapy visits. Physician reviewers record all denials and partial approvals. Each decision stores a reason and pipe-delimited criterion IDs. No case represents a clinical quality label or an observed Medicare outcome.

## Decision schema

All seven assignment fields are present. The three recently added fields are encoded as follows.

| Field | CSV representation |
|---|---|
| `criteria_results` | JSON array with one item per policy criterion. Each item has `criterion_id`, `result`, and `citation`. |
| `ai_recommendation` | Simulated pre-decision recommendation, `approve` or `pend_for_review`. |
| `denial_reason` | The policy-specific reason for a denial. An empty CSV cell represents null for other outcomes. |

The extension `case_evidence` stores a JSON object with the synthetic request note, clinical findings, and documentation passage. A citation refers to the same row's case ID and the relevant key in that object. Its excerpt can be checked against that passage. This fixture uses embedded passages as citation sources.

The other extension fields keep the case context (`member_id`, `provider_npi`, `encounter_id`, `plan_id`, `service_code`, `policy_id`, `policy_version`, and `urgency`), timing (`received_at`, `due_at`, and `turnaround_minutes`), quantities (`requested_units` and `approved_units`), and reporting fields (`reason` and `criterion_ids`). For application import, parse `criteria_results` as JSON and convert an empty `denial_reason` to null.

## Rebuild and verify

Run from the project root with Python 3.9 or later and the existing intake generator dependencies (`pypdf` and `reportlab`).

```sh
python3 dataset/historical_decisions/generate.py
python3 dataset/historical_decisions/generate.py --verify
```

The default seed is 42. The generator checks encounter, policy, and criterion references, the effective date, reviewer role, approved units, UTC deadline, and turnaround before replacing the output. Use `--output` for a separate CSV, or `--count` and `--seed` for another fixture.
