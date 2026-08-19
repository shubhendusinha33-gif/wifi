from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from rvi.config import StoreConfig, Zone
from rvi.palette import (
    BASKET_BGR,
    CUSTOMER_PALETTE,
    PERSON_RADIUS,
    PICK_FLASH_BGR,
    BasketState,
    GroundEvent,
    PersonState,
)


def generate_sample(config: StoreConfig, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    video_path = out_dir / "sample_floor.mp4"
    truth_path = out_dir / "ground_truth.json"

    total_frames = config.fps * config.duration_sec
    writer = cv2.VideoWriter(
        str(video_path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        float(config.fps),
        (config.width, config.height),
    )
    if not writer.isOpened():
        raise RuntimeError("Failed to open sample video writer")

    people = _initial_people()
    events: list[GroundEvent] = []
    scripts = _scripts(config)

    for frame_idx in range(total_frames):
        t = frame_idx / config.fps
        pick_flashes: list[tuple[int, int]] = []
        for cid, steps in scripts.items():
            person = people[cid]
            _apply_script(config, person, steps, frame_idx, t, events, pick_flashes)

        canvas = _draw_floor(config)
        _draw_people(canvas, people, pick_flashes)
        writer.write(canvas)

    writer.release()
    truth = _compile_truth(config, events, people)
    truth_path.write_text(json.dumps(truth, indent=2), encoding="utf-8")
    _assert_truth_integrity(truth)
    return {"video": str(video_path), "ground_truth": str(truth_path), "truth": truth}


def _initial_people() -> dict[str, PersonState]:
    return {
        cid: PersonState(cid=cid, color=color, x=40, y=270, visible=False)
        for cid, color in CUSTOMER_PALETTE.items()
    }


def _scripts(config: StoreConfig) -> dict[str, list[dict]]:
    fps = config.fps
    a = config.zone_by_id("AISLE_A").center()
    b = config.zone_by_id("AISLE_B").center()
    c = config.zone_by_id("AISLE_C").center()
    promo = config.zone_by_id("PROMO").center()
    queue = config.zone_by_id("QUEUE").center()
    till = config.zone_by_id("TILL").center()
    entrance = config.zone_by_id("ENTRANCE").center()
    exit_pt = config.zone_by_id("EXIT").center()
    hall = (375, 500)
    spine = (375, 125)

    def f(sec: float) -> int:
        return int(round(sec * fps))

    return {
        "C01": [
            {"at": f(1.0), "cmd": "enter", "xy": entrance},
            {"at": f(3.0), "cmd": "move", "xy": a},
            {"at": f(5.2), "cmd": "pick", "zone": "AISLE_A", "n": 1, "xy": a},
            {"at": f(5.8), "cmd": "pick", "zone": "AISLE_A", "n": 1, "xy": a},
            {"at": f(7.0), "cmd": "pick", "zone": "AISLE_A", "n": 1, "xy": a},
            {"at": f(8.2), "cmd": "move", "xy": spine},
            {"at": f(9.4), "cmd": "move", "xy": (375, 325)},
            {"at": f(10.2), "cmd": "move", "xy": queue},
            {"at": f(11.2), "cmd": "queue", "xy": queue},
            {"at": f(13.0), "cmd": "move", "xy": till},
            {"at": f(14.8), "cmd": "checkout", "xy": till},
            {"at": f(16.5), "cmd": "move", "xy": (760, 500)},
            {"at": f(17.4), "cmd": "move", "xy": exit_pt},
            {"at": f(18.5), "cmd": "exit", "xy": exit_pt},
        ],
        "C02": [
            {"at": f(2.5), "cmd": "enter", "xy": entrance},
            {"at": f(3.6), "cmd": "move", "xy": (75, 500)},
            {"at": f(4.8), "cmd": "move", "xy": hall},
            {"at": f(6.0), "cmd": "move", "xy": spine},
            {"at": f(6.5), "cmd": "move", "xy": b},
            {"at": f(7.3), "cmd": "ignore", "zone": "AISLE_B", "xy": b},
            {"at": f(8.0), "cmd": "move", "xy": spine},
            {"at": f(9.0), "cmd": "move", "xy": hall},
            {"at": f(10.0), "cmd": "move", "xy": exit_pt},
            {"at": f(10.8), "cmd": "exit", "xy": exit_pt},
        ],
        "C03": [
            {"at": f(4.0), "cmd": "enter", "xy": entrance},
            {"at": f(7.0), "cmd": "move", "xy": promo},
            {"at": f(9.0), "cmd": "pick", "zone": "PROMO", "n": 1, "xy": promo},
            {"at": f(9.6), "cmd": "pick", "zone": "PROMO", "n": 1, "xy": promo},
            {"at": f(11.2), "cmd": "move", "xy": (400, 325)},
            {"at": f(12.2), "cmd": "move", "xy": queue},
            {"at": f(12.8), "cmd": "queue", "xy": queue},
            {"at": f(20.0), "cmd": "abandon", "zone": "QUEUE", "xy": queue},
            {"at": f(21.2), "cmd": "move", "xy": (555, 500)},
            {"at": f(22.8), "cmd": "move", "xy": exit_pt},
            {"at": f(24.0), "cmd": "exit", "xy": exit_pt},
        ],
        "C04": [
            {"at": f(12.0), "cmd": "enter", "xy": entrance},
            {"at": f(13.2), "cmd": "move", "xy": (75, 500)},
            {"at": f(14.6), "cmd": "move", "xy": (605, 500)},
            {"at": f(15.8), "cmd": "move", "xy": (605, 125)},
            {"at": f(16.4), "cmd": "move", "xy": c},
            {"at": f(17.8), "cmd": "pick", "zone": "AISLE_C", "n": 1, "xy": c},
            {"at": f(18.6), "cmd": "move", "xy": (605, 125)},
            {"at": f(19.3), "cmd": "move", "xy": b},
            {"at": f(20.0), "cmd": "ignore", "zone": "AISLE_B", "xy": b},
            {"at": f(20.7), "cmd": "move", "xy": spine},
            {"at": f(21.8), "cmd": "move", "xy": (375, 325)},
            {"at": f(22.4), "cmd": "move", "xy": queue},
            {"at": f(23.2), "cmd": "queue", "xy": queue},
            {"at": f(25.0), "cmd": "move", "xy": till},
            {"at": f(26.8), "cmd": "checkout", "xy": till},
            {"at": f(28.2), "cmd": "move", "xy": (760, 500)},
            {"at": f(29.2), "cmd": "move", "xy": exit_pt},
            {"at": f(30.5), "cmd": "exit", "xy": exit_pt},
        ],
        "C05": [
            {"at": f(16.0), "cmd": "enter", "xy": entrance},
            {"at": f(19.0), "cmd": "move", "xy": a},
            {"at": f(22.5), "cmd": "stop", "zone": "AISLE_A", "xy": a},
            {"at": f(24.6), "cmd": "move", "xy": promo},
            {"at": f(25.5), "cmd": "ignore", "zone": "PROMO", "xy": promo},
            {"at": f(26.4), "cmd": "move", "xy": (260, 500)},
            {"at": f(28.0), "cmd": "move", "xy": exit_pt},
            {"at": f(30.5), "cmd": "exit", "xy": exit_pt},
        ],
    }


def _apply_script(
    config: StoreConfig,
    person: PersonState,
    steps: list[dict],
    frame_idx: int,
    t: float,
    events: list[GroundEvent],
    pick_flashes: list[tuple[int, int]],
) -> None:
    xy_steps = [s for s in steps if "xy" in s]
    prev_xy = None
    nxt_xy = None
    for i, step in enumerate(xy_steps):
        if step["at"] <= frame_idx:
            prev_xy = step
            nxt_xy = xy_steps[i + 1] if i + 1 < len(xy_steps) else step
        else:
            break
    if prev_xy is None:
        person.visible = False
        return

    person.visible = True
    if nxt_xy is not None:
        person.x, person.y = _lerp_xy(prev_xy, nxt_xy, frame_idx)
    else:
        person.x, person.y = prev_xy["xy"]

    prev = None
    for step in steps:
        if step["at"] <= frame_idx:
            prev = step
        else:
            break
    if prev is None:
        return

    if prev["cmd"] == "enter" and not any(e.cid == person.cid and e.event == "ENTER" for e in events):
        events.append(GroundEvent(frame_idx, round(t, 3), person.cid, "ENTER", "ENTRANCE", 0, "Customer entered"))

    if prev["at"] == frame_idx:
        cmd = prev["cmd"]
        zone = str(prev.get("zone") or _zone_id(config, person.x, person.y) or "")
        if cmd == "pick":
            n = int(prev["n"])
            person.basket.items += n
            pick_flashes.append((person.x, person.y))
            events.append(
                GroundEvent(frame_idx, round(t, 3), person.cid, "PICK", zone, n, f"Picked {n} unit(s)")
            )
        elif cmd == "stop":
            events.append(GroundEvent(frame_idx, round(t, 3), person.cid, "STOP", zone, person.basket.items, "Stopped / dwell"))
        elif cmd == "ignore":
            events.append(GroundEvent(frame_idx, round(t, 3), person.cid, "IGNORE", zone, person.basket.items, "Passed without pickup"))
        elif cmd == "queue":
            events.append(GroundEvent(frame_idx, round(t, 3), person.cid, "QUEUE", "QUEUE", person.basket.items, "Joined cash-till queue"))
        elif cmd == "checkout":
            events.append(
                GroundEvent(frame_idx, round(t, 3), person.cid, "CHECKOUT", "TILL", person.basket.items, "Billed and left with basket")
            )
        elif cmd == "abandon":
            person.basket.abandoned = True
            person.basket.ax, person.basket.ay = person.x + 22, person.y + 6
            events.append(
                GroundEvent(
                    frame_idx,
                    round(t, 3),
                    person.cid,
                    "ABANDON_BASKET",
                    "QUEUE",
                    person.basket.items,
                    f"Left filled basket after queue wait ≥ {config.thresholds.queue_rush_gap_seconds:.0f}s (rush)",
                )
            )
            person.basket.items = 0
        elif cmd == "exit":
            person.visible = True
            kind = "EXIT_EMPTY" if person.basket.items < 1 and not any(
                e.cid == person.cid and e.event == "CHECKOUT" for e in events
            ) else "EXIT_FILLED"
            if any(e.cid == person.cid and e.event == "ABANDON_BASKET" for e in events):
                kind = "EXIT_EMPTY"
            if any(e.cid == person.cid and e.event == "CHECKOUT" for e in events):
                kind = "EXIT_FILLED"
            events.append(
                GroundEvent(frame_idx, round(t, 3), person.cid, kind, "EXIT", person.basket.items, "Left store")
            )

    if any(e.cid == person.cid and e.event in {"EXIT_EMPTY", "EXIT_FILLED"} for e in events):
        exit_frame = min(e.frame for e in events if e.cid == person.cid and e.event in {"EXIT_EMPTY", "EXIT_FILLED"})
        if frame_idx > exit_frame:
            person.visible = False


def _lerp_xy(prev: dict, nxt: dict, frame_idx: int) -> tuple[int, int]:
    span = max(1, nxt["at"] - prev["at"])
    alpha = min(1.0, max(0.0, (frame_idx - prev["at"]) / span))
    x1, y1 = prev["xy"]
    x2, y2 = nxt["xy"]
    return int(x1 + (x2 - x1) * alpha), int(y1 + (y2 - y1) * alpha)


def _zone_id(config: StoreConfig, x: int, y: int) -> str | None:
    z = config.zone_at(x, y)
    return z.id if z else None


def _draw_floor(config: StoreConfig) -> np.ndarray:
    img = np.zeros((config.height, config.width, 3), dtype=np.uint8)
    img[:] = (236, 232, 224)
    cv2.rectangle(img, (0, 0), (config.width - 1, 28), (48, 42, 36), -1)
    cv2.putText(
        img,
        f"{config.store_name}  |  sample technique reel (not live CCTV)",
        (12, 20),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.42,
        (240, 240, 240),
        1,
        cv2.LINE_AA,
    )
    colors = {
        "flow": (210, 198, 176),
        "shelf": (186, 214, 168),
        "queue": (168, 196, 230),
        "till": (150, 176, 214),
    }
    for zone in config.zones:
        fill = colors.get(zone.kind, (200, 200, 200))
        cv2.rectangle(img, (zone.x1, zone.y1), (zone.x2, zone.y2), fill, -1)
        cv2.rectangle(img, (zone.x1, zone.y1), (zone.x2, zone.y2), (90, 86, 80), 2)
        cv2.putText(
            img,
            zone.id,
            (zone.x1 + 8, zone.y1 + 18),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.4,
            (40, 40, 40),
            1,
            cv2.LINE_AA,
        )
        if zone.kind == "shelf":
            _draw_shelf_face(img, zone)
    cv2.rectangle(img, (20, 430), (300, 520), (248, 248, 248), -1)
    cv2.putText(img, "Legend", (28, 448), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (20, 20, 20), 1, cv2.LINE_AA)
    cv2.circle(img, (40, 468), 8, (48, 72, 220), -1)
    cv2.putText(img, "Customer", (56, 472), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (20, 20, 20), 1, cv2.LINE_AA)
    cv2.rectangle(img, (34, 488), (50, 502), BASKET_BGR, -1)
    cv2.putText(img, "Filled basket", (56, 500), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (20, 20, 20), 1, cv2.LINE_AA)
    return img


def _draw_shelf_face(img: np.ndarray, zone: Zone) -> None:
    y = zone.y1 + 28
    while y < zone.y2 - 8:
        cv2.line(img, (zone.x1 + 6, y), (zone.x2 - 6, y), (150, 170, 140), 1)
        y += 14


def _draw_people(img: np.ndarray, people: dict[str, PersonState], flashes: list[tuple[int, int]]) -> None:
    for person in people.values():
        if person.basket.abandoned:
            ax, ay = person.basket.ax, person.basket.ay
            cv2.rectangle(img, (ax - 10, ay - 8), (ax + 10, ay + 8), BASKET_BGR, -1)
            cv2.putText(img, "LEFT", (ax - 16, ay - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.3, (20, 20, 140), 1, cv2.LINE_AA)
        if not person.visible:
            continue
        cv2.circle(img, (person.x, person.y), PERSON_RADIUS, person.color, -1)
        cv2.circle(img, (person.x, person.y), PERSON_RADIUS, (20, 20, 20), 1)
        cv2.putText(
            img,
            person.cid,
            (person.x - 14, person.y - 18),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.35,
            (20, 20, 20),
            1,
            cv2.LINE_AA,
        )
        if person.basket.items > 0:
            bx, by = person.x + 18, person.y + 8
            cv2.rectangle(img, (bx - 9, by - 7), (bx + 9, by + 7), BASKET_BGR, -1)
            cv2.putText(img, str(person.basket.items), (bx - 4, by + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.3, (255, 255, 255), 1, cv2.LINE_AA)
    for x, y in flashes:
        cv2.circle(img, (x, y - 22), 10, PICK_FLASH_BGR, -1)


def _compile_truth(config: StoreConfig, events: list[GroundEvent], people: dict[str, PersonState]) -> dict:
    picks_by_zone: dict[str, int] = {}
    stops_by_zone: dict[str, int] = {}
    ignore_by_zone: dict[str, int] = {}
    for e in events:
        if e.event == "PICK":
            picks_by_zone[e.zone] = picks_by_zone.get(e.zone, 0) + e.items
        elif e.event == "STOP":
            stops_by_zone[e.zone] = stops_by_zone.get(e.zone, 0) + 1
        elif e.event == "IGNORE":
            ignore_by_zone[e.zone] = ignore_by_zone.get(e.zone, 0) + 1

    # Stops also implied by dwell+pick: sample technique counts explicit STOP plus PICK dwells as stops
    for e in events:
        if e.event == "PICK":
            stops_by_zone[e.zone] = stops_by_zone.get(e.zone, 0) + 1

    kpis = {
        "customers": len({e.cid for e in events if e.event == "ENTER"}),
        "picks_units": sum(picks_by_zone.values()),
        "stop_events": sum(stops_by_zone.values()),
        "ignore_events": sum(ignore_by_zone.values()),
        "empty_handed_exits": sum(1 for e in events if e.event == "EXIT_EMPTY"),
        "filled_exits": sum(1 for e in events if e.event == "EXIT_FILLED"),
        "abandoned_baskets_at_queue": sum(1 for e in events if e.event == "ABANDON_BASKET"),
        "checkouts": sum(1 for e in events if e.event == "CHECKOUT"),
        "queue_rush_gap_seconds": config.thresholds.queue_rush_gap_seconds,
    }
    return {
        "store_id": config.store_id,
        "kpis": kpis,
        "picks_by_zone": picks_by_zone,
        "stops_by_zone": stops_by_zone,
        "ignore_by_zone": ignore_by_zone,
        "events": [e.__dict__ for e in events],
        "notes": {
            "C01": "Converted: 3 units from Aisle A, billed, left with basket.",
            "C02": "Ignored Aisle B, left empty-handed.",
            "C03": "Picked 2 at promo, waited in rush queue, abandoned filled basket, left empty-handed.",
            "C04": "Picked 1 in Aisle C, ignored Aisle B, billed, left with basket.",
            "C05": "Stopped in Aisle A with no pickup, ignored promo, left empty-handed.",
        },
    }


def _assert_truth_integrity(truth: dict) -> None:
    k = truth["kpis"]
    if k["customers"] != 5:
        raise AssertionError("Sample must contain exactly 5 customers")
    if k["picks_units"] != 6:
        raise AssertionError("Sample pick units must be 6 (2+1+2+1)")
    if k["empty_handed_exits"] != 3:
        raise AssertionError("Sample empty-handed exits must be 3 (C02, C03, C05)")
    if k["filled_exits"] != 2:
        raise AssertionError("Sample filled exits must be 2 (C01, C04)")
    if k["abandoned_baskets_at_queue"] != 1:
        raise AssertionError("Sample must contain exactly 1 rush-abandonment")
    if k["checkouts"] != 2:
        raise AssertionError("Sample checkouts must be 2")
    if truth["picks_by_zone"].get("AISLE_A") != 3:
        raise AssertionError("Aisle A picks must be 3 units")
    if truth["ignore_by_zone"].get("AISLE_B") != 2:
        raise AssertionError("Aisle B ignores must be 2")
