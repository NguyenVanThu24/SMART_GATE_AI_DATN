#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"

cd "$ROOT"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;36m'
NC='\033[0m'

dc() {
    docker compose --env-file "$HOME/SMART_GATE_SECRETS/production/production.env" --profile ai \
        -f "$ROOT/docker-compose.yml" \
        -f "$ROOT/compose.smartgate.override.yaml" \
        -f "$ROOT/compose.smartgate.ai.yaml" \
        -f "$ROOT/compose.security.yaml" \
        "$@"
}

banner() {
    echo
    echo -e "${BLUE}==========================================${NC}"
    echo -e "${BLUE}       SMART GATE AI - CONTROL CENTER${NC}"
    echo -e "${BLUE}==========================================${NC}"
    echo
}

check_docker() {
    if ! docker info >/dev/null 2>&1; then
        echo -e "${RED}Docker Engine is not running.${NC}"
        echo "Start Docker Desktop or Docker Engine first."
        exit 1
    fi
}

open_web() {
    echo "Website: http://localhost:5173"

    if command -v explorer.exe >/dev/null 2>&1; then
        explorer.exe "http://localhost:5173" \
            >/dev/null 2>&1 || true
    elif command -v xdg-open >/dev/null 2>&1; then
        xdg-open "http://localhost:5173" \
            >/dev/null 2>&1 || true
    fi
}

check_http() {
    local name="$1"
    local url="$2"

    if curl --max-time 5 -fsS "$url" >/dev/null 2>&1; then
        echo -e "${GREEN}[PASS]${NC} $name"
    else
        echo -e "${RED}[FAIL]${NC} $name"
        return 1
    fi
}

check_ai() {
    docker exec smartgate_server node -e '
    fetch("http://smartgate_ai:5000/health", {
        signal: AbortSignal.timeout(5000)
    })
    .then(async r => {
        if (!r.ok) process.exit(1);
        const data = await r.json();

        console.log("[PASS] AI Engine HTTP");

        console.log(
            "Camera:",
            data.camera_connected === true
                ? "CONNECTED" : "OFFLINE"
        );

        console.log(
            "AI Processing:",
            data.ai_processing_fresh === true
                ? "ACTIVE" : "NOT READY"
        );

        console.log(
            "Auto Gate:",
            data.auto_gate_enabled === false
                ? "DISABLED" : "CHECK REQUIRED"
        );

        console.log(
            "AI Events:",
            data.ai_send_events === false
                ? "DISABLED" : "CHECK REQUIRED"
        );

        if (
            process.argv[1] === "strict" &&
            (
                data.camera_connected !== true ||
                data.ai_processing_fresh !== true ||
                data.auto_gate_enabled !== false ||
                data.ai_send_events !== false
            )
        ) {
            process.exit(1);
        }
    })
    .catch(() => process.exit(1));
    ' "${1:-normal}"
}

show_status() {
    echo "===== CONTAINER STATUS ====="

    for C in smartgate_db smartgate_server \
        smartgate_frontend smartgate_ai \
        smartgate_mqtt smartgate_pma; do

        docker inspect "$C" --format \
        '{{.Name}} | {{.State.Status}} | {{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}}' \
        2>/dev/null || echo "$C | NOT FOUND"

    done

    echo
    echo "===== SERVICE HEALTH ====="

    check_http "Backend API" \
        "http://localhost:3000/health" || true

    check_http "Frontend Website" \
        "http://localhost:5173" || true

    check_http "phpMyAdmin" \
        "http://localhost:8081" || true

    check_ai || echo -e "${RED}[FAIL] AI Engine${NC}"

    echo
    echo "===== RESOURCE USAGE ====="

    docker stats --no-stream \
        --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}'

    echo
    echo "===== ACCESS URLS ====="
    echo "Website:    http://localhost:5173"
    echo "Backend:    http://localhost:3000"
    echo "phpMyAdmin: http://localhost:8081"
    echo "AI Engine:  Docker internal network"
}

start_web_only() {
    check_docker

    echo "===== START WEB SERVICES ====="

    dc up -d --no-build --wait --wait-timeout 180 \
        db mqtt server frontend phpmyadmin

    check_http "Backend API" \
        "http://localhost:3000/health"

    check_http "Frontend Website" \
        "http://localhost:5173"

    echo "WEB SERVICES READY"
    echo "AI Engine was not started by this command."

    open_web
}

