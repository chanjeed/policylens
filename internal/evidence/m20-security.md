# M20 security checks on Debian

**M20 passed locally on the two tested configurations.** Testing used synthetic data only on Linux arm64. GitHub Actions and staging promotion remain pending.

## Retest with OpenVEX v3 (2026-12-13)

[OpenVEX](../../ops/m20.openvex.json) records 37 distinct CVEs. The [matcher](../../ops/check_vex.py) runs after Trivy. It accepts a `not_affected` disposition only for an exact match on the evaluated compose.yaml SHA-256, paired API and frontend Docker image IDs, service name, Debian package URL including version and architecture, and CVE. Keep original Trivy reports. All other HIGH and CRITICAL findings, matching errors and abnormal scan termination block promotion. VEX excludes the lockfile.

| Tested build | Raw rows | Unaffected | Pending | Privacy and access | Exit code |
| --- | ---: | ---: | ---: | ---: | ---: |
| m20b2 | 90 | 90 | 0 | 12 passed | 0 |
| library-20261213 | 90 | 90 | 0 | 14 passed | 0 |

Trivy returned 81 API and nine frontend rows in each configuration (88 HIGH and two CRITICAL). In v2, 79 rows across 26 CVEs were unaffected. The remaining 11 caused exit code 1. With approval, v3 marked six libxml2 and five Expat CVEs below as `not_affected` solely for the tested configurations. The dispositions for 90 rows across 37 CVEs assess the impact of business inputs. The underlying package vulnerabilities remain.

The review compared OS layers, CVE/package URL/severity tuples, non-root settings, OCR and document input handling across builds. In `library-20261213`, new administrator policy PDFs enter through `backend/app/policy_api.py` and use `read_pdf` in `policy_extraction.py`. Initial loading from `policy_seed.py` uses the same function. The new mount is a read-only PDF seed directory. Dictionary and font settings were unchanged. With only the `m20b2` VEX profile, all 90 `library-20261213` rows remained pending. The latter IDs were then registered separately.

Both configurations passed eight VEX matching tests, Bandit, Gitleaks and lockfile checks. Forced failure after checks with `FAILED_GATE=security` returned BLOCK (exit 1). Normal `FAILED_GATE=none` returned PASS (exit 0). Each configuration reused its dedicated database and network, leaving the demo database untouched.

### Review of 11 XML-related CVEs

