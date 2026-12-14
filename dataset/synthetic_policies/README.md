# Synthetic coverage policies

This evaluation dataset uses one fictional plan, Demo Health Plan (`DEMO-HEALTH`). It contains 20 LLM-drafted policy PDFs and 200 labelled cases, with ten cases per policy. Each policy has three baseline cases. Lumbar MRI also has a case for its alternative coverage pathway and a case with a missing supporting document. The first ten services correspond to the ten CMS policy PDFs in the adjacent `lcd_pdf` directory. The remaining ten are related services. All policy IDs, service codes, case IDs, rules and clinical notes in this directory are synthetic. The documents are intended for software evaluation.

- `policies.json` contains the editable source rules and evidence examples.
- `pdf/` contains the 20 policy PDFs.
- `policy_manifest.json` connects policy criteria to PDF pages and provides service codes, plan, version, effective date, scope and limitations for indexing. For the 19 short policies, coverage criteria are on page 1, with coding and documentation guidance on page 2. The 10-page lumbar MRI policy places criteria C1, C2, and C3 on pages 3, 4, and 7, respectively. Its alternative evidence pathway is on page 5 and its limitations are on page 6. The manifest links the C2 rule to the alternative pathway page.
- `evaluation/labelled_cases.json` contains 200 cases and their expected recommendations, criterion outcomes and evidence citations. Attachment paths are relative to the `synthetic_policies` directory. A citation is null when no relevant passage is present. Some unclear results cite conflicting or out-of-episode evidence.
- `evaluation/attachments/` contains one synthetic clinical attachment per case.

Run `python3 dataset/synthetic_policies/build.py` from the repository root to rebuild with `reportlab` and `pypdf` available. Use `--pilot` to regenerate and check the ten lumbar MRI cases without rebuilding the full JSON.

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
