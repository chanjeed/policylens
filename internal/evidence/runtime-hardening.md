# Runtime security review | 20 December 2026 UTC

**The local image gate passed for the reviewed Linux arm64 pair.** Promotion remains on hold. The full release workflow and paid evaluation were not run. The staging allowlist is unchanged.

| Image | Raw HIGH | Raw CRITICAL | Reviewed as not affected | Blocking |
| --- | ---: | ---: | ---: | ---: |
| API | 84 | 1 | 85 | 0 |
| Frontend | 9 | 1 | 10 | 0 |
| Total | 93 | 2 | 95 | 0 |

The [inventory](trivy-hardened.csv) retains 95 package findings across 42 advisories. Trivy 0.77.0 ran offline with the same advisory database as the [previous review](security-recheck.md), updated at 19:07 UTC on 20 December. Both image scans returned 10 for findings without an ignore file. The frontend lockfile returned 0. The [matcher](../../ops/check_vex.py) returned 0 for each image after applying the [OpenVEX assessment](../../ops/hardened-20261220.openvex.json).

## The 11 previously open HIGH findings

- [CVE-2026-76642](https://www.cve.org/CVERecord?id=CVE-2026-76642) accounted for nine API rows. Removing the mount package eliminated one. Eight remain on related util-linux packages. Neither image has mount or umount. No application path invokes privileged mount post-hooks. The runtime manages volumes before starting the application. Essential utilities and libmount remain installed.
- [CVE-2026-54369](https://www.cve.org/CVERecord?id=CVE-2026-54369) accounts for one libacl1 row per image. Removing it would break coreutils, sed and tar, plus libarchive in the OCR pipeline. The risk requires a privileged ACL caller handling a locally replaceable path. No such caller was identified. The [FAX watcher](../../scripts/fax_watcher.py) rejects UID 0, checks regular files, opens with O_NOFOLLOW and moves files without applying ACLs. Use a dedicated inbox writable by its non-root user.

Three previously excluded mount rows also disappeared (CVE-2026-78408, CVE-2026-78409 and CVE-2026-78410). Comparison by role, package URL, installed version, severity and advisory found no additions. The other 85 dispositions retain the [previous rationale](security-recheck.md), including both critical assessments. Package versions apart from mount and aggregate checksums of files under /usr/lib, OCR data and font configuration where present matched the earlier images per role. The remaining libraries still require upstream updates.

## Runtime checks and limits

The [API](../../backend/Dockerfile) and [frontend](../../frontend/Dockerfile) builds cleared setuid and setgid bits on regular files under /usr. Counts fell from 11 to zero in each image. Package audits passed. The rendered [Compose configuration](../../compose.yaml) drops all capabilities and sets no-new-privileges on api, worker, migrate, frontend and fax-watcher. Both isolated images ran with nonzero UIDs, zero capability masks including the bounding set and NoNewPrivs equal to 1.

With external networking disabled, the frontend returned HTTP 200. OCR passed 18 field checks on three synthetic faxes. API, privacy and duplicate tests passed 47 checks with isolated SQLite. The watcher moved a sample into processed after a loopback stub accepted it, skipped a symlink and rejected a separate root invocation. These checks did not exercise a live intake server or PostgreSQL.

| Input | SHA-256 |
| --- | --- |
| API image ID | `f1f8dbe555c2b39743dde35b859543988085df14212324999c71118d03d62d85` |
| Frontend image ID | `17184ac19ae2476e6d35ea6010814d8266eb18b123aa4e01b8c23b5793681d54` |
| Compose | `42877ec1ed72b3b47d2c59b5fac1f932ef79e07cdf7ecddff1ef6f0cf414a6e8` |
| MedCPT overlay | `c30e037ec27f6b38e39922c4ab121a8fba45f4da4e4c5abe6cf7b0aa1757d297` |

The matcher checks both image IDs, both file hashes, role, Debian package URL and CVE. Thirteen [tests](../../ops/test_vex.py) passed, including changed inputs and the previous pair's 11 pending findings. File hashes cannot attest actual runtime settings. Reassess before using overrides, alternate launchers, privileged helpers, new input paths or different images. Other containers and host tools are outside this review.
