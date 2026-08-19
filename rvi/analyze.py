from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from rvi.config import StoreConfig, Zone
from rvi.palette import BASKET_BGR, CUSTOMER_PALETTE, PICK_FLASH_BGR


@dataclass
class TrackPoint:
    frame: int
    t: float
    x: int
    y: int
    zone: str | None
    items: int
    speed: float


@dataclass
class Track:
    cid: str
    points: list[TrackPoint] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    items: int = 0
    abandoned: bool = False
    checked_out: bool = False


def analyze_video(config: StoreConfig, video_path: str) -> dict:
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or config.fps
    if abs(fps - config.fps) > 0.51:
        cap.release()
        raise RuntimeError(f"FPS mismatch: video={fps} config={config.fps}")

    tracks = {cid: Track(cid=cid) for cid in CUSTOMER_PALETTE}
    dwell_heat = np.zeros((config.height, config.width), dtype=np.float32)
    last_xy: dict[str, tuple[int, int, int]] = {}
    queue_occupancy_series: list[tuple[float, int]] = []
    abandoned_seen = False

    frame_idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if frame.shape[1] != config.width or frame.shape[0] != config.height:
            cap.release()
            raise RuntimeError("Frame size does not match store configuration")

        t = frame_idx / config.fps
        detections = _detect_customers(frame)
        flashes = _detect_flashes(frame)
        baskets = _detect_baskets(frame)
        queue_people = 0

        for cid, (x, y) in detections.items():
            track = tracks[cid]
            zone = config.zone_at(x, y)
            zone_id = zone.id if zone else None
            speed = 0.0
            if cid in last_xy:
                lf, lx, ly = last_xy[cid]
                dt = max(1, frame_idx - lf)
                speed = ((x - lx) ** 2 + (y - ly) ** 2) ** 0.5 * config.fps / dt
            last_xy[cid] = (frame_idx, x, y)

            near_flash = any((x - fx) ** 2 + (y - fy) ** 2 <= 40**2 for fx, fy in flashes)
            if near_flash:
                track.items += 1
                if zone_id:
                    _add_event(track, frame_idx, t, "PICK", zone_id, 1, "Pickup detected")
                    _add_event(track, frame_idx, t, "STOP", zone_id, track.items, "Stop with pickup")

            if zone_id == "QUEUE":
                queue_people += 1

            track.points.append(TrackPoint(frame_idx, t, x, y, zone_id, track.items, speed))
            if 0 <= y < config.height and 0 <= x < config.width:
                y0, x0 = max(0, y - 8), max(0, x - 8)
                y1, x1 = min(config.height, y + 9), min(config.width, x + 9)
                dwell_heat[y0:y1, x0:x1] += 1.0

        queue_occupancy_series.append((t, queue_people))
        abandoned_now = _abandoned_basket_in_queue(config, baskets, detections)
        if abandoned_now:
            abandoned_seen = True
        frame_idx += 1

    cap.release()
    if frame_idx < config.fps * 5:
        raise RuntimeError("Video too short for executive analysis")

    for track in tracks.values():
        _classify_track(config, track, abandoned_seen, queue_occupancy_series)

    return _summarize(config, tracks, dwell_heat, queue_occupancy_series, frame_idx)


def _detect_customers(frame: np.ndarray) -> dict[str, tuple[int, int]]:
    found: dict[str, tuple[int, int]] = {}
    for cid, color in CUSTOMER_PALETTE.items():
        mask = _color_mask(frame, color, 28)
        center = _largest_centroid(mask, min_area=80)
        if center:
            found[cid] = center
    return found


def _detect_flashes(frame: np.ndarray) -> list[tuple[int, int]]:
    mask = _color_mask(frame, PICK_FLASH_BGR, 40)
    return _all_centroids(mask, min_area=30)


def _detect_baskets(frame: np.ndarray) -> list[tuple[int, int]]:
    mask = _color_mask(frame, BASKET_BGR, 28)
    return _all_centroids(mask, min_area=40)


def _color_mask(frame: np.ndarray, bgr: tuple[int, int, int], tol: int) -> np.ndarray:
    lower = np.array([max(0, c - tol) for c in bgr], dtype=np.uint8)
    upper = np.array([min(255, c + tol) for c in bgr], dtype=np.uint8)
    return cv2.inRange(frame, lower, upper)


