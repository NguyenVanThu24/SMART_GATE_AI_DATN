#!/usr/bin/env python3

import argparse
import ipaddress
import json
import re

from network_manager import get_camera_config, check_tcp


def normalize_mac(value):
    mac = re.sub(r"[:-]", "", str(value)).lower()

    if not re.fullmatch(r"[0-9a-f]{12}", mac):
        raise ValueError("Invalid MAC address")

    return mac


def find_camera(neighbors, camera_mac, subnet):
    target = normalize_mac(camera_mac)
    network = ipaddress.IPv4Network(subnet, strict=False)
    matches = set()

    for item in neighbors:
        try:
            mac = normalize_mac(item["LinkLayerAddress"])
            ip = ipaddress.IPv4Address(item["IPAddress"])

            if mac != target:
                continue

            if ip not in network:
                continue

            if item.get("State") not in ("Reachable", "Stale", "Delay", "Probe"):
                continue

            matches.add(str(ip))

        except (ValueError, KeyError, TypeError):
            continue

    if len(matches) > 1:
        raise RuntimeError("Multiple camera addresses found")

    return next(iter(matches), None)


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--neighbors", required=True)
    parser.add_argument("--mac", required=True)
    parser.add_argument("--subnet", required=True)

    args = parser.parse_args()

    with open(args.neighbors, encoding="utf-8-sig") as f:
        neighbors = json.load(f)

    if isinstance(neighbors, dict):
        neighbors = [neighbors]

    camera = get_camera_config()

    if not camera:
        raise SystemExit("Camera configuration not found")

    candidate = find_camera(
        neighbors,
        args.mac,
        args.subnet
    )

    print("Configured IP:", camera["host"])

    if not candidate:
        print("Discovery: CAMERA NOT FOUND")
        return

    print("Discovered IP:", candidate)

    if not check_tcp(candidate, camera["port"]):
        print("RTSP TCP: UNREACHABLE")
        return

    print("RTSP TCP: REACHABLE")

    if candidate != camera["host"]:
        print("Status: CAMERA IP CHANGED")
    else:
        print("Status: CAMERA IP MATCHED")

    print("RTSP authentication: NOT VERIFIED")
    print("Configuration changes: NONE")


if __name__ == "__main__":
    main()
