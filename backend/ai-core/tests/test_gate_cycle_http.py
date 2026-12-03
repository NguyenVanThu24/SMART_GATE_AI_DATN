"""End-to-end gate cycle test - simulated vehicles, real HTTP."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gate_logic import GateLogic
from line_crossing import create_lines
from gate_api_client import get_gate_status, send_gate_event
from config import LINE_DIRECTION, LINE_CLEAR_TIME


def new_gate():
    return GateLogic(
        *create_lines(),
        direction=LINE_DIRECTION,
        clear_time=LINE_CLEAR_TIME
    )


def car(y1, y2, tid=1, verified=True):
    return {
        "track_id": tid,
        "box": (400, y1, 600, y2),
        "direction": "up",
        "plate": "99A-12345",
        "plate_verified": verified,
        "ocr_score": 0.95
    }


def step(gate, now, vehicles, camera_ok=True):
    return gate.update(
        vehicles, 1000, 1000, now, camera_ok
    )


def dispatch(gate, event, confidence=None):
    try:
        response = send_gate_event(event, confidence)

        accepted = gate.acknowledge(
            event["cycle_id"],
            event["action"],
            response["success"]
        )

        assert accepted
        return response

    except Exception:
        gate.hold()
        raise


assert LINE_DIRECTION == "up"
assert LINE_CLEAR_TIME == 2.0

status = get_gate_status()

assert status["state"] == "IDLE"
assert status["hardware_enabled"] is False
assert status["authorization_simulated"] is True

print("TEST 1 - Backend ready: PASS")

gate = new_gate()

# Xe tien den vach 1.
assert step(gate, 0, [car(850, 950)]) is None
assert gate.state == "WAITING"

print("TEST 2 - Vehicle approaching: PASS")

# Dau xe cham vach 1.
event = step(gate, 0.5, [car(780, 880)])

assert event["action"] == "open"
assert gate.state == "REQUEST_OPEN"

print("TEST 3 - Line 1 crossing: PASS")

# Gui HTTP va nhan ACK.
response = dispatch(gate, event, 95)

assert response["success"] is True
assert gate.state == "PASSING"
assert get_gate_status()["state"] == "OPEN"

print("TEST 4 - Open ACK synchronized: PASS")

# Xe dang di qua barie.
assert step(gate, 1.0, [car(400, 500)]) is None

print("TEST 5 - Vehicle passing: PASS")

# Duoi xe chua vuot het vach 2.
assert step(gate, 1.5, [car(150, 300)]) is None

print("TEST 6 - Partial clearance blocked: PASS")

# Xe da vuot het vach 2.
assert step(gate, 2.0, [car(100, 200)]) is None
assert gate.state == "WAIT_CLEAR"

print("TEST 7 - Full vehicle clearance: PASS")

# Co xe khac trong vung kiem soat.
assert step(gate, 2.5, [
    car(100, 200),
    car(400, 500, tid=2)
]) is None

assert gate.state == "PASSING"

print("TEST 8 - Additional vehicle blocked: PASS")

# Bat dau dem lai thoi gian cho.
for now in [3.0, 3.5, 4.0, 4.5]:
    assert step(gate, now, [car(100, 200)]) is None

assert gate.state == "WAIT_CLEAR"

print("TEST 9 - Clearance timer: PASS")

# Vung trong du 2 giay theo du lieu gia lap.
event = step(gate, 5.0, [car(100, 200)])

assert event["action"] == "close"
assert gate.state == "REQUEST_CLOSE"

print("TEST 10 - Line 2 close request: PASS")

# Gui yeu cau dong va nhan ACK.
response = dispatch(gate, event)

assert response["success"] is True
assert response["state"] == "COMPLETED"
assert gate.state == "WAITING"

print("TEST 11 - Close ACK synchronized: PASS")

# Hai ben tro ve trang thai cho.
status = get_gate_status()

assert status["state"] == "IDLE"
assert status["cycle_id"] is None

print("TEST 12 - Cycle completed: PASS")

# Bien so chua xac nhan.
gate = new_gate()

step(gate, 0, [car(850, 950, verified=False)])

assert step(
    gate, 0.5,
    [car(780, 880, verified=False)]
) is None

print("TEST 13 - Unverified plate blocked: PASS")

# OCR co do tin cay thap.
gate = new_gate()

step(gate, 0, [car(850, 950)])
event = step(gate, 0.5, [car(780, 880)])

response = dispatch(gate, event, 75)

assert response["success"] is False
assert response["result"] == "pending"
assert gate.state == "HOLD"
assert get_gate_status()["state"] == "IDLE"

print("TEST 14 - Low confidence protection: PASS")

print("======================================")
print("GATE CYCLE E2E TEST: 14/14 PASS")
print("VEHICLES: SIMULATED")
print("NETWORK: REAL HTTP")
print("AUTHORIZATION: SIMULATED")
print("HARDWARE: DISABLED")
