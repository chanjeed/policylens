#!/usr/bin/env bash
# Stream the fixture loader into the running API, including older demo images.
set -euo pipefail
fail() { echo "$*" >&2; exit 1; }
endpoint=${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}')}
[[ $endpoint == unix://* ]] || fail "Use a local Docker socket."
export DOCKER_HOST="$endpoint"
unset DOCKER_CONTEXT
containers=$(docker ps --format '{{.Names}} {{.Ports}}')
api=$(awk '$1 ~ /^policylens.*[-_]api([-_][0-9]+|-reviewers(-ollama)?)?$/ && /127[.]0[.]0[.]1:8000->8000\/tcp/ {print $1}' <<<"$containers")
[[ -n $api && $api != *$'\n'* ]] || fail "Expected one local PolicyLens API on 127.0.0.1:8000."
case "$1" in
    seed-all|reset-all)
        # Both loaders must run in the same API process and database transaction.
        COPYFILE_DISABLE=1 tar -cf - scripts/review_demo.py scripts/policy_demo.py dataset/synthetic_policies/Training-MRI.pdf |
            docker exec -i "$api" python -B -c '
import runpy, sys, tarfile, tempfile
with tempfile.TemporaryDirectory() as root:
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as files:
        files.extractall(root, filter="data")
    sys.path.insert(0, root + "/scripts")
    runpy.run_module("review_demo", run_name="__main__")
' "$1"
        exit
        ;;
    policy-status|policy-seed|policy-reset)
        # Send the source PDF separately so the running image needs no rebuild.
        loader=$(cat scripts/policy_demo.py)
        exec docker exec -i "$api" python -B -c "$loader" "${1#policy-}" < dataset/synthetic_policies/Training-MRI.pdf
        ;;
esac

run_demo() {
    docker exec -i "$api" python -B - "$@" < scripts/review_demo.py
}

if [[ $1 != replace ]]; then
    run_demo "$1"
    exit
fi

[[ ${CONFIRM:-} =~ ^[1-9][0-9]*$ ]] || fail "Check make demo-status, then set CONFIRM to the number of cases to replace."
db=$(awk '$1 ~ /^policylens.*[-_]db([-_][0-9]+)?$/ {print $1}' <<<"$containers")
[[ -n $db && $db != *$'\n'* ]] || fail "Expected one local PolicyLens database."
ip=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$db")
[[ -n $ip && $(docker exec "$api" getent hosts db | awk '{print $1}') == "$ip" ]] || fail "Database address mismatch."
stamp=$(run_demo snapshot "$CONFIRM")
[[ $stamp =~ ^[a-f0-9]{64}$ ]] || fail "Could not verify the case snapshot."
umask 077
mkdir -p .artifacts/demo-backups
archive=$(mktemp -d .artifacts/demo-backups/review.XXXXXXXX)/cases.dump
docker exec "$db" pg_dump -U policylens -d policylens -Fc --data-only --strict-names \
    -t cases -t documents -t analyses -t jobs -t decisions -t feedback_candidates \
    -t reviewer_notes -t information_requests -t submissions > "$archive"
docker exec -i "$db" pg_restore --file=/dev/null < "$archive"
echo "Verified case backup: $archive"
run_demo replace "$CONFIRM" "$stamp"
