#!/usr/bin/env bash
# Probe a disposable Linux service container and remove it after success, failure or cancellation.
set -euo pipefail

image=relay-demo:nginx
bind_address=127.0.0.1
debug=false
while (($#)); do
    case "$1" in
    --image | --bind-address)
        if (($# < 2)); then
            printf 'ERROR Missing option value\n' >&2
            exit 2
        fi
        if [[ "$1" == --image ]]; then image=$2; else bind_address=$2; fi
        shift 2
        ;;
    --debug)
        debug=true; shift
        ;;
    --help)
        printf 'Usage: bash tests/services/nginx/test-service.sh [--image IMAGE] [--bind-address IP] [--debug]\n'
        exit 0
        ;;
    *)
        printf 'ERROR Unsupported test option\n' >&2; exit 2
        ;;
    esac
done

# Give cleanup a stable owner even if startup fails before returning a container ID.
name="relay-nginx-test-$$-$RANDOM"
# Preserve the original test status while releasing the owned container.
# -> ret::exit_code (the original status, or failure when owned cleanup fails)
cleanup() {
    local status=$?
    trap - EXIT
    docker logs --tail 100 "$name" >&2 || true
    if docker rm --force "$name" >/dev/null 2>&1; then
        printf 'INFO Linux service cleanup completed\n' >&2
    else
        printf 'ERROR Owned Linux container cleanup failed\n' >&2
        if ((status == 0)); then status=1; fi
    fi
    return "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

printf 'INFO Linux service verification started\n' >&2
docker run --detach --name "$name" --publish "$bind_address::8080" "$image" >/dev/null
base="http://$(docker port "$name" 8080/tcp | head -n 1)"
if $debug; then printf 'DEBUG Probing index, runtime configuration and built assets\n' >&2; fi
page=$(curl --fail --silent --show-error --max-time 5 --retry 10 --retry-delay 1 --retry-max-time 30 --retry-all-errors "$base/")
grep -Fq '<title>Relay Supply | Device Store</title>' <<<"$page"
asset=$(grep -oE '/assets/[^\"]+\.js' <<<"$page" | head -n 1)
curl --fail --silent --show-error --max-time 5 "$base$asset" -o /dev/null
curl --fail --silent --show-error --max-time 5 "$base/relay.svg" -o /dev/null
runtime=$(curl --fail --silent --show-error --max-time 5 "$base/runtime.json")
grep -Eq '"mode"[[:space:]]*:[[:space:]]*"simulated"' <<<"$runtime"
printf 'INFO Linux service verification passed\n' >&2
