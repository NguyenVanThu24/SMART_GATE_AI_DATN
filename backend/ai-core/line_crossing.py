"""Virtual lines: toa do chuan hoa, hien thi va kiem tra hinh hoc."""

import cv2
import math


class VirtualLine:

    def __init__(self, name, x1, y1, x2, y2, color):
        self.name = name
        self.p1 = (float(x1), float(y1))
        self.p2 = (float(x2), float(y2))
        self.color = color

        values = (*self.p1, *self.p2)

        if not all(math.isfinite(v) and 0 <= v <= 1
                   for v in values):
            raise ValueError("Line coordinates must be in [0, 1]")

        if self.p1 == self.p2:
            raise ValueError("Line endpoints must be different")

    def pixel_points(self, width, height):
        return (
            (
                round(self.p1[0] * (width - 1)),
                round(self.p1[1] * (height - 1))
            ),
            (
                round(self.p2[0] * (width - 1)),
                round(self.p2[1] * (height - 1))
            )
        )

    def signed_distance(self, point, width, height):
        (x1, y1), (x2, y2) = self.pixel_points(
            width, height
        )

        px, py = point

        dx = x2 - x1
        dy = y2 - y1

        length = math.hypot(dx, dy)

        if length == 0:
            raise ValueError("Line too short for frame size")

        return (
            dx * (py - y1) - dy * (px - x1)
        ) / length

    def box_distances(self, box, width, height):
        x1, y1, x2, y2 = box

        corners = [
            (x1, y1),
            (x2, y1),
            (x1, y2),
            (x2, y2)
        ]

        return [
            self.signed_distance(p, width, height)
            for p in corners
        ]

    def box_side(self, box, width, height, margin=3):
        distances = self.box_distances(
            box, width, height
        )

        if min(distances) > margin:
            return "positive"

        if max(distances) < -margin:
            return "negative"

        return "touching"

    def draw(self, frame, thickness=3):
        height, width = frame.shape[:2]

        p1, p2 = self.pixel_points(width, height)

        cv2.line(
            frame, p1, p2,
            self.color, thickness, cv2.LINE_AA
        )

        cv2.circle(frame, p1, 5, self.color, -1)
        cv2.circle(frame, p2, 5, self.color, -1)

        cv2.putText(
            frame,
            self.name,
            (p1[0], max(20, p1[1] - 10)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            self.color,
            2,
            cv2.LINE_AA
        )

        return frame


def create_lines():
    from config import (
        LINE_OPEN_X1, LINE_OPEN_Y1,
        LINE_OPEN_X2, LINE_OPEN_Y2,
        LINE_CLOSE_X1, LINE_CLOSE_Y1,
        LINE_CLOSE_X2, LINE_CLOSE_Y2
    )

    open_line = VirtualLine(
        "LINE 1 - OPEN",
        LINE_OPEN_X1, LINE_OPEN_Y1,
        LINE_OPEN_X2, LINE_OPEN_Y2,
        (0, 255, 0)
    )

    close_line = VirtualLine(
        "LINE 2 - CLOSE",
        LINE_CLOSE_X1, LINE_CLOSE_Y1,
        LINE_CLOSE_X2, LINE_CLOSE_Y2,
        (0, 0, 255)
    )

    return open_line, close_line


def draw_lines(frame, lines, thickness=3):
    for line in lines:
        line.draw(frame, thickness)

    return frame
