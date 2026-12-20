#!/usr/bin/env bash
# Stream the fixture loader into the running API, including older demo images.
set -euo pipefail
source scripts/compose_services.sh
fail() {
    echo "$1" >&2
    exit 1
}

api=$(compose_service_id api)
run_all() {
    # Both loaders must run in the same API process and database transaction.
    COPYFILE_DISABLE=1 tar -cf - scripts/review_demo.py scripts/policy_demo.py dataset/synthetic_policies/Training-MRI.pdf |
        docker exec -i "$api" python -B -c '
import runpy, sys, tarfile, tempfile
with tempfile.TemporaryDirectory() as root:
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as files:
        files.extractall(root, filter="data")
    sys.path.insert(0, root + "/scripts")
    runpy.run_module("review_demo", run_name="__main__")
' "$@"
}

case "$1" in
    seed-all)
        run_all "$1"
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

if [[ $1 != replace && $1 != reset-all && $1 != rebalance && $1 != demo-migrate ]]; then
    run_demo "$1"
    exit
fi

if [[ $1 == replace && ! ${CONFIRM:-} =~ ^[1-9][0-9]*$ ]]; then
    fail "Check make demo-status, then set CONFIRM to the number of cases to replace."
fi
db=$(compose_service_id db)
ip=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$db")
[[ -n $ip && $(docker exec "$api" getent hosts db | awk '{print $1}') == "$ip" ]] || fail "Database address mismatch."
if [[ $1 == reset-all || $1 == rebalance || $1 == demo-migrate ]]; then
    if [[ $1 == reset-all ]]; then
        echo "Replacing ALL cases with four demos and deleting ALL policy editions except published SYN-001 through SYN-011."
    fi
    result=$(run_demo snapshot)
    count=${result%%:*}
    stamp=${result#*:}
    [[ $count =~ ^[0-9]+$ ]] || fail "Could not verify the case count."
else
    stamp=$(run_demo snapshot "$CONFIRM")
fi
[[ $stamp =~ ^[a-f0-9]{64}$ ]] || fail "Could not verify the case snapshot."
umask 077
mkdir -p .artifacts/demo-backups
backup_dir=$(mktemp -d .artifacts/demo-backups/review.XXXXXXXX)
archive="$backup_dir/cases.dump"
tables=(-t case_number_counter -t cases -t documents -t analyses -t jobs -t decisions -t feedback_candidates
        -t reviewer_notes -t information_requests -t submissions)
if [[ $1 == reset-all ]]; then
    archive="$backup_dir/cases-and-policies.dump"
    tables+=(-t policy_versions -t policy_chunks)
fi
docker exec "$db" pg_dump -U policylens -d policylens -Fc --data-only --strict-names \
    "${tables[@]}" > "$archive"
docker exec -i "$db" pg_restore --file=/dev/null < "$archive"
echo "Verified backup: $archive"
if [[ $1 == reset-all ]]; then
    run_all reset-all "$count" "$stamp"
elif [[ $1 == rebalance || $1 == demo-migrate ]]; then
    run_demo "$1" "$count" "$stamp"
else
    run_demo replace "$CONFIRM" "$stamp"
fi
