#!/usr/bin/env bash
# Run against prebuilt images and preinstalled scanners.
set -Eeuo pipefail

gate="${1:?Specify functional, security, or clinical}"
case "$gate" in
  functional|security|clinical) ;;
  *) printf '%s\n' "Unknown release gate" >&2; exit 2 ;;
esac

evidence=".artifacts/evidence/$gate"
# A stopped Docker daemon can leave partial reports. Keep previous runs outside
# the directory uploaded by the workflow, including their old control markers.
if [[ -d "$evidence" ]]; then
  previous=$(mktemp -d ".artifacts/evidence/previous-$gate.XXXXXX")
  mv "$evidence" "$previous/"
fi
mkdir -p "$evidence"
finish() {
  local result=$?
  printf '%s\n' "$result" > "$evidence/exit-code.txt"
}
trap finish EXIT

# Keep the same assertions on every run. An intentional failure stops this
# gate before expensive checks and is distinguishable from a tool failure.
python3 ops/verify_gate_control.py "$gate" | tee "$evidence/control.txt"

case "$gate" in
  functional)
    python3 scripts/verify_fixtures.py | tee "$evidence/fixtures.txt"
    docker compose up --no-build --pull never -d api frontend
    python3 ops/smoke.py --frontend --intake | tee "$evidence/smoke.txt"
    docker compose exec -T api python -m pytest -q \
      tests/services/cases/test_core.py tests/api/test_api.py | tee "$evidence/tests.txt"
    ;;
  security)
    for scanner in bandit trivy gitleaks; do
      command -v "$scanner" > /dev/null || {
        printf 'Required scanner missing: %s\n' "$scanner" >&2
        exit 1
      }
    done
    python3 -m unittest discover -s ops -p test_vex.py
    bandit -q -r backend/app -ll -ii -f json -o "$evidence/sast.json"
    # Collect both images and the lockfile even when one scan blocks promotion.
    trivy_failed=0
    tag=${POLICYLENS_IMAGE_TAG:-local}
    api_id=$(docker image inspect --format '{{.Id}}' "policylens-api:$tag")
    frontend_id=$(docker image inspect --format '{{.Id}}' "policylens-frontend:$tag")
    for image in api frontend; do
      reference="policylens-$image:$tag"
      raw="$evidence/$image-advisories.json"
      # 10 means findings. Scanner errors must never be treated as VEX decisions.
      scan_exit=0
      trivy image --image-src docker \
        --skip-db-update --skip-java-db-update --offline-scan --disable-telemetry \
        --scanners vuln --severity HIGH,CRITICAL --ignorefile "" --exit-code 10 \
        --format json --output "$raw" "$reference" || scan_exit=$?
      if [[ "$scan_exit" != 0 && "$scan_exit" != 10 ]]; then
        printf 'Trivy failed for %s (exit %s)\n' "$image" "$scan_exit" >&2
        trivy_failed=1
        continue
      fi
      python3 ops/check_vex.py "$image" "$api_id" "$frontend_id" "$raw" "$scan_exit" || trivy_failed=1
    done
    test -f frontend/pnpm-lock.yaml
    trivy fs frontend \
      --skip-db-update --skip-java-db-update --offline-scan --disable-telemetry \
      --scanners vuln --severity HIGH,CRITICAL --ignorefile "" --exit-code 1 \
      --format json --output "$evidence/frontend-lock-advisories.json" || trivy_failed=1
    gitleaks git . --redact=100 --no-banner \
      --report-format json --report-path "$evidence/secrets.json"
    # Use the same Compose file as the VEX check. Privacy tests require migrated pgvector.
    docker compose -f compose.yaml run --rm --pull never --entrypoint python api -m pytest -q -p no:cacheprovider \
      tests/privacy/test_privacy.py tests/api/test_api.py | tee "$evidence/access-and-privacy.txt"
    if (( trivy_failed )); then
      printf '%s\n' "Security gate blocked. Check Trivy reports and scanner logs." >&2
      exit 1
    fi
    ;;
  clinical)
    # Keep the credential off child process environments, logs and disk.
    release_key=""
    if [[ ! -t 0 ]]; then release_key=$(cat); fi
    docker compose up --no-build --pull never -d api
    python3 ops/smoke.py | tee "$evidence/health.txt"
    docker compose exec -T api env -u POLICYLENS_EMBED_BACKEND -u POLICYLENS_RERANKER python -m pytest -q -p no:cacheprovider \
      tests/evals/test_release_openai.py tests/retrieval/test_embedding_switch.py \
      tests/evals/test_quality_report.py tests/evals/test_compare_quality.py \
      tests/test_quality_history.py tests/test_operations.py tests/services/cases/test_core.py \
      tests/api/test_feedback.py tests/evals/test_feedback_quality.py tests/test_feedback_catalog.py \
      | tee "$evidence/decision-safety.txt"
    docker compose exec -T api python -m evals.run_extraction \
      --enforce | tee "$evidence/extraction.json"
    if [[ -z "$release_key" ]]; then
      echo 'Clinical gate requires approved paid_core and OPENAI_API_KEY on first dispatch.' >&2
      exit 1
    fi
    printf '%s' "$release_key" | docker compose exec -T api python -m evals.release_openai \
      | tee "$evidence/quality.json"
    ;;
esac
