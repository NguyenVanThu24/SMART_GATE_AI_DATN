from evidence import create_evidence
"""Gate cycle API client - MQTT hardware."""

import json
import math
import uuid
import urllib.request
import urllib.error
from urllib.parse import urlsplit, urlunsplit

from config import API_URL, API_KEY, GATE_ID


def build_cycle_url():
    parts = urlsplit(API_URL)

    if parts.scheme not in ("http", "https"):
        raise ValueError("Invalid API scheme")

    if not parts.hostname:
        raise ValueError("Missing API hostname")

    if not parts.path.rstrip("/").endswith("/ai/detect"):
        raise ValueError("Invalid detection API path")

    path = parts.path.rstrip("/").rsplit("/", 1)[0]

    return urlunsplit((
        parts.scheme,
        parts.netloc,
        path + "/gate-cycle",
        "",
        ""
    ))


GATE_CYCLE_URL = build_cycle_url()
GATE_API_TIMEOUT = 8.0


def request_json(url, payload=None):
    if not API_KEY:
        raise RuntimeError("Missing AI API key")

    request = urllib.request.Request(
        url,
        data=(
            json.dumps(payload).encode("utf-8")
            if payload is not None else None
        ),
        headers={
            "Content-Type": "application/json",
            "x-api-key": API_KEY
        },
        method="POST" if payload is not None else "GET"
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=GATE_API_TIMEOUT
        ) as response:
            result = json.load(response)

    except urllib.error.HTTPError as e:
        body = e.read(2048).decode(
            "utf-8", errors="replace"
        )

        print(
            f"[GATE API ERROR] HTTP {e.code}: {body}",
            flush=True
        )
        raise

    if not isinstance(result, dict):
        raise RuntimeError("Invalid API response")

    if result.get("mode") != "mqtt":
        raise RuntimeError("Unexpected backend mode")

    if result.get("authorization_simulated") is not False:
        raise RuntimeError("Unexpected authorization mode")

    return result


def get_gate_status():
    result = request_json(
        GATE_CYCLE_URL + "/status"
    )

    if result.get("hardware_enabled") is not True:
        raise RuntimeError("Hardware mode is not enabled")

    if result.get("gate_id") != int(GATE_ID):
        raise RuntimeError("Unexpected gate ID")

    return result


def send_gate_event(event, confidence=None):
    action = event.get("action")

    if action not in ("open", "close"):
        raise ValueError("Invalid gate action")

    cycle_id = str(uuid.UUID(event["cycle_id"]))

    payload = {
        "gate_id": int(GATE_ID),
        "cycle_id": cycle_id,
        "action": action
    }

    if action == "open":
        plate = event.get("plate")

        if not isinstance(plate, str) or not plate.strip():
            raise ValueError("Missing plate")

        if (
            isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not math.isfinite(confidence)
            or not 0 <= confidence <= 100
        ):
            raise ValueError("Invalid confidence")

        payload["plate"] = plate
        payload["confidence"] = round(confidence, 2)

        frame = event.get("_evidence_frame")
        box = event.get("_evidence_box")

        if frame is not None and box is not None:
            try:
                images = create_evidence(frame, box)
                candidate = {**payload, **images}

                if len(json.dumps(candidate).encode("utf-8")) <= 4 * 1024 * 1024:
                    payload.update(images)
                else:
                    print("[GATE EVIDENCE] IMAGE TOO LARGE", flush=True)

            except Exception as exc:
                print("[GATE EVIDENCE ERROR]", str(exc), flush=True)

    # No automatic retry for gate commands.
    result = request_json(
        GATE_CYCLE_URL,
        payload
    )

    if result.get("hardware_executed") is not (result.get("success") is True):
        raise RuntimeError("Unexpected hardware execution")

    if result.get("cycle_id") != cycle_id:
        raise RuntimeError("Cycle ID mismatch")

    if result.get("success") is True:
        expected = (
            "OPEN" if action == "open"
            else "COMPLETED"
        )

        if result.get("state") != expected:
            raise RuntimeError("Unexpected ACK state")

        if (
            action == "open"
            and result.get("result") != "allowed"
        ):
            raise RuntimeError("Authorization mismatch")

    elif result.get("success") is False:
        if (
            action != "open"
            or result.get("state") != "IDLE"
            or result.get("result") not in ("denied", "pending")
        ):
            raise RuntimeError("Invalid rejection response")

        print(
            "[GATE AUTHORIZATION]",
            result.get("result"),
            "| Cycle:", cycle_id,
            flush=True
        )

    else:
        raise RuntimeError("Invalid success flag")

    return result
