import time
import threading
import os

import cv2

cv2.setNumThreads(4)

from flask import Flask, Response, jsonify

from config import (RTSP_URL, JPEG_QUALITY, WEB_WIDTH, WEB_HEIGHT, STREAM_INTERVAL,
                    AI_INTERVAL, CAMERA_RETRY_DELAY, SERVER_HOST, SERVER_PORT)
from camera_ai import xu_ly_frame, reset as reset_tracker
from api_client import gui_bien_so
from config import (
    AI_SEND_EVENTS, LINE_CROSSING_ENABLED,
    LINE_SHOW, LINE_THICKNESS
)
from line_crossing import create_lines, draw_lines
from gate_logic import GateLogic
from gate_worker import GateWorker
from config import LINE_DIRECTION, LINE_CLEAR_TIME

virtual_lines = (
    create_lines() if LINE_CROSSING_ENABLED else ()
)

gate_logic = (
    GateLogic(
        *virtual_lines,
        direction=LINE_DIRECTION,
        clear_time=LINE_CLEAR_TIME
    )
    if virtual_lines else None
)

gate_worker = GateWorker() if gate_logic is not None else None
AUTO_GATE_ENABLED = os.getenv("AUTO_GATE_ENABLED", "false").lower() == "true"

MAX_FRAME_AGE = 1.0

gate_status = {
    "mode": "mqtt",
    "state": "WAITING",
    "last_event": None,
    "last_ack": None,
    "worker_busy": False,
    "last_error": None
}

app = Flask(__name__)

latest_raw = None
latest_frame = None
latest_results = []
latest_vehicles = []
latest_ai_time = 0.0
latest_capture_time = 0.0
camera_session = 0
frame_seq = 0
_log_truoc = None

frame_lock = threading.Lock()