def _largest_centroid(mask: np.ndarray, min_area: int) -> tuple[int, int] | None:
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    best_area = min_area
    for c in contours:
        area = cv2.contourArea(c)
        if area >= best_area:
            m = cv2.moments(c)
            if m["m00"] <= 0:
                continue
            best_area = area
            best = (int(m["m10"] / m["m00"]), int(m["m01"] / m["m00"]))
    return best


def _all_centroids(mask: np.ndarray, min_area: int) -> list[tuple[int, int]]:
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out: list[tuple[int, int]] = []
    for c in contours:
        if cv2.contourArea(c) < min_area:
            continue
        m = cv2.moments(c)
        if m["m00"] <= 0:
            continue
        out.append((int(m["m10"] / m["m00"]), int(m["m01"] / m["m00"])))
    return out


def _abandoned_basket_in_queue(
    config: StoreConfig, baskets: list[tuple[int, int]], people: dict[str, tuple[int, int]]
) -> bool:
    queue = config.zone_by_id("QUEUE")
    for bx, by in baskets:
        if not queue.contains(bx, by):
            continue
        near_person = any((bx - px) ** 2 + (by - py) ** 2 <= 46**2 for px, py in people.values())
        if not near_person:
            return True
    return False


def _add_event(track: Track, frame: int, t: float, event: str, zone: str, items: int, detail: str) -> None:
    key = (event, zone, round(t, 1))
    existing = {(e["event"], e["zone"], round(e["t_sec"], 1)) for e in track.events}
    if key in existing:
        return
    track.events.append(
        {
            "frame": frame,
            "t_sec": round(t, 3),
            "cid": track.cid,
            "event": event,
            "zone": zone,
            "items": items,
            "detail": detail,
        }
    )


