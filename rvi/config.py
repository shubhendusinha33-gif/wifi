from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Zone:
    id: str
    label: str
    kind: str
    x1: int
    y1: int
    x2: int
    y2: int

    def contains(self, x: float, y: float) -> bool:
        return self.x1 <= x <= self.x2 and self.y1 <= y <= self.y2

    def center(self) -> tuple[int, int]:
        return (self.x1 + self.x2) // 2, (self.y1 + self.y2) // 2

    def area(self) -> int:
        return max(1, (self.x2 - self.x1) * (self.y2 - self.y1))


@dataclass(frozen=True)
class Thresholds:
    stop_seconds: float
    ignore_max_seconds: float
    queue_rush_gap_seconds: float
    abandon_confirm_seconds: float
    checkout_seconds: float
    empty_handed_item_threshold: int
    queue_rush_occupancy: int
    max_track_gap_frames: int


@dataclass(frozen=True)
class StoreConfig:
    store_id: str
    store_name: str
    width: int
    height: int
    fps: int
    duration_sec: int
    thresholds: Thresholds
    zones: tuple[Zone, ...]

    def zone_by_id(self, zone_id: str) -> Zone:
        for zone in self.zones:
            if zone.id == zone_id:
                return zone
        raise KeyError(f"Unknown zone: {zone_id}")

    def zone_at(self, x: float, y: float) -> Zone | None:
        hits = [z for z in self.zones if z.contains(x, y)]
        if not hits:
            return None
        return min(hits, key=lambda z: z.area())


def load_store_config(path: str | Path) -> StoreConfig:
    raw: dict[str, Any] = json.loads(Path(path).read_text(encoding="utf-8"))
    video = raw["video"]
    th = raw["thresholds"]
    zones = tuple(
        Zone(
            id=z["id"],
            label=z["label"],
            kind=z["kind"],
            x1=int(z["rect"][0]),
            y1=int(z["rect"][1]),
            x2=int(z["rect"][2]),
            y2=int(z["rect"][3]),
        )
        for z in raw["zones"]
    )
    _assert_unique_ids(zones)
    _assert_rects(zones, video["width"], video["height"])
    return StoreConfig(
        store_id=raw["store_id"],
        store_name=raw["store_name"],
        width=int(video["width"]),
        height=int(video["height"]),
        fps=int(video["fps"]),
        duration_sec=int(video["duration_sec"]),
        thresholds=Thresholds(
            stop_seconds=float(th["stop_seconds"]),
            ignore_max_seconds=float(th["ignore_max_seconds"]),
            queue_rush_gap_seconds=float(th["queue_rush_gap_seconds"]),
            abandon_confirm_seconds=float(th["abandon_confirm_seconds"]),
            checkout_seconds=float(th["checkout_seconds"]),
            empty_handed_item_threshold=int(th["empty_handed_item_threshold"]),
            queue_rush_occupancy=int(th["queue_rush_occupancy"]),
            max_track_gap_frames=int(th["max_track_gap_frames"]),
        ),
        zones=zones,
    )


def _assert_unique_ids(zones: tuple[Zone, ...]) -> None:
    ids = [z.id for z in zones]
    if len(ids) != len(set(ids)):
        raise ValueError("Zone IDs must be unique")


def _assert_rects(zones: tuple[Zone, ...], width: int, height: int) -> None:
    for z in zones:
        if not (0 <= z.x1 < z.x2 <= width and 0 <= z.y1 < z.y2 <= height):
            raise ValueError(f"Invalid zone rect: {z.id}")
