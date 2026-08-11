#!/usr/bin/env python3
"""Gate Watch brain — runs on a device at the building.

Reads CP Plus RTSP (or demo mode), tracks gate open/closed + people IN/OUT,
serves a remote web dashboard, and can send email (or Telegram) alerts.
"""

from __future__ import annotations

import json
import math
import secrets
import smtplib
import threading
import time
from collections import deque
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

import cv2
import numpy as np
import requests
from flask import (
    Flask,
    Response,
    jsonify,
    redirect,
    request,
    send_from_directory,
    session,
)

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.json"
EXAMPLE_PATH = ROOT / "config.example.json"

app = Flask(__name__, static_folder=str(ROOT / "static"), static_url_path="/static")
app.secret_key = secrets.token_hex(16)


def load_config() -> dict:
    path = CONFIG_PATH if CONFIG_PATH.exists() else EXAMPLE_PATH
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


CFG = load_config()


class WatchState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.frame_jpeg: bytes | None = None
        self.gate_open: bool | None = None
        self.open_since: float | None = None
        self.alert_sent_for_open = False
        self.counts = {
            "in": {"total": 0, "M": 0, "F": 0, "K": 0},
            "out": {"total": 0, "M": 0, "F": 0, "K": 0},
        }
        self.events: deque[dict] = deque(maxlen=80)
        self.people_boxes: list[dict] = []
        self.running = True
        self.camera_ok = False
        self.mode = "demo" if CFG.get("demo_mode", True) else "camera"
        self.closed_hist: np.ndarray | None = None
        self.tracks: dict[int, dict] = {}
        self.next_id = 1
        self.demo_t0 = time.time()

    def add_event(self, message: str) -> None:
        item = {
            "t": datetime.now().strftime("%H:%M:%S"),
            "msg": message,
        }
        self.events.appendleft(item)


STATE = WatchState()
BG = cv2.createBackgroundSubtractorMOG2(history=200, varThreshold=32, detectShadows=True)


def send_alert(text: str) -> None:
    """Send alert by email (preferred) and optional Telegram."""
    if not CFG.get("alerts_enabled"):
        return
    _send_email(text)
    _send_telegram(text)


def _send_email(text: str) -> None:
    to_addr = (CFG.get("alert_email_to") or "").strip()
    host = (CFG.get("smtp_host") or "").strip()
    user = (CFG.get("smtp_user") or "").strip()
    password = (CFG.get("smtp_password") or "").strip()
    from_addr = (CFG.get("smtp_from") or user or "").strip()
    port = int(CFG.get("smtp_port") or 587)
    if not (to_addr and host and from_addr):
        return
    msg = EmailMessage()
    msg["Subject"] = "Gate Watch alert"
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg.set_content(text)
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=12) as smtp:
                if user and password:
                    smtp.login(user, password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=12) as smtp:
                smtp.starttls()
                if user and password:
                    smtp.login(user, password)
                smtp.send_message(msg)
    except Exception as exc:  # noqa: BLE001
        print("email alert error:", exc)


def _send_telegram(text: str) -> None:
    token = (CFG.get("telegram_bot_token") or "").strip()
    chat = (CFG.get("telegram_chat_id") or "").strip()
    if not token or not chat:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": text},
            timeout=8,
        )
    except Exception as exc:  # noqa: BLE001
        print("telegram error:", exc)


def hist_of_roi(frame: np.ndarray, box: list[float]) -> np.ndarray:
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = box
    sx, sy = int(x1 * w), int(y1 * h)
    ex, ey = int(x2 * w), int(y2 * h)
    roi = frame[max(0, sy) : max(1, ey), max(0, sx) : max(1, ex)]
    if roi.size == 0:
        return np.zeros(32, dtype=np.float32)
    small = cv2.resize(roi, (64, 64))
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    hist = cv2.calcHist([gray], [0], None, [32], [0, 256]).flatten()
    hist = hist / (hist.sum() + 1e-6)
    return hist.astype(np.float32)


def classify_person(h_ratio: float, aspect: float) -> str:
    if h_ratio < 0.38:
        return "K"
    return "M" if aspect > 0.48 else "F"


def iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ax2, ay2, bx2, by2 = ax + aw, ay + ah, bx + bw, by + bh
    ix1, iy1 = max(ax, bx), max(ay, by)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    uni = aw * ah + bw * bh - inter
    return inter / uni if uni else 0.0