network_preflight() {
    local PS="/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"

    echo "===== NETWORK PREFLIGHT ====="

    "$PS" -NoProfile -ExecutionPolicy Bypass \
        -File 'C:\SmartGate\smartgate-network.ps1' -Verify

    if [ -n "$(docker ps -q)" ]; then
        echo "Running containers detected."
        echo "Checking current AI configuration without changing it."

        python3 "$ROOT/scripts/network/ai_runtime_sync.py"

        "$PS" -NoProfile -ExecutionPolicy Bypass \
            -File 'C:\SmartGate\export-network.ps1' -Discover

        local result
        result="$(python3 "$ROOT/scripts/network/camera_resolver.py")" || return 1
        printf '%s\n' "$result"

        if ! grep -Fxq "CAMERA IP: UNCHANGED" <<< "$result"; then
            echo "Stop Smart Gate services and run network synchronization."
            return 1
        fi

        echo "Camera configuration must be synchronized offline if IP changed."
    else
        "$PS" -NoProfile -ExecutionPolicy Bypass \
            -File 'C:\SmartGate\export-network.ps1' -Discover

        bash "$ROOT/scripts/network/sync_ai.sh"
    fi
}

start_system() {
    check_docker
    network_preflight

    echo "===== START COMPOSE SERVICES ====="

    dc up -d --no-build --wait --wait-timeout 180 \
        db mqtt server frontend phpmyadmin

    echo "===== START AI ENGINE ====="

    dc up -d --no-build --no-deps ai

    echo "===== WAIT FOR AI ENGINE ====="

    READY=0

    for i in $(seq 1 45); do
        if check_ai strict 2>/dev/null; then
            READY=1
            break
        fi
        sleep 2
    done

    if [ "$READY" -ne 1 ]; then
        echo -e "${RED}AI Engine startup timeout.${NC}"
        exit 1
    fi

    echo "===== VERIFY SERVICES ====="

    check_http "Backend API" \
        "http://localhost:3000/health"

    check_http "Frontend Website" \
        "http://localhost:5173"

    check_http "phpMyAdmin" \
        "http://localhost:8081"

    if [ -n "$(docker port smartgate_ai)" ]; then
        echo -e "${RED}AI port is unexpectedly published.${NC}"
        exit 1
    fi

    echo -e "${GREEN}SMART GATE AI IS READY${NC}"

    open_web
}

stop_system() {
    check_docker

    echo "===== STOP AI ENGINE ====="
    dc stop -t 30 ai

    echo "===== STOP COMPOSE SERVICES ====="
    dc stop -t 30 frontend server phpmyadmin mqtt db

    echo -e "${GREEN}System stopped. Data preserved.${NC}"
}

banner

case "${1:-status}" in

    web)
        start_web_only
        ;;

    start)
        start_system
        ;;

    stop)
        stop_system
        ;;

    restart)
        stop_system
        start_system
        ;;

    network)
        check_docker

        if [ -n "$(docker ps -q)" ]; then
            echo "Stop containers before network synchronization."
            exit 1
        fi

        PS="/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"

        "$PS" -NoProfile -ExecutionPolicy Bypass \
            -File 'C:\SmartGate\export-network.ps1' -Discover

        "$PS" -NoProfile -ExecutionPolicy Bypass \
            -File 'C:\SmartGate\smartgate-network.ps1'

        bash "$ROOT/scripts/network/sync_ai.sh"
        ;;

    watchdog)
        bash "$ROOT/scripts/watchdog.sh" "${2:---once}"
        ;;

    status)
        check_docker
        show_status
        ;;

    logs)
        check_docker
        echo "===== BACKEND LOGS ====="
        docker logs --tail 30 smartgate_server 2>&1

        echo
        echo "===== AI LOGS ====="
        docker logs --tail 30 smartgate_ai 2>&1 \
            | sed -E 's#rtsp://[^[:space:]]+#rtsp://[REDACTED]#g'
        ;;

    backup)
        check_docker
        bash "$ROOT/scripts/backup.sh"
        ;;

    open)
        open_web
        ;;

    *)
        echo "Usage:"
        echo "  smartgate.sh web"
        echo "  smartgate.sh start"
        echo "  smartgate.sh stop"
        echo "  smartgate.sh restart"
        echo "  smartgate.sh network"
        echo "  smartgate.sh status"
        echo "  smartgate.sh watchdog --once"
        echo "  smartgate.sh watchdog --monitor"
        echo "  smartgate.sh logs"
        echo "  smartgate.sh backup"
        echo "  smartgate.sh open"
        exit 1
        ;;
esac
