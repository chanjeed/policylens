# P0-08 release decision | 16 December 2026 IST

**Passed for 00c35e8 on isolated staging.** [Normal run](https://github.com/chanjeed/policylens/actions/runs/49623691270) passed build, functional, security, clinical and promotion. Production was untouched. Later source changes including d2ba50b require their own verification.

## Reconcile the original 94 rows

The [row register](p0-08-49612119546.csv) maps every HIGH or CRITICAL finding in [baseline run 49612119546](https://github.com/chanjeed/policylens/actions/runs/49612119546) to a disposition. There were 41 distinct CVEs. The baseline security ZIP SHA-256 was 9bf19fcda28139dfe34bb402bb62320652e001d055e51185ff43bed4dae97504.

- Four Python findings disappeared after updating Transformers 4.57.6 to 5.27.1. Three baseline rows listed fixes and the fourth had no reported fix. All three MedCPT models loaded offline with PyTorch 2.10.0 CPU. The clinical evaluation exercised them on 200 cases.
- The scanner still reported 81 API and 9 frontend Debian rows (37 CVEs). None listed a fixed version in the original scan. Each role, package URL, CVE and severity matched the baseline. [OpenVEX v6](../../ops/m20.openvex.json) records the reviewed decisions. These are deployment-specific applicability findings. The packages remain installed. No blanket ignore rule or severity reduction was applied.
- The [earlier assessment](m20-security.md) was checked against the reviewed builds. API UID 999 and frontend UID 1000 were confirmed. The OCR code uses fixed PNG rendering and English language data. The dictionary matched SHA-256 7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2, had no XAR header and passed ownership and write-mode checks along with 35 font configuration files. No shared display, user-supplied dictionary or font mount was configured. MedCPT mounts were read-only. The official PostgreSQL path, fixed OCR commands, local resource monitor, network clients and UI changes were checked against the prior scope. The frontend zlib package lists libz and documentation. No MiniZip helper or Archive/Tar.pm was found there.
- The offline Trivy snapshot was dated 2026-12-13 UTC. Refresh the advisory database and repeat assessment before a later release. Reopen decisions for changed packages, permissions, runtime overrides, mounts or input paths. The platform and security owners should track upstream Debian patches. This is not a general finding of safety for arbitrary files or deployments.

## Verification and reproduction

The [workflow](../../.github/workflows/release.yml) used local_arm64 and reviewed_pair on the dedicated host. It rebuilt both services and compared each linux/arm64 manifest before selecting the original pinned image pair. Different attestations can produce different outer index IDs. A mismatched Compose project label stopped [the first attempt](https://github.com/chanjeed/policylens/actions/runs/49619586172) before any paid inference. The runner-built pair was checked separately. The later UI change required a new frontend assessment. Preserve the exact reviewed images on the host. If either is absent or differs, review the new pair before dispatch. The gate checks base and MedCPT Compose hashes, exact image IDs, package URLs and CVEs. Ten gate tests passed.

[Run evidence](p0-08-runs.json) includes job IDs, runner results, image and manifest checks, exit codes, artifact IDs and ZIP hashes. GitHub keeps the raw artifacts for three days. The first four entries share the same reviewed image IDs. Only Makefile and README changed between 7abf37b and 00c35e8. The fifth entry is an earlier successful run with the prior UI.

| Run | Commit | Result |
| --- | --- | --- |
| [49622616599](https://github.com/chanjeed/policylens/actions/runs/49622616599) | 7abf37b | Functional BLOCK, exit 1, promotion skipped |
| [49622931930](https://github.com/chanjeed/policylens/actions/runs/49622931930) | 7abf37b | Security BLOCK, exit 1, promotion skipped |
| [49623259477](https://github.com/chanjeed/policylens/actions/runs/49623259477) | 00c35e8 | Clinical BLOCK, exit 1, promotion skipped |
| [49623691270](https://github.com/chanjeed/policylens/actions/runs/49623691270) | 00c35e8 | All gates and staging smoke passed |
| [49619928797](https://github.com/chanjeed/policylens/actions/runs/49619928797) | de776d6 | Earlier UI, all gates and staging smoke passed |

Use failed_gate separately for each negative control with paid_core disabled. A normal authorized run uses failed_gate=none and paid_core enabled. Never rerun paid checks without reconciling remaining spend. Functional tests passed 34 with one warning. Security passed 27 access and privacy tests. Static, secret and lockfile findings were zero. Clinical passed 65 tests, extraction and 200 synthetic evaluations. Criterion agreement was 598/600, recommendation agreement 200/200, reference citation agreement 560/560 and approval recall 36/36. Unsupported approvals were zero. These synthetic labels lack clinical sign-off. Staging checked the running API and frontend IDs before the intake smoke test.

Estimated API spend was USD 0.03778130 on the baseline, USD 0.02517243 on the first passing run and USD 0.01348078 on the final run. Total USD 0.07643451. These are usage estimates, not an invoice.
