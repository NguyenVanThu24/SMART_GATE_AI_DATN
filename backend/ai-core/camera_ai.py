"""Nhan dien bien so va tracking phuong tien."""

from config import BAT_NHAN_DANG_XE
from ocr import BienSoTracker
from plate_association import attach_plates

tracker = BienSoTracker()
vehicle_tracker = None

if BAT_NHAN_DANG_XE:
    from vehicle_tracker import VehicleTracker
    vehicle_tracker = VehicleTracker()


def xu_ly_frame(frame, now):
    vua_xn, _ = tracker.update(frame, now)

    vehicles = []

    if vehicle_tracker is not None:
        vehicles = vehicle_tracker.update(frame)

    ket_qua = tracker.ket_qua()
    ids = {t["id"] for t in vua_xn}
    moi = [k for k in ket_qua if k["track_id"] in ids]

    # Chi lien ket bien so duoc quan sat tren frame hien tai.
    fresh_ids = {
        t["id"]
        for t in tracker.tracks.values()
        if t["last"] == now
    }

    fresh_plates = [
        item for item in ket_qua
        if item["track_id"] in fresh_ids
    ]

    vehicles = attach_plates(vehicles, fresh_plates)

    return ket_qua, moi, vehicles


def reset():
    tracker.reset()

    if vehicle_tracker is not None:
        vehicle_tracker.reset()
