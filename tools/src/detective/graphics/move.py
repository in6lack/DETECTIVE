"""Камера диорамы: где она на каждом кадре плана и не заходит ли туда, где ей нельзя (`docs/TZ/shorts.md`, ФТ-11).

Камера идёт от начального положения к конечному плавно, с разгоном и торможением, и кончает ход на кадре settle. Та же
формула — в `tools/graphics/page/diorama/move.js`; что они совпадают, проверяет общая таблица
`tools/graphics/test/move.json`.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Annotated

from pydantic import Field

from detective.config import Strict
from detective.graphics.diorama import Box, Vec
from detective.graphics.episode import Place


class Pose(Strict):
    """Положение камеры: где она, куда смотрит и угол обзора по вертикали, градусы."""

    at: Vec
    look: Vec
    fov: Annotated[float, Field(gt=0, lt=180)]


class Camera(Strict):
    """Камера плана: from — с чего начинает; to — где кончает ход, без него стоит; until — на каком месте сценария или
    через сколько секунд от начала плана ход кончается, без него — к концу плана."""

    start: Pose = Field(alias="from")
    to: Pose | None = None
    until: Annotated[float, Field(gt=0)] | Place | None = None


def ease(k: float) -> float:
    """Плавный разгон и торможение: доля пути к доле времени."""
    k = min(1.0, max(0.0, k))
    return k * k * (3 - 2 * k)


def pose(camera: Camera, settle: int, frame: int) -> Pose:
    """Камера на кадре frame; ход кончается на кадре settle."""
    end = camera.to
    if end is None:
        return camera.start
    k = ease(frame / settle) if settle > 0 else 1.0
    begin = camera.start

    def mix(a: Vec, b: Vec) -> Vec:
        return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k)

    return Pose(at=mix(begin.at, end.at), look=mix(begin.look, end.look), fov=begin.fov + (end.fov - begin.fov) * k)


@dataclass(frozen=True)
class Bump:
    """Где камера налетела: кадр от начала плана и что не так."""

    frame: int
    what: str


def collide(camera: Camera, settle: int, length: int, things: Iterable[tuple[str, Box]], clear: float) -> Bump | None:
    """Первый кадр, где камера под землёй, внутри предмета, ближе clear к нему или к точке, куда смотрит."""
    near = list(things)
    moving = min(length, settle + 1) if camera.to is not None else 1  # после settle камера стоит
    for frame in range(moving):
        place = pose(camera, settle, frame)
        at = place.at
        if at[1] < 0:
            return Bump(frame, "камера под землёй")
        if math.dist(at, place.look) < clear:
            return Bump(frame, f"камера ближе {clear:g} м к точке, куда смотрит")
        for name, box in near:
            gap = distance(at, box)
            if gap == 0:
                return Bump(frame, f"камера внутри {name}")
            if gap < clear:
                return Bump(frame, f"камера ближе {clear:g} м к {name}: {gap:.2f} м")
    return None


def distance(point: Vec, box: Box) -> float:
    """Расстояние от точки до коробки; внутри — ноль."""
    x0, y0, z0, x1, y1, z1 = box
    dx = max(x0 - point[0], 0.0, point[0] - x1)
    dy = max(y0 - point[1], 0.0, point[1] - y1)
    dz = max(z0 - point[2], 0.0, point[2] - z1)
    return math.sqrt(dx * dx + dy * dy + dz * dz)