The [Debian Security Tracker](https://security-tracker.debian.org/tracker/data/json) listed all 11 as open for Debian 13. Versions were libxml2 `2.12.7+dfsg+really2.9.14-2.1+deb13u3` and Expat `2.9.0-1~deb13u1`. “Next update” indicates `next_point_update` at retrieval. Release dates and fixed versions were unconfirmed. Debian urgency and Trivy severity differ.

| CVE | Relevance to business inputs | Distributor status |
| --- | --- | --- |
| [CVE-2026-6653](https://security-tracker.debian.org/tracker/CVE-2026-6653) | CRITICAL. The fixed dictionary uses a non-XAR format. No path was identified for parsing request-derived DTDs. | open |
| CVE-2026-86138 | Users cannot specify XML names in dictionary archives. | Next update |
| CVE-2026-86140 | No feature passes submitted documents to element formatting during DTD validation. | Next update |
| CVE-2026-86142 | No XPointer expression input or evaluation was identified. | Next update |
| CVE-2026-86143 | Tesseract reads dictionaries without using XAR writing for XML output. | Next update |
| CVE-2026-86144 | No XInclude requests or XML imports from submissions were identified. | Next update |
| CVE-2026-113351 | Fontconfig creates and frees parsers per parse. No reset and reuse was found. | open |
| CVE-2026-115506 | No path was identified from submitted content to entity expansion in Fontconfig settings. | open |
| CVE-2026-117610 | The initialization code reviewed showed no external entity handler registration. | open |
| CVE-2026-118370 | Fontconfig configuration supplies attributes. PDFs are never converted into configuration. | open |
| CVE-2026-137992 | Submitters have no feature to change DTD declarations in Fontconfig configuration. | open |

**Dictionary loading.** The review checked [Tesseract 5.5.0-1](https://deb.debian.org/debian/pool/main/t/tesseract/tesseract_5.5.0-1.dsc) at `src/ccmain/tessedit.cpp:81–91` and `src/ccutil/tessdatamanager.cpp:59–104`. The file passed to libarchive is a language dictionary. [libarchive 3.7.4-4+deb13u1](https://deb.debian.org/debian/pool/main/liba/libarchive/libarchive_3.7.4-4+deb13u1.dsc) detects XAR and reads XML at `libarchive/archive_read_support_format_xar.c:483–517,3171`. Neither English dictionary had an XAR header. Both dictionaries and parent directories were root-owned with no group or other write access. Dictionary SHA-256 was `7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2`. OCR used PNG images rendered with fixed arguments.

**Font settings.** [Fontconfig 2.15.0-2.3](https://deb.debian.org/debian/pool/main/f/fontconfig/fontconfig_2.15.0-2.3.dsc) passes configuration files and related inputs to Expat at `src/fcinit.c:57,89` and `src/fcxml.c:3502–3579,3610–3682`. In both images, all 35 active files listed by `fc-conflist` were root-owned without group or other write access. No dictionary or configuration environment overrides were observed.

**Limitations.** Each read-only, offline container generated three synthetic faxes and processed six pages with OCR. All 18 fields matched. Another 17 text PDF pages loaded successfully. Dynamic linker references cannot prove function execution or arguments. The assessment covers normal inputs and specific source versions. Safety for all PDFs and runtime environments remains unproven. File hashes alone cannot detect runtime overrides. Reassess after introducing dictionaries, settings or external archives, or changing environment variables, mounts or runtime permissions.

## Conditions and changes before VEX

- Any remaining HIGH or CRITICAL finding caused failure regardless of fix availability. Both sides used Trivy 0.77.0 and the same database updated 2026-12-12 13:08 UTC.
- Next.js moved from 16.3.2 to 16.4.6 and sharp from 0.35.4 to 0.35.6. Node.js uses Debian 12 like the build stage, omitting npm and Corepack at runtime. The API pins Python 3.12 on Debian 13. Both images received Debian updates.
- Frontend image and lockfile reports now use separate files. A Trivy failure allows remaining checks to run and fails the gate at the end. Previously it stopped at the first image failure. When both images passed, lockfile results overwrote frontend image results.
- Some privacy tests require PostgreSQL with pgvector. One standalone test failed because the database was down. The fix starts the database and runs migrations in Compose dependency order.

## Results before VEX (2026-12-13)

`FAILED_GATE=none` returned exit 1. Trivy blocked promotion during real checks without forced failure. Bandit (`-ll -ii`) reported no findings or analysis errors. Gitleaks found nothing across 30 commits. All 12 privacy and access tests passed.

| Target | Before | HIGH after | CRITICAL after | Total after | Distinct finding IDs after |
| --- | ---: | ---: | ---: | ---: | ---: |
| API image | 95 | 80 | 1 | 81 | 35 |
| Frontend image | 68 | 8 | 1 | 9 | 6 |
| Frontend lockfile | 8 | 0 | 0 | 0 | 0 |

Counts represent Trivy rows. Avoid summing across targets because one ID can appear in several packages or files. Node.js package findings in the frontend image fell from 43 to zero. The API explicitly installs `gpg` for Poppler to avoid the full GnuPG suite. All remaining rows in both images involved Debian packages without a listed fix in this database.

| Target | CRITICAL | Package | Trivy status | Follow-up |
| --- | --- | --- | --- | --- |
| API | CVE-2026-6653 | libxml2 | affected | Confirmed Tesseract dependency through libarchive. Track Debian 13 fixes and reassess OCR on updated versions. |
| Frontend | CVE-2023-45853 | zlib1g | will_not_fix | Review Debian 12 rationale and included runtime features, then assess supported alternatives. |

Promotion initially remained blocked pending impact review. v3 retains the severity threshold.

The tested `m20b2` image IDs follow.

- API `sha256:597ac7c4c6c6d9ca94146fbc01c4e1dbf221f1a807368317ab7180be9da9f0bc`
- Frontend `sha256:1747c095869fb960ad2ec5deec63d213af813c778cbc83dceb47cd82a3850934`

## Regression checks

Final images passed 28 backend tests (including 12 privacy and access tests), 18 OCR fields, Chromium intake, supplemental submissions and permissions, live analysis citations and PDFs, and two Copilot questions. FastAPI tests emitted one Starlette deprecation warning concerning httpx. The 7B model matched 12/12 criteria and 11/11 expected citations on four synthetic cases A, E, H and D. The full M17 evaluation of 200 cases was not repeated.

Unit tests verified exit codes for normal operation and five simulated failures. Standalone synthetic controls returned BLOCK for `FAILED_GATE=security` and PASS for `none`. These results do not establish a real security gate pass or GitHub promotion.

## Reproducing the VEX decision

Choose a fresh verification project and set the database password through the environment per the [README](../../README.md). Prepare official base images before the build, then pgvector, Bandit, Trivy with its database, and Gitleaks before checking. Run from the repository root.

```sh
export COMPOSE_PROJECT_NAME=policylens-security-check
export POLICYLENS_IMAGE_TAG=m20b2
python3 -m unittest discover -s ops -p test_vex.py
FAILED_GATE=none bash ops/check_release.sh security
```

These instructions require `compose.yaml` from `674cbbb` and the verified `m20b2` images. The `library-20261213` profile covers only the separately verified working tree. See [PROFILES](../../ops/check_vex.py) for the corresponding SHA-256 values. For another build, run `docker compose build api frontend` with a different tag. New IDs remain pending until reassessed. Configurations with overrides or different mounts are out of scope.

Normal runs store original `*-advisories.json` files, dispositions in `api-vex.json` and `frontend-vex.json`, and the exit status in `exit-code.txt` under `.artifacts/evidence/security/`. These isolated runs used `.artifacts/m20-vex/v3-reviewed.HdISGH/` and `.artifacts/m20-vex/v3-library.PuPtfn/`. Forced-failure results moved to `.artifacts/evidence/negative/` before the next run. Base promotion on the actual images and assessed runtime configuration.
