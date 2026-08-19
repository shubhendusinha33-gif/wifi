from __future__ import annotations

from dataclasses import dataclass, field


CUSTOMER_PALETTE: dict[str, tuple[int, int, int]] = {
    "C01": (48, 72, 220),
    "C02": (36, 168, 48),
    "C03": (196, 48, 196),
    "C04": (16, 176, 220),
    "C05": (220, 132, 28),
}

BASKET_BGR = (42, 92, 168)
PICK_FLASH_BGR = (0, 255, 255)
PERSON_RADIUS = 14
BASKET_OFFSET = (18, 8)


@dataclass
class BasketState:
    items: int = 0
    abandoned: bool = False
    ax: int = 0
    ay: int = 0


@dataclass
class PersonState:
    cid: str
    color: tuple[int, int, int]
    x: int
    y: int
    visible: bool = True
    basket: BasketState = field(default_factory=BasketState)
    last_zone: str | None = None


@dataclass
class GroundEvent:
    frame: int
    t_sec: float
    cid: str
    event: str
    zone: str
    items: int
    detail: str


def color_mask_tolerance() -> int:
    return 28
