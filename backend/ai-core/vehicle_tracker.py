import cv2
import time
from collections import deque

from config import CONF_XE
from nhan_dang_xe import khoi_tao_model_xe


VEHICLE_CLASSES = [2, 3, 5, 7]


class VehicleTracker:

    def __init__(self):
        self.model = None
        self.history = {}
        self.last_seen = {}

    def update(self, frame):

        if self.model is None:
            self.model = khoi_tao_model_xe()

        now = time.monotonic()

        result = self.model.track(
            source=frame,
            persist=True,
            tracker="bytetrack.yaml",
            classes=VEHICLE_CLASSES,
            conf=min(CONF_XE, 0.1),
            verbose=False
        )[0]

        vehicles = []

        if result.boxes is not None:
            for box in result.boxes:

                if box.id is None:
                    continue

                track_id = int(box.id.item())
                class_id = int(box.cls.item())
                confidence = float(box.conf.item())

                x1, y1, x2, y2 = map(
                    int, box.xyxy[0].tolist()
                )

                cx = (x1 + x2) // 2
                cy = (y1 + y2) // 2

                center = (cx, cy)

                history = self.history.setdefault(
                    track_id, deque(maxlen=30)
                )

                history.append(center)
                self.last_seen[track_id] = now

                dx = 0
                dy = 0

                if len(history) >= 2:
                    dx = cx - history[0][0]
                    dy = cy - history[0][1]

                direction = "stationary"

                if max(abs(dx), abs(dy)) >= 5:
                    if abs(dy) >= abs(dx):
                        direction = "up" if dy < 0 else "down"
                    else:
                        direction = "left" if dx < 0 else "right"

                vehicles.append({
                    "track_id": track_id,
                    "class_id": class_id,
                    "class_name": result.names[class_id],
                    "confidence": confidence,
                    "box": (x1, y1, x2, y2),
                    "center": center,
                    "top_center": (cx, y1),
                    "bottom_center": (cx, y2),
                    "direction": direction,
                    "last_seen": now,
                    "history": list(history)
                })

        expired = [
            tid for tid, seen in self.last_seen.items()
            if now - seen > 5.0
        ]

        for tid in expired:
            self.history.pop(tid, None)
            self.last_seen.pop(tid, None)

        return vehicles

    def reset(self):

        if self.model is not None:
            predictor = getattr(self.model, "predictor", None)

            for tracker in getattr(predictor, "trackers", []):
                tracker.reset()

        self.history.clear()
        self.last_seen.clear()


def draw_vehicles(frame, vehicles):

    for vehicle in vehicles:

        x1, y1, x2, y2 = vehicle["box"]
        cx, cy = vehicle["center"]

        color = (255, 180, 0)

        label = (
            f'{vehicle["class_name"]} '
            f'ID:{vehicle["track_id"]} '
            f'{vehicle["confidence"]:.2f}'
        )

        cv2.rectangle(
            frame, (x1, y1), (x2, y2), color, 2
        )

        cv2.putText(
            frame,
            label,
            (x1, max(20, y1 - 8)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            color,
            2
        )

        cv2.circle(
            frame, (cx, cy), 4, (0, 255, 255), -1
        )

        history = vehicle["history"]

        for i in range(1, len(history)):
            cv2.line(
                frame,
                history[i - 1],
                history[i],
                color,
                2
            )

    return frame
