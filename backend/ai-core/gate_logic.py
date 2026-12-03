"""Gate state machine - dry run, no hardware commands."""

import math
from uuid import uuid4


class GateLogic:

    def __init__(self, open_line, close_line,
                 direction="up", clear_time=2.0):

        if direction not in ("up", "down", "left", "right"):
            raise ValueError("Invalid direction")

        if not math.isfinite(clear_time) or clear_time <= 0:
            raise ValueError("Invalid clear time")

        self.open_line = open_line
        self.close_line = close_line
        self.direction = direction
        self.clear_time = clear_time

        self.state = "WAITING"
        self.active_id = None
        self.cycle_id = None
        self.plate = None
        self.clear_since = None
        self.previous = {}
        self.last_time = None
        self.frame_size = None
        self.vehicle_events = []
        self.crossing_ids = {}

    def event(self, action):
        return {
            "action": action,
            "cycle_id": self.cycle_id,
            "vehicle_track_id": self.active_id,
            "plate": self.plate,
            "state": self.state
        }

    def hold(self):
        self.clear_since = None
        self.previous.clear()
        self.crossing_ids.clear()
        self.vehicle_events.clear()

        if self.state != "WAITING":
            if self.state != "HOLD":
                print(
                    "[GATE HOLD]",
                    "previous_state=", self.state,
                    "active_id=", self.active_id,
                    flush=True
                )
            self.state = "HOLD"

    def acknowledge(self, cycle_id, action, success):
        if cycle_id != self.cycle_id:
            return False

        if action == "open" and self.state == "REQUEST_OPEN":
            self.state = "PASSING" if success else "DENIED"
            return True

        if action == "close" and self.state == "REQUEST_CLOSE":
            if success:
                self.state = "WAITING"
                self.active_id = None
                self.cycle_id = None
                self.plate = None
                self.clear_since = None
                self.previous.clear()
            else:
                self.state = "HOLD"

            return True

        return False

    def update(self, vehicles, width, height, now,
               camera_ok=True):

        self.vehicle_events = []

        # Reject invalid or interrupted observations.
        if not camera_ok or not math.isfinite(now):
            self.hold()
            self.last_time = None
            return None

        if self.last_time is not None:
            gap = now - self.last_time

            if gap <= 0:
                return None

            if gap > 1.0:
                self.hold()

        self.last_time = now

        size = (width, height)

        if self.frame_size not in (None, size):
            self.hold()

        self.frame_size = size

        # Determine travel side from configured direction.
        vector = {
            "up": (0, -1),
            "down": (0, 1),
            "left": (-1, 0),
            "right": (1, 0)
        }[self.direction]

        def distances(line, box):
            p1, p2 = line.pixel_points(width, height)
            dx = p2[0] - p1[0]
            dy = p2[1] - p1[1]

            dot = -dy * vector[0] + dx * vector[1]

            if abs(dot) < 1e-6:
                raise ValueError("Invalid line direction")

            sign = 1 if dot < 0 else -1

            return [
                d * sign for d in
                line.box_distances(box, width, height)
            ]

        def inside_span(line, box):
            p1, p2 = line.pixel_points(width, height)
            dx = p2[0] - p1[0]
            dy = p2[1] - p1[1]
            length2 = dx * dx + dy * dy

            if length2 == 0:
                return False

            x1, y1, x2, y2 = box

            projections = [
                ((x-p1[0])*dx + (y-p1[1])*dy) / length2
                for x, y in [
                    (x1, y1), (x1, y2),
                    (x2, y1), (x2, y2)
                ]
            ]

            return min(projections) >= 0 and max(projections) <= 1

        observations = {}

        for v in vehicles:
            tid = v["track_id"]

            if tid in observations:
                self.hold()
                return None

            box = v["box"]

            observations[tid] = {
                "vehicle": v,
                "open": distances(self.open_line, box),
                "close": distances(self.close_line, box),
                "span": inside_span(self.open_line, box)
                        and inside_span(self.close_line, box)
            }

        previous = self.previous
        self.previous = observations

        # Record crossings independently of barrier state.
        for tid in list(self.crossing_ids):
            if tid not in observations:
                del self.crossing_ids[tid]

        for tid, item in observations.items():
            old = previous.get(tid)
            v = item["vehicle"]

            if old is None or tid in self.crossing_ids:
                continue

            if not item["span"] or not old["span"]:
                continue

            if v.get("direction") != self.direction:
                continue

            old_center = sum(old["open"]) / 4
            new_center = sum(item["open"]) / 4

            if old_center > 3 and new_center <= 3:
                self.crossing_ids[tid] = {
                    "event_id": str(uuid4()),
                    "recorded": False,
                    "cycle_requested": False,
                    "plate": None
                }

        for tid, entry in self.crossing_ids.items():
            v = observations[tid]["vehicle"]

            if entry["recorded"]:
                continue

            if not v.get("plate_verified") or not v.get("plate"):
                continue

            if entry["plate"] is None:
                entry["plate"] = v["plate"]

            if entry["plate"] != v["plate"]:
                continue

            self.vehicle_events.append({
                "event_id": entry["event_id"],
                "vehicle_track_id": tid,
                "plate": entry["plate"]
            })

        if self.state == "DENIED":
            if self.active_id not in observations and not observations:
                self.state = "WAITING"
                self.active_id = None
                self.cycle_id = None
                self.plate = None
                self.clear_since = None
                self.previous.clear()
                print("[GATE DENIED] READY FOR NEXT VEHICLE", flush=True)
            return None

        if self.state == "HOLD":
            return None

        # Never treat disappearance of the active car as clearance.
        if self.state != "WAITING":
            if self.active_id not in observations:
                print(
                    "[GATE LOST TRACK]",
                    "active_id=", self.active_id,
                    "visible_ids=", list(observations),
                    flush=True
                )
                self.hold()
                return None

        if self.state == "WAITING":

            if now - getattr(self, "_debug_time", 0) >= 1.0:
                self._debug_time = now

                print(
                    "[GATE DEBUG]",
                    "vehicles=", len(vehicles),
                    "frame=", (width, height),
                    flush=True
                )

                for tid, item in observations.items():
                    v = item["vehicle"]
                    old = previous.get(tid)

                    print(
                        "[GATE VEHICLE]",
                        "id=", tid,
                        "plate=", v.get("plate"),
                        "verified=", v.get("plate_verified"),
                        "ocr=", v.get("ocr_score"),
                        "direction=", v.get("direction"),
                        "span=", item["span"],
                        "box=", v.get("box"),
                        "open_min=", round(min(item["open"]), 1),
                        "open_max=", round(max(item["open"]), 1),
                        "close_min=", round(min(item["close"]), 1),
                        "prev_open_min=",
                        round(min(old["open"]), 1) if old else None,
                        flush=True
                    )

            candidates = []

            for tid, item in observations.items():

                v = item["vehicle"]
                old = previous.get(tid)

                if old is None:
                    continue

                if not item["span"] or not old["span"]:
                    continue

                if v.get("direction") != self.direction:
                    continue

                if not v.get("plate_verified") or not v.get("plate"):
                    continue

                # Signed distance of vehicle center.
                old_center = sum(old["open"]) / 4
                new_center = sum(item["open"]) / 4

                # Center touches or crosses the green line.
                # Check current vehicle center position.
                # No requirement to observe the exact crossing frame.
                crossing = self.crossing_ids.get(tid)
                crossed = (
                    crossing is not None
                    and not crossing["cycle_requested"]
                    and crossing["plate"] == v["plate"]
                    and new_center <= 3
                )

                if crossed and min(item["close"]) > 3:

                    print(
                        "[GATE CROSSING]",
                        "id=", tid,
                        "plate=", v["plate"],
                        "old_center=", round(old_center, 1),
                        "new_center=", round(new_center, 1),
                        flush=True
                    )

                    candidates.append((tid, v))

            if len(candidates) == 1 and len(vehicles) == 1:
                tid, v = candidates[0]

                self.active_id = tid
                self.plate = v["plate"]
                self.cycle_id = self.crossing_ids[tid]["event_id"]
                self.crossing_ids[tid]["cycle_requested"] = True
                self.state = "REQUEST_OPEN"

                return self.event("open")

            return None

        if self.state in ("PASSING", "WAIT_CLEAR"):
            active = observations[self.active_id]

            if not active["span"]:
                self.hold()
                return None

            # Entire vehicle must be beyond line 2.
            close_center = sum(active["close"]) / 4
            fully_cleared = close_center <= 3

            # Conservative demo rule: any additional tracked
            # vehicle prevents closing.
            other_vehicle = len(observations) > 1

            if now - getattr(self, "_close_debug", 0) >= 0.5:
                self._close_debug = now
                print(
                    "[GATE RED LINE]",
                    "id=", self.active_id,
                    "distance=", round(close_center, 1),
                    "fully_cleared=", fully_cleared,
                    "other_vehicle=", other_vehicle,
                    "state=", self.state,
                    flush=True
                )

            if not fully_cleared or other_vehicle:
                self.clear_since = None
                self.state = "PASSING"
                return None

            if self.clear_since is None:
                self.clear_since = now
                self.state = "WAIT_CLEAR"
                return None

            if now - self.clear_since >= self.clear_time:
                self.state = "REQUEST_CLOSE"
                return self.event("close")

        return None