def doc_camera():
    """Doc camera RTSP lien tuc."""
    global latest_raw, latest_frame, camera_session, frame_seq
    global latest_capture_time

    while True:
        cap = cv2.VideoCapture(RTSP_URL, cv2.CAP_FFMPEG)

        if not cap.isOpened():
            print(f"Khong ket noi duoc camera. Thu lai sau {CAMERA_RETRY_DELAY} giay.")
            cap.release()
            time.sleep(CAMERA_RETRY_DELAY)
            continue

        print("Da ket noi camera")
        moc_web = 0.0

        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    print("Mat ket noi camera. Dang thu lai...")
                    break

                with frame_lock:
                    latest_raw = frame
                    latest_capture_time = time.monotonic()
                    frame_seq += 1
                    fresh = time.monotonic() - latest_ai_time < 1.0
                    ket_qua = list(latest_results) if fresh else []
                    vehicles = list(latest_vehicles) if fresh else []

                # Van doc RTSP lien tuc, nhung chi ma hoa JPEG toi da 15 FPS
                bay_gio = time.monotonic()

                if bay_gio - moc_web < 1.0 / 15:
                    continue

                moc_web = bay_gio

                frame_web = cv2.resize(frame, (WEB_WIDTH, WEB_HEIGHT))
                sx = frame_web.shape[1] / frame.shape[1]
                sy = frame_web.shape[0] / frame.shape[0]

                # Ve bounding box phuong tien
                for v in vehicles:
                    x1, y1, x2, y2 = v["box"]

                    x1, y1 = int(x1 * sx), int(y1 * sy)
                    x2, y2 = int(x2 * sx), int(y2 * sy)

                    color = (255, 180, 0)

                    cv2.rectangle(
                        frame_web, (x1, y1), (x2, y2), color, 2
                    )

                    label = (
                        f'{v["class_name"]} ID:{v["track_id"]} '
                        f'{v["confidence"]:.2f}'
                    )

                    if v.get("plate_verified"):
                        label += f' | {v["plate"]}'

                    cv2.putText(
                        frame_web, label,
                        (x1, max(25, y1 - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.6, color, 2
                    )

                # Ve bien so
                for item in ket_qua:
                    x1, y1, x2, y2 = item["box"]
                    x1, y1, x2, y2 = int(x1 * sx), int(y1 * sy), int(x2 * sx), int(y2 * sy)

                    # Da chot: vang | Dang OCR/that bai: cam. Khung luon bam theo bien so.
                    color = (0, 255, 255) if item["verified"] else (0, 165, 255)
                    cv2.rectangle(frame_web, (x1, y1), (x2, y2), color, 2)
                    cv2.putText(frame_web, item["plate"], (x1, max(25, y1 - 8)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.65, color, 2)

                # Hien thi hai vach ao tren video
                if LINE_SHOW and virtual_lines:
                    draw_lines(
                        frame_web,
                        virtual_lines,
                        LINE_THICKNESS
                    )

                success, encoded = cv2.imencode(
                    ".jpg", frame_web, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
                if success:
                    with frame_lock:
                        latest_frame = encoded.tobytes()

        finally:
            cap.release()
            with frame_lock:
                latest_raw = None
                latest_capture_time = 0.0
                latest_frame = None
                latest_results.clear()
                latest_vehicles.clear()
                camera_session += 1

        time.sleep(2)


def xu_ly_ai():
    """Phat hien bien so lien tuc (AI_INTERVAL); OCR chi chay den khi chot."""
    global latest_results, latest_vehicles, latest_ai_time, _log_truoc

    da_gui = set()
    last_seq = -1
    last_session = -1
    so_luot, moc_log = 0, time.monotonic()

    while True:
        bat_dau = time.monotonic()

        with frame_lock:
            frame = latest_raw.copy() if latest_raw is not None else None
            seq = frame_seq
            session = camera_session
            capture_time = latest_capture_time

        if session != last_session:
            reset_tracker()
            da_gui.clear()

            if gate_logic is not None:
                gate_logic.hold()
                gate_logic.last_time = None

                with frame_lock:
                    gate_status["state"] = gate_logic.state

            last_session = session
            last_seq = -1

        camera_fresh = (
            frame is not None
            and time.monotonic() - capture_time <= MAX_FRAME_AGE
        )

        # ACK is consumed only by the AI thread.
        if gate_worker is not None:
            completed = gate_worker.poll()

            if completed is not None:
                with frame_lock:
                    event = completed["event"]
                    response = completed["response"]

                    valid = (
                        completed["session"] == camera_session
                        and completed["session"] == session
                        and latest_raw is not None
                        and time.monotonic() - latest_capture_time
                            <= MAX_FRAME_AGE
                        and time.monotonic() - latest_ai_time
                            <= MAX_FRAME_AGE
                        and camera_fresh
                        and completed["error"] is None
                        and isinstance(response, dict)
                    )

                    accepted = False

                    if valid:
                        accepted = gate_logic.acknowledge(
                            event["cycle_id"],
                            event["action"],
                            response["success"]
                        )

                    if not accepted:
                        gate_logic.hold()
                        gate_status["last_error"] = (
                            completed["error"] or "INVALID_OR_STALE_ACK"
                        )
                    else:
                        gate_status["last_ack"] = response
                        gate_status["last_error"] = None

                    gate_status["state"] = gate_logic.state
                    gate_status["worker_busy"] = False

                    print(
                        "GATE ACK:",
                        gate_logic.state,
                        flush=True
                    )

        if not camera_fresh:
            if gate_logic is not None:
                gate_logic.hold()

                with frame_lock:
                    gate_status["state"] = gate_logic.state

            reset_tracker()
            da_gui.clear()
            time.sleep(0.2)
            continue

        if seq == last_seq:
            time.sleep(0.02)
            continue

        last_seq = seq

        try:
            ket_qua, moi_chot, vehicles = xu_ly_frame(frame, bat_dau)

            with frame_lock:
                if (
                    session != camera_session
                    or latest_raw is None
                    or time.monotonic() - capture_time > MAX_FRAME_AGE
                ):
                    if gate_logic is not None:
                        gate_logic.hold()
                        gate_status["state"] = gate_logic.state
                    continue
                latest_results = ket_qua
                latest_vehicles = vehicles
                latest_ai_time = bat_dau

                if gate_logic is not None:
                    height, width = frame.shape[:2]

                    event = gate_logic.update(
                        vehicles,
                        width,
                        height,
                        bat_dau
                    )

                    gate_status["state"] = gate_logic.state

                    # Independent vehicle history queue.
                    for record in gate_logic.vehicle_events:
                        tid = record["vehicle_track_id"]

                        vehicle = next(
                            (v for v in vehicles
                             if v["track_id"] == tid),
                            None
                        )

                        if vehicle is None:
                            continue

                        plate_item = next(
                            (k for k in ket_qua
                             if k.get("track_id") == vehicle.get("plate_track_id")
                             and k.get("verified")
                             and k.get("plate") == record["plate"]),
                            None
                        )

                        if plate_item is None:
                            continue

                        queued = gui_bien_so(
                            plate_item,
                            frame,
                            event_id=record["event_id"],
                            record_only=True
                        )

                        if queued:
                            gate_logic.crossing_ids[tid]["recorded"] = True

                            print(
                                "[VEHICLE EVENT QUEUED]",
                                record["plate"],
                                record["event_id"],
                                flush=True
                            )

                    if event is not None and not AUTO_GATE_ENABLED:
                        gate_logic.state = "HOLD"
                        gate_status["state"] = "HOLD"
                        gate_status["last_error"] = "AUTO_DISABLED"
                        event = None

                    if event is not None:
                        gate_status["last_event"] = event

                        confidence = None

                        if event["action"] == "open":
                            vehicle = next(
                                (
                                    v for v in vehicles
                                    if v["track_id"]
                                    == event["vehicle_track_id"]
                                ),
                                None
                            )

                            if (
                                vehicle is None
                                or not vehicle.get("plate_verified")
                                or vehicle.get("plate") != event["plate"]
                                or vehicle.get("ocr_score") is None
                            ):
                                gate_logic.hold()
                                gate_status["state"] = gate_logic.state
                                gate_status["last_error"] = "INVALID_PLATE"
                                continue

                            confidence = float(vehicle["ocr_score"]) * 100

                            plate_item = next(
                                (
                                    k for k in ket_qua
                                    if k.get("track_id") == vehicle.get("plate_track_id")
                                    and k.get("verified")
                                    and k.get("plate") == event["plate"]
                                ),
                                None
                            )

                            event = dict(event)

                            if plate_item and plate_item.get("box") is not None:
                                event["_evidence_frame"] = frame.copy()
                                event["_evidence_box"] = tuple(plate_item["box"])

                        submitted = gate_worker.submit(
                            event,
                            confidence,
                            session
                        )

                        if not submitted:
                            gate_logic.hold()
                            gate_status["last_error"] = "WORKER_BUSY"

                        gate_status["state"] = gate_logic.state
                        gate_status["worker_busy"] = gate_worker.busy

                        print(
                            "GATE HTTP MQTT:",
                            event["action"],
                            "| Submitted:", submitted,
                            flush=True
                        )

            # Log khi trang thai thay doi (de debug)
            tom_tat = [(k["track_id"], k["state"], k["plate"], k["detection_conf"]) for k in ket_qua]
            if tom_tat != _log_truoc:
                print("TRACK:", tom_tat, flush=True)
                _log_truoc = tom_tat

            # Thu lai neu API chua chap nhan su kien
            ids_hien_tai = {k["track_id"] for k in ket_qua}
            da_gui.intersection_update(ids_hien_tai)

            for item in moi_chot:
                print("CHOT BIEN SO:", item["plate"],
                      "| OCR:", item["ocr_score"], flush=True)

            for item in ket_qua:
                track_id = item["track_id"]

                if not item.get("verified", False):
                    continue

                if track_id in da_gui:
                    continue

                if (AI_SEND_EVENTS
                        and not LINE_CROSSING_ENABLED
                        and gui_bien_so(item, frame)):
                    da_gui.add(track_id)
                    print("GUI THANH CONG VAO HANG DOI:",
                          item["plate"], "| Track:", track_id,
                          flush=True)
        except Exception as e:
            if gate_logic is not None:
                gate_logic.hold()

                with frame_lock:
                    gate_status["state"] = gate_logic.state

            print("Loi xu ly AI:", e)

        # Do toc do phat hien thuc te (de biet may co theo kip khong)
        so_luot += 1
        bay_gio = time.monotonic()
        if bay_gio - moc_log >= 5:
            print(f"AI: {so_luot / (bay_gio - moc_log):.1f} lan phat hien/giay", flush=True)
            so_luot, moc_log = 0, bay_gio

        time.sleep(max(0.0, AI_INTERVAL - (time.monotonic() - bat_dau)))


def tao_luong_mjpeg():
    """Phat video MJPEG cho React."""
    while True:
        with frame_lock:
            frame = (
                latest_frame
                if time.monotonic() - latest_capture_time <= MAX_FRAME_AGE
                else None
            )

        if frame is None:
            time.sleep(0.1)
            continue

        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n\r\n"
            + frame
            + b"\r\n"
        )
        time.sleep(STREAM_INTERVAL)


@app.route("/video_feed")
def video_feed():
    return Response(
        tao_luong_mjpeg(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store"},
    )


@app.route("/health")
def health():
    with frame_lock:
        gate_snapshot = dict(gate_status)
        camera_ok = (
            latest_frame is not None
            and time.monotonic() - latest_capture_time <= MAX_FRAME_AGE
        )
        fresh = camera_ok and time.monotonic() - latest_ai_time < 1.0
        results = list(latest_results) if fresh else []
        vehicles = list(latest_vehicles) if fresh else []

    return jsonify({
        "service": "smartgate-ai-camera",
        "camera_connected": camera_ok,
        "auto_gate_enabled": AUTO_GATE_ENABLED,
        "ai_processing_fresh": fresh,
        "detections": results,
        "vehicles": vehicles,
        "ai_send_events": AI_SEND_EVENTS,
        "gate_logic": gate_snapshot,
        "line_crossing_enabled": LINE_CROSSING_ENABLED,
        "line_show": LINE_SHOW,
        "virtual_lines": [
            {
                "name": line.name,
                "p1": line.p1,
                "p2": line.p2
            }
            for line in virtual_lines
        ],
    })


if __name__ == "__main__":
    if not RTSP_URL:
        raise RuntimeError("Chua cau hinh RTSP_URL")

    threading.Thread(target=doc_camera, daemon=True).start()
    threading.Thread(target=xu_ly_ai, daemon=True).start()

    app.run(host=SERVER_HOST, port=SERVER_PORT, threaded=True, debug=False)