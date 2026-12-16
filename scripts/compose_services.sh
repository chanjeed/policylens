# Sourced by local demo and smoke commands from the repository root.
endpoint=${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}')}
if [[ $endpoint != unix://* ]]; then
    echo "Use a local Docker socket." >&2
    exit 1
fi
export DOCKER_HOST="$endpoint"
unset DOCKER_CONTEXT
read -r -a compose_command <<< "${COMPOSE_COMMAND:-docker compose}"

compose_service_id() {
    local id
    id=$("${compose_command[@]}" ps --status running -q "$1") || return 1
    if [[ ! $id =~ ^[0-9a-f]{12,64}$ ]]; then
        echo "Expected one running Compose service instance for $1. Check make status." >&2
        return 1
    fi
    printf '%s\n' "$id"
}

compose_loopback_port() {
    local id binding
    id=$(compose_service_id "$1") || return 1
    binding=$(docker port "$id" "$2/tcp") || return 1
    if [[ ! $binding =~ ^127\.0\.0\.1:([0-9]+)$ ]]; then
        echo "Expected one loopback port for Compose service $1." >&2
        return 1
    fi
    printf '%s\n' "${BASH_REMATCH[1]}"
}
