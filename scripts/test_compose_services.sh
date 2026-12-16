#!/usr/bin/env bash
# Offline routing checks. Run from the repository root.
set -euo pipefail
export DOCKER_HOST=unix:///fake COMPOSE_COMMAND="mock_compose --project-name selected"

mock_compose() {
    [[ $* == "--project-name selected ps --status running -q $7" ]] || return 1
    case "$7" in
        api) echo aaaaaaaaaaaa ;;
        frontend) echo bbbbbbbbbbbb ;;
        worker) echo cccccccccccc ;;
        missing) return 0 ;;
        duplicate) printf 'aaaaaaaaaaaa\nbbbbbbbbbbbb\n' ;;
        *) return 1 ;;
    esac
}

docker() {
    case "$*" in
        "port aaaaaaaaaaaa 8000/tcp") echo "127.0.0.1:18000" ;;
        "port bbbbbbbbbbbb 3000/tcp") echo "127.0.0.1:13000" ;;
        "port cccccccccccc 8000/tcp") echo "0.0.0.0:8000" ;;
        "exec -i aaaaaaaaaaaa python -B - reset") echo "demo routed" ;;
        "exec -i cccccccccccc python -") echo "worker routed" ;;
        *) return 1 ;;
    esac
}

python3() {
    [[ $* == "ops/smoke.py --frontend --intake" && $POLICYLENS_API_PORT == 18000 && $POLICYLENS_UI_PORT == 13000 ]]
}

source scripts/compose_services.sh
for service in missing duplicate unknown; do
    if compose_service_id "$service" 2>/dev/null; then exit 1; fi
done
if compose_loopback_port worker 8000 2>/dev/null; then exit 1; fi
(source scripts/review_demo.sh reset)
(source ops/check_stack.sh)
