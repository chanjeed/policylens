# Security recheck | 20 December 2026 UTC

**Historical result before [runtime hardening](runtime-hardening.md).** Eleven high findings blocked this build. Trivy still reports 97 high and 2 critical rows across 42 advisories. The [OpenVEX review](../../ops/rebuild-20261220.openvex.json) classifies 88 rows as unaffected for the exact build and deployment below. The [inventory](trivy-rebuild.csv) retains all findings and their dispositions. A single advisory can affect several packages or images.

## Recheck after VEX

| Image | Raw | Critical excluded | High excluded | High under investigation | Gate exit |
| --- | ---: | ---: | ---: | ---: | ---: |
| API | 89 | 1 | 78 | 10 | 1 |
| Frontend | 10 | 1 | 8 | 1 | 1 |
| Total | 99 | 2 | 86 | 11 | Blocked |

Trivy returned 10 for each image, indicating findings. The second scan reproduced the original package URLs, installed versions, advisory IDs and severities. The [matcher](../../ops/check_vex.py) applied only exact image, Debian package URL and CVE matches. The frontend lockfile had zero high or critical findings. Twelve [matcher and promotion tests](../../ops/test_vex.py) passed, including rejection of a changed image pair, Compose input, overlay or architecture. The historical OpenVEX file and the staging promotion allowlist remain unchanged.

### Critical findings

