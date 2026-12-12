# Synthetic coverage policies

This evaluation dataset uses one fictional plan, Demo Health Plan (`DEMO-HEALTH`). It contains 20 LLM-drafted policy PDFs and 200 labelled cases, with ten cases per policy. Each policy has three baseline cases. Lumbar MRI also has a case for its alternative coverage pathway and a case with a missing supporting document. The first ten services correspond to the ten CMS policy PDFs in the adjacent `lcd_pdf` directory. The remaining ten are related services. All policy IDs, service codes, case IDs, rules and clinical notes in this directory are synthetic. The documents are intended for software evaluation.

- `policies.json` contains the editable source rules and evidence examples.
- `pdf/` contains the 20 policy PDFs.
- `policy_manifest.json` connects policy criteria to PDF pages and provides service codes, plan, version, effective date, scope and limitations for indexing. For the 19 short policies, coverage criteria are on page 1, with coding and documentation guidance on page 2. The 10-page lumbar MRI policy places criteria C1, C2, and C3 on pages 3, 4, and 7, respectively. Its alternative evidence pathway is on page 5 and its limitations are on page 6. The manifest links the C2 rule to the alternative pathway page.
- `evaluation/labelled_cases.json` contains 200 cases and their expected recommendations, criterion outcomes and evidence citations. Attachment paths are relative to the `synthetic_policies` directory. A citation is null when no relevant passage is present. Some unclear results cite conflicting or out-of-episode evidence.
- `evaluation/attachments/` contains one synthetic clinical attachment per case.

Run `python3 dataset/synthetic_policies/build.py` from the repository root to rebuild with `reportlab` and `pypdf` available. Use `--pilot` to regenerate and check the ten lumbar MRI cases without rebuilding the full JSON.

## Evaluation coverage

Variants A–C cover positive, contradictory, and absent clinical observations. D and E are lumbar MRI cases for the alternative pathway and missing documentation. Variants F–L add a request mismatch, a missing request, conflicting observations, an explicitly absent document, a multi-page packet, and evidence that belongs to a different episode. K uses separate pages for each citation. The lumbar MRI K packet contains eight pages.

The 200 cases cover the 20 synthetic policies and meet the assignment's dataset-count target. The CMS originals have no gold labels in this set. Labels are derived from the synthetic rules and have no clinician sign-off.
