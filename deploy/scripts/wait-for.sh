#!/usr/bin/env bash
# wait-for.sh – wait until a TCP host:port is accepting connections.
# Usage: ./wait-for.sh host:port [-- command args...]
set -e

TIMEOUT=${WAIT_FOR_TIMEOUT:-30}
HOST_PORT="$1"; shift
HOST="${HOST_PORT%%:*}"
PORT="${HOST_PORT##*:}"

echo "Waiting for $HOST:$PORT (timeout ${TIMEOUT}s)..."
START=$(date +%s)
while ! nc -z "$HOST" "$PORT" 2>/dev/null; do
    NOW=$(date +%s)
    ELAPSED=$((NOW - START))
    if [ "$ELAPSED" -ge "$TIMEOUT" ]; then
        echo "ERROR: timed out waiting for $HOST:$PORT after ${TIMEOUT}s" >&2
        exit 1
    fi
    sleep 1
done
echo "$HOST:$PORT is ready."

if [ "$#" -gt 0 ]; then
    exec "$@"
fi
