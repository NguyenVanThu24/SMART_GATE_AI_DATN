"""Lien ket bien so voi phuong tien theo bounding box."""


def intersection_ratio(plate_box, vehicle_box):
    px1, py1, px2, py2 = plate_box
    vx1, vy1, vx2, vy2 = vehicle_box

    area = max(0, px2 - px1) * max(0, py2 - py1)

    if area <= 0:
        return 0.0

    width = max(0, min(px2, vx2) - max(px1, vx1))
    height = max(0, min(py2, vy2) - max(py1, vy1))

    return width * height / area


def associate_plates(vehicles, plates, min_overlap=0.8):
    """
    Chi nhan bien so va phuong tien quan sat tren cung frame.

    Khong gan neu bien so nam trong nhieu phuong tien.
    Khong gan neu mot xe co nhieu bien so ung vien.
    """

    candidates = {}

    for plate in plates:
        px1, py1, px2, py2 = plate["box"]

        cx = (px1 + px2) / 2
        cy = (py1 + py2) / 2

        matches = []

        for vehicle in vehicles:
            x1, y1, x2, y2 = vehicle["box"]

            if not (x1 <= cx <= x2 and y1 <= cy <= y2):
                continue

            overlap = intersection_ratio(
                plate["box"], vehicle["box"]
            )

            if overlap >= min_overlap:
                matches.append((vehicle, overlap))

        if len(matches) != 1:
            continue

        vehicle, overlap = matches[0]
        vehicle_id = vehicle["track_id"]

        candidates.setdefault(vehicle_id, []).append({
            "vehicle_track_id": vehicle_id,
            "plate_track_id": plate["track_id"],
            "plate": plate["plate"],
            "verified": plate.get("verified", False),
            "ocr_score": plate.get("ocr_score", 0.0),
            "plate_box": plate["box"],
            "vehicle_box": vehicle["box"],
            "association_score": round(overlap, 3)
        })

    results = []

    for items in candidates.values():
        verified = [
            item for item in items
            if item["verified"] is True
        ]

        if len(verified) == 1:
            results.append(verified[0])

        elif not verified and len(items) == 1:
            results.append(items[0])

    return results


def attach_plates(vehicles, plates):
    associations = associate_plates(vehicles, plates)

    by_vehicle = {
        item["vehicle_track_id"]: item
        for item in associations
    }

    results = []

    for vehicle in vehicles:
        item = dict(vehicle)

        match = by_vehicle.get(vehicle["track_id"])

        item["plate"] = match["plate"] if match else None
        item["plate_track_id"] = (
            match["plate_track_id"] if match else None
        )
        item["plate_verified"] = (
            match["verified"] if match else False
        )
        item["ocr_score"] = (
            match["ocr_score"] if match else 0.0
        )
        item["association_score"] = (
            match["association_score"] if match else 0.0
        )

        results.append(item)

    return results
