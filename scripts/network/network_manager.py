#!/usr/bin/env python3

import json
import socket
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
AI_ENV = ROOT / "backend/ai-core/.env"


def get_wsl_network():
    raw = subprocess.check_output(
        ["ip", "-j", "-4", "addr", "show", "dev", "eth0"],
        text=True
    )

    interfaces = json.loads(raw)

    for interface in interfaces:
        for addr in interface.get("addr_info", []):
            if addr.get("scope") == "global":
                return {
                    "ip": addr["local"],
                    "prefix": addr["prefixlen"]
                }

    raise RuntimeError("WSL IPv4 not found")


def get_camera_config():
    if not AI_ENV.exists():
        return None

    for line in AI_ENV.read_text().splitlines():
        line = line.strip()

        if line.startswith("RTSP_URL="):
            value = line.split("=", 1)[1]
            value = value.strip().strip("'\"")
            url = urlsplit(value)

            if url.scheme != "rtsp" or not url.hostname:
                return None

            return {
                "host": url.hostname,
                "port": url.port or 554
            }

    return None


def check_tcp(host, port, timeout=3):
    try:
        with socket.create_connection(
            (host, port), timeout=timeout
        ):
            return True
    except OSError:
        return False


def main():
    print("===== SMART GATE NETWORK MANAGER =====")

    network = get_wsl_network()

    print("WSL IP:", network["ip"])
    print("Prefix:", network["prefix"])

    camera = get_camera_config()

    if camera:
        print("Camera IP:", camera["host"])
        print("Camera Port:", camera["port"])

        reachable = check_tcp(
            camera["host"], camera["port"]
        )

        print(
            "Camera TCP:",
            "REACHABLE" if reachable else "UNREACHABLE"
        )
    else:
        print("Camera configuration: NOT FOUND")

    result = subprocess.run(
        ["docker", "info"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )

    print(
        "Docker Engine:",
        "READY" if result.returncode == 0 else "UNAVAILABLE"
    )

    print("Configuration changes: NONE")
    print("Hardware commands: NONE")


if __name__ == "__main__":
    main()
