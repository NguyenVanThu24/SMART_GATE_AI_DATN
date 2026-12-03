#!/usr/bin/env bash

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

if [ -n "$(docker ps -q)" ]; then
    echo "ERROR: Stop running containers first"
    exit 1
fi

dc() {
    docker compose --profile ai \
        -f docker-compose.yml \
        -f compose.smartgate.override.yaml \
        -f compose.smartgate.ai.yaml \
        "$@"
}

echo "===== CAMERA VERIFICATION ====="

python3 scripts/network/camera_resolver.py --apply

echo "===== AI RUNTIME CHECK ====="

result=0
python3 scripts/network/ai_runtime_sync.py || result=$?

case "$result" in
    0)
        echo "AI RUNTIME ALREADY SYNCHRONIZED"
        ;;
    2)
        echo "RECREATING AI CONTAINER"
        dc create --no-build --force-recreate ai
        ;;
    *)
        echo "ERROR: AI RUNTIME CHECK FAILED"
        exit "$result"
        ;;
esac

python3 scripts/network/ai_runtime_sync.py

echo "AI NETWORK SYNCHRONIZATION: PASS"
echo "AI CONTAINER NOT STARTED"
