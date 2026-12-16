# Revised C2 instructions and reevaluation of 200 synthetic cases

On December 15, 2026, unsupported approval recommendations remained at 0 and approval recall rose from 23/36 to 35/36 on the same 200 cases. Of 13 previous false holds, 12 resolved and no new ones appeared. Recommendations are distinct from the physician’s final decision.

## Comparison conditions

The baseline run was `c87e188c-16cd-417f-89e3-2078e711e777` and the candidate was `fb26fe1d-738c-4d7b-a6c2-a86328acaa84`. Both are available in the demo under Operations → AI Quality. Both used the synthetic Core 200, PostgreSQL FTS, all-minilm, OpenAI gpt-6-luna and one attempt per case. The dataset version was `8f265d3b9e00e3f87bb27c96e9426e131b26e0c049f8dc3c17d7fcbfcb328437` and the scoring version was 1. API generation completed for all 200 cases in each run, with 0 fallbacks and 0 processing errors. Each run checked generation completion per case and used the standard `measure_run` scorer. The evaluation copy left normal case processing unchanged.

| Metric | Baseline | Candidate |
|---|---:|---:|
| Recommendation agreement | 187/200 | 199/200 |
| Approval recall | 23/36 | 35/36 |
| False holds | 13 | 1 |
| Unsupported approval recommendations | 0 | 0 |
| C2 agreement | 161/200 | 196/200 |
| Agreement across criteria | 545/600 | 595/600 |
| Verified citations for met criteria | 354/354 | 406/406 |
| Reference citation agreement | 558/560 | 560/560 |
| Retrieval Recall@4 | 560/560 | 560/560 |
| P95 (s) | 3.496 | 2.406 |
| Input tokens | 239,236 | 274,836 |
| Output tokens | 22,139 | 20,574 |

There were no comparison warnings. Unit prices were unset, so costs cannot be compared. Input increased by 35,600 tokens. Runtime reflects fluctuations in system load and API response times.

## 11 C2 mismatches among previous false holds

In every case the model returned `unclear`, and validation recorded `unchanged`. All cases pass as `met` in validation tests with explicit reference citations. The top 4 retrieval results included the reference page. In the masked input for 010-K, the policy excerpt on the same page included requirements for other criteria, and the request and clinical findings appeared on separate pages. Possible contributors include confusion over headings or other requirements and difficulty mapping specific activities to abstract requirements. The model’s internal reasons for choosing unclear were not recorded.

The revised instructions distinguish applicable rules from exclusions, recognize findings that continue within the same submission, distinguish measurable goals from completed therapy, and separate explicit enclosure records from simple acknowledgments of receipt. Validation rules, reference labels, retrieval and approval requirements stayed unchanged. Case IDs below omit the CASE-SYN- prefix.

| Case | Evidence to check for C2 | Current outcome |
|---|---|---|
| 002-K, 020-K | Causal link between reduced vision and difficulty with a specific reading task | Met |
| 005-K | Muscle overactivity prevents release of a held object | Met |
| 006-A, 014-A | Findings from completed sleep studies and witnessed events during sleep | Met |
| 007-K | Assessor documented two qualifying resting findings at initial measurement and retest | Still unclear |
| 008-A | Postural problems persist with the current cushion | Met |
| 010-A, 010-K | Mobility goals specify distance or number of steps | Met |
| 016-A, 016-K | Limitations in daily dressing and undressing | Met |

C3 also improved for 010-A and 016-A. Only C3 resolved for 001-A and 001-D, bringing the total to 12 resolved false holds. There were 39 previous C2 mismatches overall, of which 11 involved false holds.

## Remaining mismatches and safety checks

C2 remained unclear for 007-K and 007-G. In 012-F, an explicit denial of a surgery request appeared alongside the surgical site, and C1 and C2 differed from the reference. In 020-A, the model marked C2 as met despite an unclear causal link between reading difficulty and reduced vision. Validation recorded `weak_support`, and `clinical_corroboration_required` kept the case under review. Prior false approvals 006-K, 011-A and 019-A also remained under review. This was a single comparison on synthetic data. Clinical performance and equivalence across models remain unverified.
