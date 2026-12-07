#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
cd "$ROOT"

case "${1:-}" in
    online)
        echo "=== START SMART GATE WEB ==="
        bash "$ROOT/scripts/smartgate.sh" web

        echo "=== START NGINX PRODUCTION ==="
        docker compose \
            -p smartgate-production \
            -f compose.production.yaml \
            up -d --no-build --wait --wait-timeout 60

        echo "=== START CLOUDFLARE TUNNEL ==="
        sudo systemctl start smartgate-tunnel

        echo "=== SMART GATE AI ONLINE ==="
        echo "https://smartgate.nguyenthu.id.vn"
        ;;

    offline)
        sudo systemctl stop smartgate-tunnel
        echo "Internet access disabled"
        echo "Local: http://localhost:8080"
        ;;

    stop)
        sudo systemctl stop smartgate-tunnel

        docker compose \
            -p smartgate-production \
            -f compose.production.yaml stop

        bash "$ROOT/scripts/smartgate.sh" "$@"
        ;;

    status)
        bash "$ROOT/scripts/smartgate.sh" "$@"

        echo
        echo "=== PRODUCTION NGINX ==="
        docker compose \
            -p smartgate-production \
            -f compose.production.yaml ps

        echo
        echo "=== CLOUDFLARE TUNNEL ==="
        systemctl is-active smartgate-tunnel || true
        ;;

    *)
        exec bash "$ROOT/scripts/smartgate.sh" "$@"
        ;;
esac