**API · [CVE-2026-6653](https://security-tracker.debian.org/tracker/CVE-2026-6653) · vulnerable code cannot be controlled by the submitter.** Debian marks the installed Trixie libxml2 package vulnerable. Its upstream code is based on 2.9.14 despite the 2.12.7 prefix. The issue concerns XML internal subset parsing. The package remains installed.

1. The [document reader](../../backend/app/libs/ocr.py) and [fax field reader](../../backend/app/services/documents/fax_fields.py) render pages to PNG. They pass a worker-created path or standard input to Tesseract. No submitted language, configuration path or archive name is passed to the OCR command.
2. The image inventory and dynamic linker observations show Tesseract linked to libarchive and libarchive linked to libxml2. Neither pdfinfo nor pdftoppm linked libxml2. No Python libxml2 binding or lxml was found. The [source review](m20-security.md) was checked against Tesseract 5.5.0 and libarchive 3.7.4 again. Tesseract constructs the dictionary path in `tessedit.cpp` lines 81–91 and attempts archive loading in `tessdatamanager.cpp` lines 59–104. The libarchive XML reader is used for XAR metadata. The format checks in `archive_read_support_format_xar.c` lines 498 and 556 require XAR magic before parsing.
3. The English dictionary started with `18000000`, and the orientation dictionary with `0b000000`. Neither matched `78617221` (XAR). The English dictionary SHA-256 was `7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2`. Both dictionaries and their parents were owned by root with no group or other write access. No TESSDATA override was present.

The isolated OCR check matched 18/18 fields across three synthetic fax packets. Linker bindings confirm dependencies. They cannot prove execution of a function or universal input safety. The disposition relies on the fixed dictionary input and format checks. Reassess if the service gains archive ingestion, XML processing, user-selectable dictionaries or writable model paths.

**Frontend · [CVE-2023-45853](https://security-tracker.debian.org/tracker/CVE-2023-45853) · vulnerable code absent.** Debian states that Bookworm's zlib source does not build the affected MiniZip component. The installed zlib1g file list contains libz and documentation. No MiniZip package or file was found. Neither libz nor the Node binary contained the affected function name. The Debian package build decision is the primary evidence. Reassess if another dependency introduces MiniZip.

### High findings

The [OpenVEX statements](../../ops/rebuild-20261220.openvex.json) give the specific precondition and evidence for each advisory. Inspections used the pinned images with networking disabled, read-only root filesystems and temporary scratch space.

- **Missing components.** Package contents and executable inventories distinguished the shipped libraries from absent programs such as krb5kdc, tpm2daemon, systemd-homed, tiffcrop and dpkg-source.
- **Restricted inputs.** Tesseract uses the protected dictionaries above. The Debian Expat linkage was through Fontconfig, with 47 configuration files checked, no configuration overrides and no writable resolved configuration files for the service. Python pyexpat did not dynamically link the flagged Debian library.
- **Execution paths.** Application commands do not invoke GNU gzip, infocmp or nsenter. The reviewed deployment uses PostgreSQL and has no SQLite FTS5, session import or recovery workflow. The OCR utilities consume local files or standard input without X display access or Negotiate-authenticated connection pooling. The root-owned fstab contained no authorized mount entries.

**Still under investigation**

| Advisory | Blocking rows | Evidence gap and owner |
| --- | ---: | --- |
| [CVE-2026-76642](https://security-tracker.debian.org/tracker/CVE-2026-76642) | 9 API | The mount executable is setuid root. No configured mount entries or external helpers were observed. Platform should verify the privileged post-hook behavior on helper failure or remove the unnecessary privilege in a new image. |
| [CVE-2026-54369](https://security-tracker.debian.org/tracker/CVE-2026-54369) | 1 API, 1 frontend | The libraries remain available. A non-root service alone cannot rule out all privileged ACL calls on mutable paths. Security and Platform should assess privileged callers and optional bind mounts, including the fax inbox. |

The review covers the default non-root services, trusted mounts and the paired [Compose](../../compose.yaml) and [MedCPT](../../ops/medcpt.compose.yaml) files. The verifier checks the files and image IDs. It does not inspect live overrides. Reassess before changing users, privileges, mounts, commands, external configuration or model sources. No exploit testing, clinical evaluation or database connection was required for this review.

## Secret detection

Gitleaks 8.30.1 reported the same five matches in the 173-commit history and in the extracted source archive with default rules. They came from commit `b13fc458f9ca3f14f47ebb45daf93cb60c6adcae` in [the CI run record](p0-08-runs.json), lines 38, 90, 142, 228 and 353. Each line records the API image ID followed by two identical manifest checksums. These are public build identifiers.

The [configuration](../../.gitleaks.toml) extends the default rules. Its only exception requires the generic API key rule, that exact path and the entire literal line including all three digests. The history and archive scans each returned zero findings. A separate control detected all four variations tested, including a changed digest, extra trailing text, a changed adjacent line and the original text in another file. An identical copy in that same file would match the exception again.

## Image comparison

Both pairs were scanned with Trivy 0.77.0 and advisory database v2 updated at 19:07 UTC on 20 December. The scan used Docker images, offline vulnerability checks, HIGH and CRITICAL severity and no ignore file. The comparison below shows raw counts before VEX. The [release gate](../../ops/check_release.sh) requires zero remaining blocking rows.

| Image | High | Critical | Distinct advisories | Rows with a listed fix |
| --- | ---: | ---: | ---: | ---: |
| Previous API | 90 | 1 | 41 | 2 |
| Rebuilt API | 88 | 1 | 40 | 0 |
| Previous frontend | 9 | 1 | 7 | 0 |
| Rebuilt frontend | 9 | 1 | 7 | 0 |

The rebuild removed two high findings for CVE-2026-150246 in the API packages `login.defs` and `passwd`. No new package and advisory pairs appeared. All 99 remaining rows were Debian packages. The critical findings affect `libxml2` (CVE-2026-6653) in the API and `zlib1g` (CVE-2023-45853) in the frontend. The scanner listed no fixed versions for the remaining findings. Exploitability in these images has not been established.

The older pair used tag `review-reuse-1220-r3`. Its results differ from the [initial scan](browser-gates.md) with the 13 December database. The comparison above holds the database constant. The production dependency scan of the frontend lockfile returned zero high or critical findings. Blank fix versions indicate that the scanner listed no fixed release.

## Build identity

The local Linux arm64 builds used the source in the archive, refreshed base images, the retrieval extra for the API and the frozen pnpm lockfile for the frontend. The frontend runtime stage was rebuilt without its layer cache. The new API image passed 36 access and privacy checks with networking disabled and in-memory SQLite. All 10 VEX unit tests passed. No database service was started. This check did not run a paid evaluation, hosted CI or promotion.

| Image | Local Docker image ID |
| --- | --- |
| Previous API | `sha256:839d622bcaca3b8bb6c9ad5c3b470a0294c0eb52155cc8dc71bad2db8a1401a5` |
| Rebuilt API | `sha256:36adfb60fb786d94c8a3ec4b3e3525dcc455c52c24ca3a20291152b03a5cfd98` |
| Previous frontend | `sha256:207aaecc55e2b1c5c2ba6b97ffb948eced717f50072809fa3353b0386d5ce19d` |
| Rebuilt frontend | `sha256:87ca3f4e4879e023b6e7b177529389afe614c3cd944c2c63926f88489545b53c` |

The platform owner should review the affected packages and rescan a rebuilt pair. Security review is required before applying any new VEX decision. The current release remains on hold.