def update_tracks(rects: list[tuple[int, int, int, int]], frame_h: int, line_x: float, frame_w: int) -> None:
    left_means = CFG.get("left_means", "in")
    line = line_x * frame_w
    assigned: set[int] = set()

    def side_of(cx: float) -> str:
        return "L" if cx < line else "R"

    def count_if_crossed(tr: dict, prev_side: str, new_side: str) -> None:
        if prev_side == new_side:
            return
        now = time.time()
        if now - tr.get("last_count", 0) < 2.0:
            return
        tr["last_count"] = now
        going_right = prev_side == "L" and new_side == "R"
        if left_means == "in":
            direction = "out" if going_right else "in"
        else:
            direction = "in" if going_right else "out"
        kind = tr.get("kind", "M")
        STATE.counts[direction]["total"] += 1
        STATE.counts[direction][kind] += 1
        msg = f"Person {kind} went {direction.upper()}"
        STATE.add_event(msg)
        telegram_send(f"Gate Watch: {msg}")

    for rect in rects:
        x, y, w, h = rect
        cx = x + w / 2
        kind = classify_person(h / max(1, frame_h), w / max(1, h))

        best_id = None
        best = 1e18
        for tid, tr in STATE.tracks.items():
            if tid in assigned:
                continue
            # prefer overlap, else nearest center (demo walkers move a lot between frames)
            overlap = iou(tr["bbox"], rect)
            dist = abs(tr["cx"] - cx) + abs((tr["bbox"][1] + tr["bbox"][3] / 2) - (y + h / 2))
            score = dist if overlap < 0.05 else -overlap * 1000
            if score < best:
                best = score
                best_id = tid

        if best_id is None or best > max(frame_w * 0.25, 120):
            tid = STATE.next_id
            STATE.next_id += 1
            STATE.tracks[tid] = {
                "bbox": rect,
                "cx": cx,
                "kind": kind,
                "missed": 0,
                "last_count": 0.0,
                "side": side_of(cx),
            }
            assigned.add(tid)
            continue

        tr = STATE.tracks[best_id]
        prev_side = tr.get("side") or side_of(tr["cx"])
        new_side = side_of(cx)
        tr["bbox"] = rect
        tr["cx"] = cx
        tr["kind"] = kind
        tr["missed"] = 0
        tr["side"] = new_side
        assigned.add(best_id)
        count_if_crossed(tr, prev_side, new_side)

    gone = []
    for tid, tr in STATE.tracks.items():
        if tid not in assigned:
            tr["missed"] += 1
            if tr["missed"] > 15:
                gone.append(tid)
    for tid in gone:
        del STATE.tracks[tid]


