#!/usr/bin/env python3

import json
import subprocess

from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
ENV = ROOT / "backend/ai-core/.env"
CONTAINER = "smartgate_ai"


def read_env(path):
    result = {}

    for line in path.read_text().splitlines():
        line = line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        result[key.strip()] = value.strip().strip("'\"")

    return result


def inspect_container():
    result = subprocess.check_output(
        ["docker", "inspect", CONTAINER],
        text=True
    )

    return json.loads(result)[0]


def main():
    host = read_env(ENV)
    data = inspect_container()

    runtime = dict(
        item.split("=", 1)
        for item in data["Config"]["Env"]
        if "=" in item
    )

    host_url = host.get("RTSP_URL")
    runtime_url = runtime.get("RTSP_URL")

    if not host_url or not runtime_url:
        raise SystemExit("RTSP CONFIGURATION MISSING")

    print("===== AI RUNTIME SYNC =====")
    print("Container:", CONTAINER)
    print("Image:", data["Config"]["Image"])
    print("Running:", data["State"]["Running"])

    print("Host camera:", urlsplit(host_url).hostname)
    print("Runtime camera:", urlsplit(runtime_url).hostname)

    matched = host_url == runtime_url

    print(
        "RTSP SYNC:",
        "MATCHED" if matched else "UPDATE REQUIRED"
    )

    safety_ok = (
        runtime.get("AUTO_GATE_ENABLED") == "false"
        and runtime.get("AI_SEND_EVENTS") == "false"
    )

    print(
        "RUNTIME SAFETY:",
        "EXPLICITLY DISABLED"
        if safety_ok else "UPDATE REQUIRED"
    )

    print("DATA VOLUME:")

    for mount in data["Mounts"]:
        if mount["Destination"] == "/data":
            print(mount.get("Name", mount["Type"]))
            break
    else:
        raise SystemExit("DATA VOLUME MISSING")

    print("CONFIGURATION CHANGES: NONE")

    if not matched or not safety_ok:
        print("RESULT: RUNTIME REDEPLOYMENT REQUIRED")
        return 2

    print("RESULT: RUNTIME CONFIG MATCHED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
