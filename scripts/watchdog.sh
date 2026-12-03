#!/usr/bin/env bash
set -euo pipefail

INTERVAL=30

RECOVERY_ENABLED=false
declare -A FAILURES
declare -A ATTEMPTS
declare -A LAST_RECOVERY

recover_service() {
    local name="$1"

    [ "$RECOVERY_ENABLED" = true ] || return 0

    case "$name" in
        smartgate_frontend|smartgate_pma)
            ;;
        *)
            echo "[SAFE HOLD] $name requires manual review"
            return 0
            ;;
    esac

    FAILURES[$name]=$(( ${FAILURES[$name]:-0} + 1 ))

    if [ "${FAILURES[$name]}" -lt 3 ]; then
        return 0
    fi

    local now
    now="$(date +%s)"

    if [ "${ATTEMPTS[$name]:-0}" -ge 2 ]; then
        echo "[SAFE HOLD] Recovery limit reached: $name"
        return 0
    fi

    if [ "$((now - ${LAST_RECOVERY[$name]:-0}))" -lt 300 ]; then
        return 0
    fi

    if [ "$(docker inspect "$name" --format         '{{.State.Status}} {{.State.Health.Status}}'         2>/dev/null)" != "running unhealthy" ]; then
        return 0
    fi

    LAST_RECOVERY[$name]="$now"
    ATTEMPTS[$name]=$(( ${ATTEMPTS[$name]:-0} + 1 ))
    FAILURES[$name]=0

    echo "[RECOVERY] Restarting $name"

    if docker restart -t 20 "$name" >/dev/null; then
        echo "[RECOVERY] Restart requested: $name"
    else
        echo "[WARNING] Recovery failed: $name"
    fi
}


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
                FAILURES[$name]=0
                ;;
            starting)
                echo "[WAIT] $name starting"
                ;;
            unhealthy)
                echo "[WARNING] $name unhealthy"
                recover_service "$name"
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
    --recover)
        RECOVERY_ENABLED=true
        while true; do
            check_services
            sleep "$INTERVAL"
        done
        ;;
    --monitor)
        while true; do
            check_services
            sleep "$INTERVAL"
        done
        ;;
    *)
        echo "Usage: watchdog.sh --once | --monitor | --recover"
        exit 1
        ;;
esac
