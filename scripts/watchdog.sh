#!/usr/bin/env bash
set -euo pipefail

INTERVAL=30

check_services() {
    echo
    echo "===== WATCHDOG $(date '+%F %T') ====="

    if ! docker info >/dev/null 2>&1; then
        echo "[WARNING] Docker Engine unavailable"
        return 0
    fi

    for name in \
        smartgate_db \
        smartgate_mqtt \
        smartgate_server \
        smartgate_frontend \
        smartgate_pma \
        smartgate_ai
    do
        if ! state="$(docker inspect "$name" \
            --format '{{.State.Status}}' 2>/dev/null)"; then
            echo "[WARNING] $name missing"
            continue
        fi

        if [ "$state" != "running" ]; then
            echo "[STOPPED] $name | $state"
            continue
        fi

        health="$(docker inspect "$name" --format \
            '{{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}}')"

        case "$health" in
            healthy)
                echo "[PASS] $name"
                ;;
            starting)
                echo "[WAIT] $name starting"
                ;;
            unhealthy)
                echo "[WARNING] $name unhealthy"
                ;;
            *)
                echo "[INFO] $name | $health"
                ;;
        esac
    done
}

case "${1:---once}" in
    --once)
        check_services
        ;;
    --monitor)
        while true; do
            check_services
            sleep "$INTERVAL"
        done
        ;;
    *)
        echo "Usage: watchdog.sh --once | --monitor"
        exit 1
        ;;
esac