def _classify_track(
    config: StoreConfig,
    track: Track,
    abandoned_seen: bool,
    queue_series: list[tuple[float, int]],
) -> None:
    if not track.points:
        return
    th = config.thresholds
    visits = _zone_visits(track)

    for visit in visits:
        zone_id, t0, t1, frames = visit
        zone = config.zone_by_id(zone_id)
        dwell = t1 - t0
        speeds = [p.speed for p in frames]
        median_speed = float(np.median(speeds)) if speeds else 0.0
        picked_here = any(e["event"] == "PICK" and e["zone"] == zone_id and t0 - 0.2 <= e["t_sec"] <= t1 + 0.2 for e in track.events)

        if zone.kind == "shelf":
            if picked_here:
                pass
            elif dwell >= th.stop_seconds and median_speed < 55:
                mid = frames[len(frames) // 2]
                _add_event(track, mid.frame, mid.t, "STOP", zone_id, track.items, "Dwell stop without pickup")
            elif 0.70 <= dwell < th.stop_seconds and not picked_here:
                mid = frames[len(frames) // 2]
                _add_event(track, mid.frame, mid.t, "IGNORE", zone_id, track.items, "Passed zone without pickup")

        if zone_id == "QUEUE" and dwell >= 0.6:
            mid = frames[len(frames) // 2]
            _add_event(track, mid.frame, mid.t, "QUEUE", "QUEUE", max(p.items for p in frames), "In cash-till queue")

        if zone_id == "TILL" and dwell >= th.checkout_seconds and max(p.items for p in frames) >= 1:
            mid = frames[len(frames) // 2]
            track.checked_out = True
            _add_event(track, mid.frame, mid.t, "CHECKOUT", "TILL", max(p.items for p in frames), "Completed billing")

    queue_visits = [v for v in visits if v[0] == "QUEUE"]
    for zone_id, t0, t1, frames in queue_visits:
        dwell = t1 - t0
        max_items = max(p.items for p in frames)
        peak_occ = max((occ for ts, occ in queue_series if t0 - 0.5 <= ts <= t1 + 0.5), default=0)
        left_without_till = not any(v[0] == "TILL" and v[1] >= t1 - 0.4 for v in visits)
        if (
            dwell + 0.05 >= th.queue_rush_gap_seconds
            and max_items >= 1
            and peak_occ >= th.queue_rush_occupancy
            and left_without_till
            and abandoned_seen
        ):
            track.abandoned = True
            last = frames[-1]
            _add_event(
                track,
                last.frame,
                last.t,
                "ABANDON_BASKET",
                "QUEUE",
                max_items,
                f"Filled basket left in queue after {dwell:.1f}s wait (rush gap {th.queue_rush_gap_seconds:.0f}s)",
            )

    visited_exit = any(p.zone == "EXIT" for p in track.points)
    last = track.points[-1]
    if track.checked_out and not track.abandoned:
        _add_event(track, last.frame, last.t, "EXIT_FILLED", "EXIT", track.items, "Left with billed basket")
    elif visited_exit or last.zone == "EXIT":
        _add_event(track, last.frame, last.t, "EXIT_EMPTY", "EXIT", 0, "Left empty-handed")


def _zone_visits(track: Track) -> list[tuple[str, float, float, list[TrackPoint]]]:
    visits: list[tuple[str, float, float, list[TrackPoint]]] = []
    current: list[TrackPoint] = []
    current_zone: str | None = None
    for p in track.points:
        z = p.zone
        if z != current_zone:
            if current_zone and current:
                visits.append((current_zone, current[0].t, current[-1].t, current))
            current_zone = z
            current = [p] if z else []
        elif z:
            current.append(p)
    if current_zone and current:
        visits.append((current_zone, current[0].t, current[-1].t, current))
    return visits


def _summarize(
    config: StoreConfig,
    tracks: dict[str, Track],
    heat: np.ndarray,
    queue_series: list[tuple[float, int]],
    frame_count: int,
) -> dict:
    events = [e for tr in tracks.values() for e in tr.events]
    picks_by_zone: dict[str, int] = {}
    stops_by_zone: dict[str, int] = {}
    ignore_by_zone: dict[str, int] = {}
    for e in events:
        if e["event"] == "PICK":
            picks_by_zone[e["zone"]] = picks_by_zone.get(e["zone"], 0) + e["items"]
        elif e["event"] == "STOP":
            stops_by_zone[e["zone"]] = stops_by_zone.get(e["zone"], 0) + 1
        elif e["event"] == "IGNORE":
            ignore_by_zone[e["zone"]] = ignore_by_zone.get(e["zone"], 0) + 1

    active = [tr for tr in tracks.values() if tr.points]
    kpis = {
        "customers": len(active),
        "picks_units": sum(picks_by_zone.values()),
        "stop_events": sum(stops_by_zone.values()),
        "ignore_events": sum(ignore_by_zone.values()),
        "empty_handed_exits": sum(1 for e in events if e["event"] == "EXIT_EMPTY"),
        "filled_exits": sum(1 for e in events if e["event"] == "EXIT_FILLED"),
        "abandoned_baskets_at_queue": sum(1 for e in events if e["event"] == "ABANDON_BASKET"),
        "checkouts": sum(1 for e in events if e["event"] == "CHECKOUT"),
        "queue_rush_gap_seconds": config.thresholds.queue_rush_gap_seconds,
        "peak_queue": max((occ for _, occ in queue_series), default=0),
        "frames_analyzed": frame_count,
    }
    zone_rows = []
    for zone in config.zones:
        zone_rows.append(
            {
                "zone": zone.id,
                "label": zone.label,
                "kind": zone.kind,
                "stops": int(stops_by_zone.get(zone.id, 0)),
                "picks_units": int(picks_by_zone.get(zone.id, 0)),
                "ignores": int(ignore_by_zone.get(zone.id, 0)),
            }
        )
    journeys = []
    for tr in active:
        journeys.append(
            {
                "customer": tr.cid,
                "picks_units": sum(e["items"] for e in tr.events if e["event"] == "PICK"),
                "checked_out": tr.checked_out,
                "abandoned_basket": tr.abandoned,
                "exit": next((e["event"] for e in reversed(tr.events) if e["event"].startswith("EXIT")), "UNKNOWN"),
                "path": " → ".join(_unique_zones(tr)),
            }
        )
    return {
        "store_id": config.store_id,
        "store_name": config.store_name,
        "kpis": kpis,
        "picks_by_zone": picks_by_zone,
        "stops_by_zone": stops_by_zone,
        "ignore_by_zone": ignore_by_zone,
        "zone_rows": zone_rows,
        "journeys": journeys,
        "events": sorted(events, key=lambda e: (e["t_sec"], e["cid"])),
        "queue_series": queue_series,
        "heatmap": heat,
        "tracks": tracks,
    }


def _unique_zones(track: Track) -> list[str]:
    out: list[str] = []
    for p in track.points:
        if p.zone and (not out or out[-1] != p.zone):
            out.append(p.zone)
    return out
