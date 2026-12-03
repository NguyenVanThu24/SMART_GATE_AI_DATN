#!/usr/bin/env python3

import argparse
import json
import os
import subprocess
import tempfile
import ipaddress

from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from camera_discovery import find_camera
from network_manager import check_tcp

ROOT = Path(__file__).resolve().parents[2]
ENV = ROOT / "backend/ai-core/.env"
SHARED = Path("/mnt/c/SmartGate")

CAMERA_MAC = "2C-CC-7A-2C-05-F8"


def read_json(name):
    return json.loads(
        (SHARED / name).read_text(encoding="utf-8-sig")
    )


def replace_host(url, host):
    ipaddress.IPv4Address(host)

    parts = urlsplit(url)

    if parts.scheme != "rtsp" or not parts.hostname:
        raise ValueError("Invalid RTSP configuration")

    auth = ""

    if "@" in parts.netloc:
        auth = parts.netloc.rsplit("@", 1)[0] + "@"

    port = f":{parts.port}" if parts.port else ""

    return urlunsplit(
        parts._replace(netloc=auth + host + port)
    )


def verify_rtsp(url):
    try:
        result = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-hide_banner",
                "-loglevel", "error",
                "-rtsp_transport", "tcp",
                "-i", url,
                "-map", "0:v:0",
                "-frames:v", "15",
                "-progress", "pipe:1",
                "-nostats",
                "-f", "null", "-"
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=20
        )

        frames = [
            int(line.split("=", 1)[1].strip())
            for line in result.stdout.splitlines()
            if line.startswith("frame=")
        ]

        return (
            result.returncode == 0
            and max(frames, default=0) >= 15
        )

    except (subprocess.TimeoutExpired, OSError):
        return False


def atomic_write(path, content):
    fd, name = tempfile.mkstemp(
        dir=path.parent,
        prefix=".network-"
    )

    try:
        with os.fdopen(fd, "w") as f:
            f.write(content)

        os.chmod(name, 0o600)
        os.replace(name, path)

    finally:
        if os.path.exists(name):
            os.unlink(name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    network = read_json("network.json")
    neighbors = read_json("neighbors.json")

    if network["ssid"] != "SMART_GATE_AI":
        raise SystemExit("Unexpected Wi-Fi network")

    exported = datetime.fromisoformat(
        network["exported_at"].replace("Z", "+00:00")
    )

    age = (
        datetime.now(timezone.utc) - exported
    ).total_seconds()

    if not 0 <= age <= 300:
        raise SystemExit("Network export expired. Export again.")

    subnet = ipaddress.IPv4Network(
        network["subnet"], strict=False
    )

    print("HOTSPOT SUBNET:", subnet)

    candidate = find_camera(
        neighbors, CAMERA_MAC, str(subnet)
    )

    if not candidate:
        raise SystemExit("Camera not discovered")

    lines = ENV.read_text().splitlines(keepends=True)

    indexes = [
        i for i, line in enumerate(lines)
        if line.strip().startswith("RTSP_URL=")
    ]

    if len(indexes) != 1:
        raise SystemExit("Expected exactly one RTSP_URL")

    index = indexes[0]

    old_url = lines[index].split("=", 1)[1].strip()
    old_url = old_url.strip("'\"")

    old_host = urlsplit(old_url).hostname
    new_url = replace_host(old_url, candidate)

    print("CONFIGURED IP:", old_host)
    print("DISCOVERED IP:", candidate)

    if not check_tcp(candidate, urlsplit(new_url).port or 554):
        raise SystemExit("Camera TCP unreachable")

    if not verify_rtsp(new_url):
        raise SystemExit("RTSP verification failed")

    print("RTSP VIDEO VERIFICATION: PASS")

    if old_host == candidate:
        print("CAMERA IP: UNCHANGED")
        return

    if not args.apply:
        print("CAMERA IP CHANGE DETECTED")
        print("CHECK MODE: NO CHANGES")
        return

    running = subprocess.check_output(
        ["docker", "ps", "-q"], text=True
    ).strip()

    if running:
        raise SystemExit("Stop Docker containers before applying")

    lines[index] = "RTSP_URL=" + new_url + "\n"

    atomic_write(ENV, "".join(lines))

    print("CAMERA CONFIG UPDATED")
    print("AI CONTAINER UPDATE STILL REQUIRED")


if __name__ == "__main__":
    main()
