# Synthetic coverage policies

This evaluation dataset uses one fictional plan, Demo Health Plan (`DEMO-HEALTH`). It contains 20 LLM-drafted policy PDFs and 200 labelled cases, with ten cases per policy. Each policy has three baseline cases. Lumbar MRI also has a case for its alternative coverage pathway and a case with a missing supporting document. The first ten services correspond to the ten CMS policy PDFs in the adjacent `lcd_pdf` directory. The remaining ten are related services. All policy IDs, service codes, case IDs, rules and clinical notes in this directory are synthetic. The documents are intended for software evaluation.

- `policies.json` contains the editable source rules and evidence examples.
- `pdf/` contains the 20 policy PDFs.
- `policy_manifest.json` connects policy criteria to PDF pages and provides service codes, plan, version, effective date, scope and limitations for indexing. For the 19 short policies, coverage criteria are on page 1, with coding and documentation guidance on page 2. The 10-page lumbar MRI policy places criteria C1, C2, and C3 on pages 3, 4, and 7, respectively. Its alternative evidence pathway is on page 5 and its limitations are on page 6. The manifest links the C2 rule to the alternative pathway page.
- `evaluation/labelled_cases.json` contains 200 cases and their expected recommendations, criterion outcomes and evidence citations. Attachment paths are relative to the `synthetic_policies` directory. A citation is null when no relevant passage is present. Some unclear results cite conflicting or out-of-episode evidence.
- `evaluation/attachments/` contains one synthetic clinical attachment per case.

Run `python3 dataset/synthetic_policies/build.py` from the repository root to rebuild with `reportlab` and `pypdf` available. Use `--pilot` to regenerate and check the ten lumbar MRI cases without rebuilding the full JSON.

## Audit and challenge set (2026-12-15)

The current baseline contains 36 approve and 164 pend recommendations. Of 600 criteria, 408 are met, 98 not met and 94 unclear. There are 560 cited passages and 40 unclear results with no citation. All cases use DEMO-HEALTH version 1 policies. Clinical review is pending.

After [Phase 4](../../backend/evals/phase4-20261215.md), ten C2 labels changed from met to unclear. A requested service or attachment name alone cannot supply a missing clinical detail. The original PDFs and citations are unchanged.

| Cases | Missing evidence | Newly pending |
|---|---|---|
| SYN-006-F/G/J/K | The completed study is unnamed. The observation does not link the result to a sleep study. | 006-K |
| SYN-011-A/F/G/J/K | Persistent difficulty reaching overhead is documented without identifying the affected shoulder. | 011-A/K |
| SYN-019-A | The garment fitting note gives no body site for the circumference measurements. | 019-A |

The Phase 4 report used 40 approvals in the baseline and 10 in the edge set. Keep these historical scores separate from evaluations using the revised labels. Of the four newly pending cases, the stored Phase 4 predictions approved 011-A and held the other three for review. The shoulder policy now has no baseline approval example.

Six labels were revised against the evidence in the original PDFs before measurement. Prior scores using the original 41 approvals are not directly comparable.

| Case IDs | Evidence | Revised labels |
| --- | --- | --- |
| CASE-SYN-012-F/G | The surgeon explicitly requests fusion at L5-S1. Only F also denies a request. | F C1 unclear due to conflict across the C1 and C2 quotes. G C1 met using the same passage as C2. G now approves. |
| CASE-SYN-001-F/G/K | Seven weeks of care are recorded. The packet lists a conservative care summary but does not link that duration to conservative care. | C2 unclear for all three. K now pends. |
| CASE-SYN-020-A | The note does not attribute difficulty reading the oven setting to reduced vision. | C2 unclear. A now pends. |

[Edge cases](evaluation/edge_cases.json) cover SYN-001 through SYN-005. Each has six clinical variations (including thresholds, negation or ambiguity), a misfiled observation, a withdrawn request, a document confirmed absent and a document with uncertain receipt. Each is a single synthetic PDF. The 50 cases have 10 approve and 40 pend labels, with 110 met, 20 not met and 20 unclear criteria. These are development examples without clinical sign-off.

From the repository root, generate the edge files with `backend/.venv/bin/python dataset/synthetic_policies/build_edges.py`. From `backend/`, run `.venv/bin/python -m pytest -q tests/evals/test_dataset_audit.py` to audit both sets. In the configured evaluation environment, use `python -m evals.run_quality --edge --search-mode fts` for the separate challenge report. The default release gate remains at 200 cases.

## Policy metadata extraction

| Difficulty | Files | First-page metadata |
| --- | --- | --- |
| Easy | All 20 PDFs in `variants/easy/` | Separate lines for Policy Title, Policy ID, Version, Plan ID and Service Code |
| Medium | 19 two-page originals in `pdf/` (SYN-002 through SYN-020) | A title and a compact policy information line |
| Hard | Ten-page lumbar MRI original in `pdf/` (SYN-001) | A title and a compact policy record with an expanded edition qualifier |

Run `python3 dataset/synthetic_policies/build.py --easy` to rebuild only the easy copies. Each uses the original filename, policy identity, criteria and page numbering. For example, the easy cataract policy contains these lines.

```text
Policy Title: Cataract Extraction
Policy ID: SYN-002
Version: 1
Plan ID: DEMO-HEALTH
Service Code: SYN-SVC-002
```

Each easy PDF marks every coverage rule with `Criterion:` followed by one sentence.
For example, `Criterion: The clinician's note expressly requests Cataract Extraction.`
The label identifies the rule even when a page contains no criterion ID. Explanations and
references to other rules remain unlabelled. The manifest continues to reference the originals.
Use the copies as alternative inputs for the same 20 policies and 200 cases.

## Unlabelled coverage rules

Run `python3 dataset/synthetic_policies/build.py --unlabelled` to rebuild the 20 PDFs in
`variants/unlabelled/`. These copies keep the easy metadata header and the same 60 rule
sentences on their original pages. The headings are “Requested service”, “Clinical evidence”
and “Supporting document”. Guidance and cross-references use descriptive wording throughout,
including the lumbar MRI alternative pathway on page 5. No rule IDs or occurrences of
“criterion” or “criteria” appear in the PDF text.

## Evaluation coverage

From `backend/`, run `python -m evals.run_synthetic_criteria --policy SYN-001 --policy SYN-002`
with a configured local Ollama service to check unlabelled extraction. Omit the policy filters
for all 20 policies or add `--variant easy` for the labelled set. The script compares the
exact text and page of each extracted rule against the manifest after inference. It counts
duplicate or unrelated passages as extra and does not write drafts.

Variants A–C cover positive, contradictory, and absent clinical observations. D and E are lumbar MRI cases for the alternative pathway and missing documentation. Variants F–L add a request mismatch, a missing request, conflicting observations, an explicitly absent document, a multi-page packet, and evidence that belongs to a different episode. K uses separate pages for each citation. The lumbar MRI K packet contains eight pages.

The 200 cases cover the 20 synthetic policies and meet the assignment's dataset-count target. The CMS originals have no gold labels in this set. Labels are derived from the synthetic rules and have no clinician sign-off.
