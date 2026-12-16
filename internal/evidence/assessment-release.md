# PolicyLens | Submission review, 16 December 2026

**Hold release.** This assessment covers a local working copy based on ad4d325 with uncommitted changes. The original comparison reported that all 445 entries for backend, frontend, ops and scripts matched between the isolated copy and the workspace. It excluded data, root configuration and credentials. The [snapshot record](assessment-performance.md#current-snapshot-and-method) preserves the manifest checksum. The [445-entry manifest](assessment-manifest.txt) matches that checksum. It identifies the historical snapshot, not the current checkout. No accuracy tuning was performed. The official seed pack is pending.

## Assignment page 6 delivery index

| Deliverable | Verification and evidence |
| --- | --- |
| Architecture | Follow intake, trust boundaries, workers and failure paths in the [architecture](../design/architecture.md) and [capacity analysis](assessment-design.md). Scaling is a projection. |
| Decisions | Inspect alternatives and consequences in the [decision records](../adr/) and [production plan](../design/production-plan.md). |
| Prototype scope | [Capability review](assessment-design.md) and [readiness matrix](../readiness.md) distinguish the implementation from proposed production services. Use this review for current gate status. |
| Release notes | See the [December 16 workflow observations](assessment-flow.md) and [privacy tests](assessment-privacy.md). The cross-channel merge failed and one Copilot question timed out. No standalone fax report was supplied for this snapshot. The [M28 walkthrough](m28-walkthrough.md) and [December 15 OCR evaluation](issue-6-ocr.md) cover earlier runs. |
| Residual risks | See the register below. Owners are proposed roles. |
| Exceptions | See the register, [operational limits](assessment-performance.md) and [privacy boundaries](assessment-privacy.md). Unmeasured objectives remain untested. |
| Evidence | [Release and blocked runs](p0-08-release.md), [94-row investigation](p0-08-49612119546.csv), [run records](p0-08-runs.json), and [reported gate counts](#ai-and-security-gates). The raw local results file is unavailable. |
| README | Follow [setup and tests](../../README.md) and check [dataset reproduction limits](assessment-data.md) before a clean rebuild. |

## AI and security gates

The [staging run](https://github.com/chanjeed/policylens/actions/runs/49623691270) for 00c35e8 used MedCPT retrieval and reranking with gpt-6-luna. Synthetic Core scored 598/600 criteria, 200/200 recommendations, 36/36 approval recall, 560/560 gold references and 409/409 valid citations. These denominators measure different outcomes. Clinical generalization and the current working copy remain unverified. Do not pool runs across models or revisions.

For the isolated build, Trivy offline HIGH/CRITICAL image checks followed by ops/check_vex.py returned 81 API and 9 frontend blocking rows. No existing VEX statement applied to these image identities. Rows can share CVEs. A cached database limits freshness. Rebuild a pinned candidate, refresh the scanner database and repeat all gates with evidence tied to those digests.

## Residual risks and exceptions

| Open exposure and reason | Likelihood / impact | Current control | Closure and owner |
| --- | --- | --- | --- |
| OCR errors and uncertain expedited status can delay care | High / high | Intake review and original receipt | Resolve timing policy, measure on official labels and review misses before tuning. Clinical operations |
| Leakage through untested logs or client caches | Possible / high | Masking and role checks | Verify retention, live entity detection and device clearing. Privacy lead |
| Copilot delay or duplicate records under resource contention | High / high | Human review and replay checks | Trace latency, test merge and repeat both questions under controlled load. Application lead |
| Image exposure and source drift | High / high | Promotion blocked | Resolve rows individually and repeat staging. Security lead |
| Synthetic labels and incomplete rebuild evidence | High / high | Separate cohort reports | Rebuild cleanly, validate seed provenance and rerun on the same revision. Evaluation lead |
| Capacity and recovery objectives untested end to end | Possible / high | Queue and recovery drill | Time backlog drain, rollback, dependency outages and sustained peak load. SRE |
| Incomplete operational reporting and live rehearsal | High / medium | Scope matrix and fallback manual | Verify missing metrics and time a complete presentation. Delivery lead |