def draw_overlay(frame: np.ndarray) -> np.ndarray:
    out = frame.copy()
    h, w = out.shape[:2]
    box = CFG.get("gate_box", [0.35, 0.2, 0.65, 0.85])
    x1, y1, x2, y2 = [int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)]
    color = (40, 40, 220) if STATE.gate_open else (60, 180, 60)
    cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
    lx = int(float(CFG.get("line_x", 0.5)) * w)
    cv2.line(out, (lx, 0), (lx, h), (20, 90, 40), 2)
    for tr in STATE.tracks.values():
        x, y, bw, bh = tr["bbox"]
        cv2.rectangle(out, (x, y), (x + bw, y + bh), (220, 140, 40), 2)
        cv2.putText(
            out,
            tr["kind"],
            (x, max(20, y - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (220, 140, 40),
            2,
        )
    label = "GATE OPEN" if STATE.gate_open else "GATE CLOSED" if STATE.gate_open is False else "GATE ?"
    cv2.putText(out, label, (12, 32), cv2.FONT_HERSHEY_SIMPLEX, 1.0, color, 2)
    return out


def encode_jpeg(frame: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
    return buf.tobytes() if ok else b""


def detect_people(frame: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Find person-like moving blobs (works without HOG on slim OpenCV builds)."""
    h, w = frame.shape[:2]
    mask = BG.apply(frame)
    mask = cv2.medianBlur(mask, 5)
    _, mask = cv2.threshold(mask, 200, 255, cv2.THRESH_BINARY)  # drop shadows
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    rects: list[tuple[int, int, int, int]] = []
    min_area = (w * h) * 0.01
    max_area = (w * h) * 0.35
    for c in contours:
        x, y, bw, bh = cv2.boundingRect(c)
        area = bw * bh
        if area < min_area or area > max_area:
            continue
        aspect = bw / max(1, bh)
        if aspect > 1.3 or bh < h * 0.12:
            continue
        rects.append((x, y, bw, bh))
    return rects


def analyze_frame(frame: np.ndarray, forced_people: list[tuple[int, int, int, int]] | None = None) -> None:
    h, w = frame.shape[:2]
    box = CFG.get("gate_box", [0.35, 0.2, 0.65, 0.85])
    hist = hist_of_roi(frame, box)
    if STATE.closed_hist is None:
        STATE.closed_hist = hist
        STATE.gate_open = False
        STATE.add_event("Saved first frame as CLOSED reference")

    dist = float(np.linalg.norm(STATE.closed_hist - hist))
    open_now = dist > 0.12
    if STATE.gate_open is None or open_now != STATE.gate_open:
        STATE.gate_open = open_now
        if open_now:
            STATE.open_since = time.time()
            STATE.alert_sent_for_open = False
            STATE.add_event("Gate looks OPEN")
            telegram_send("Gate Watch: Gate looks OPEN")
        else:
            STATE.open_since = None
            STATE.alert_sent_for_open = False
            STATE.add_event("Gate looks CLOSED")
            telegram_send("Gate Watch: Gate looks CLOSED")

    if STATE.gate_open and STATE.open_since:
        opened_for = time.time() - STATE.open_since
        limit = float(CFG.get("open_alert_seconds", 30))
        if opened_for >= limit and not STATE.alert_sent_for_open:
            STATE.alert_sent_for_open = True
            msg = f"ALERT: gate open ~{int(opened_for)} seconds"
            STATE.add_event(msg)
            telegram_send(f"Gate Watch: {msg}")

    rects = forced_people if forced_people is not None else detect_people(frame)
    update_tracks(rects, h, float(CFG.get("line_x", 0.5)), w)

    overlay = draw_overlay(frame)
    jpeg = encode_jpeg(overlay)
    with STATE.lock:
        STATE.frame_jpeg = jpeg
        STATE.people_boxes = [
            {"id": tid, "kind": tr["kind"], "bbox": tr["bbox"]} for tid, tr in STATE.tracks.items()
        ]


def make_demo_frame(t: float) -> tuple[np.ndarray, list[tuple[int, int, int, int]]]:
    """Synthetic gate + walking person so dashboard works before camera is linked."""
    frame = np.full((480, 854, 3), 230, dtype=np.uint8)
    cv2.rectangle(frame, (0, 300), (854, 480), (190, 195, 185), -1)
    cv2.rectangle(frame, (0, 0), (854, 300), (210, 225, 235), -1)

    cv2.rectangle(frame, (300, 80), (320, 360), (80, 80, 80), -1)
    cv2.rectangle(frame, (530, 80), (550, 360), (80, 80, 80), -1)

    cycle = (math.sin(t / 8.0) + 1) / 2
    open_amount = 0 if cycle < 0.55 else int(160 * ((cycle - 0.55) / 0.45))
    cv2.rectangle(frame, (320, 90), (530 - open_amount, 350), (40, 90, 160), -1)
    cv2.rectangle(frame, (320, 90), (530 - open_amount, 350), (20, 40, 80), 2)

    people: list[tuple[int, int, int, int]] = []
    phase = (t % 12.0) / 12.0
    if 0.15 < phase < 0.85:
        x = int(80 + phase * 650)
        kid = int(t / 12.0) % 2 == 1
        hh = 90 if kid else 140
        top = 320 - hh
        cv2.rectangle(frame, (x, top), (x + 40, 320), (30, 30, 30), -1)
        cv2.circle(frame, (x + 20, top - 15), 14, (40, 40, 40), -1)
        people.append((x, top - 20, 40, hh + 20))
    return frame, people


def grab_camera_frame(cap: cv2.VideoCapture | None) -> tuple[cv2.VideoCapture | None, np.ndarray | None]:
    url = (CFG.get("camera_url") or "").strip()
    if not url:
        return cap, None
    if cap is None or not cap.isOpened():
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    ok, frame = cap.read()
    if not ok or frame is None:
        try:
            cap.release()
        except Exception:  # noqa: BLE001
            pass
        return None, None
    return cap, frame


def worker_loop() -> None:
    cap = None
    STATE.add_event("Brain started")
    telegram_send("Gate Watch: brain started")
    while STATE.running:
        try:
            CFG.update(load_config())
        except Exception:  # noqa: BLE001
            pass

        demo = bool(CFG.get("demo_mode", True))
        STATE.mode = "demo" if demo else "camera"
        frame = None
        forced = None
        if demo:
            frame, forced = make_demo_frame(time.time() - STATE.demo_t0)
            STATE.camera_ok = True
        else:
            cap, frame = grab_camera_frame(cap)
            STATE.camera_ok = frame is not None
            if frame is None:
                wait = np.full((480, 854, 3), 40, dtype=np.uint8)
                cv2.putText(
                    wait,
                    "Waiting for CP Plus camera...",
                    (40, 240),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    1.0,
                    (220, 220, 220),
                    2,
                )
                with STATE.lock:
                    STATE.frame_jpeg = encode_jpeg(wait)
                time.sleep(1.0)
                continue

        try:
            analyze_frame(frame, forced_people=forced)
        except Exception as exc:  # noqa: BLE001
            print("analyze error:", exc)
            STATE.add_event(f"Analyze error: {exc}")

        time.sleep(max(0.15, float(CFG.get("poll_ms", 400)) / 1000.0))


def logged_in() -> bool:
    return bool(session.get("ok"))


@app.get("/")
def home():
    if not logged_in():
        return redirect("/login")
    return send_from_directory(ROOT / "static", "dashboard.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    return send_from_directory(ROOT / "static", "login.html")


@app.post("/api/login")
def api_login():
    data = request.get_json(force=True, silent=True) or {}
    password = str(data.get("password", ""))
    expected = str(CFG.get("dashboard_password", "change-me"))
    if password == expected:
        session["ok"] = True
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": "Wrong password"}), 401


@app.post("/api/logout")
def api_logout():
    session.clear()
    return jsonify({"ok": True})


@app.get("/api/status")
def api_status():
    if not logged_in():
        return jsonify({"error": "login required"}), 401
    opened_for = None
    if STATE.gate_open and STATE.open_since:
        opened_for = int(time.time() - STATE.open_since)
    return jsonify(
        {
            "gate_open": STATE.gate_open,
            "opened_for_seconds": opened_for,
            "counts": STATE.counts,
            "events": list(STATE.events)[:25],
            "camera_ok": STATE.camera_ok,
            "mode": STATE.mode,
            "open_alert_seconds": CFG.get("open_alert_seconds", 30),
            "people": STATE.people_boxes,
        }
    )


@app.post("/api/reset-counts")
def api_reset():
    if not logged_in():
        return jsonify({"error": "login required"}), 401
    STATE.counts = {
        "in": {"total": 0, "M": 0, "F": 0, "K": 0},
        "out": {"total": 0, "M": 0, "F": 0, "K": 0},
    }
    STATE.add_event("Counts reset")
    return jsonify({"ok": True})


@app.post("/api/set-closed")
def api_set_closed():
    if not logged_in():
        return jsonify({"error": "login required"}), 401
    # Next analyzed frame will compare against refreshed closed reference if we clear it
    # Grab current frame hist by forcing relearn on next loop:
    STATE.closed_hist = None
    STATE.gate_open = False
    STATE.open_since = None
    STATE.alert_sent_for_open = False
    STATE.add_event("Will learn new CLOSED look from next frame")
    return jsonify({"ok": True})


@app.get("/stream.jpg")
def stream_jpg():
    if not logged_in():
        return redirect("/login")

    def gen():
        while True:
            with STATE.lock:
                frame = STATE.frame_jpeg
            if frame:
                yield (
                    b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"
                )
            time.sleep(0.2)

    return Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame")


def main() -> None:
    if not CONFIG_PATH.exists():
        CONFIG_PATH.write_text(EXAMPLE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        print("Created config.json from example — edit passwords/camera_url")

    t = threading.Thread(target=worker_loop, daemon=True)
    t.start()
    host = CFG.get("host", "0.0.0.0")
    port = int(CFG.get("port", 8787))
    print(f"Gate Watch dashboard: http://127.0.0.1:{port}")
    print("Demo mode ON" if CFG.get("demo_mode", True) else "Camera mode")
    app.run(host=host, port=port, threaded=True)


if __name__ == "__main__":
    main()
