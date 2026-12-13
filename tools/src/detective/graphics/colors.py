"""Красное до слов выдаёт разгадку (`docs/TZ/shorts.md`, ФТ-5): какой цвет считается красным канала."""

from __future__ import annotations

import math
import re

from detective.errors import DetectiveError

RED = (0xB3, 0x12, 0x1D)  # красный канала
WORDS = ("none", "transparent", "currentcolor", "inherit")  # цвета словом, в которых красного нет
HEX = re.compile(r"#([0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")
NUMBER = r"\s*(\d+(?:\.\d+)?)\s*"
RGB = re.compile(rf"rgba?\({NUMBER},{NUMBER},{NUMBER}(?:,{NUMBER})?\)")
CHANNEL = 255  # больше канала не бывает: rgb(999, 0, 0) рисуется как rgb(255, 0, 0)


def is_red(value: str, delta_e: float, where: str) -> bool:
    """Красный ли цвет. Цвет словом, кроме тех, где красного нет, и ссылка на краску — отказ: их не проверить."""
    text = value.strip()
    if not text or text.lower() in WORDS:
        return False
    if (found := HEX.fullmatch(text)) is not None:
        digits = found[1]
        if len(digits) <= 4:
            digits = "".join(char * 2 for char in digits)
        rgb = (int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16))
    elif (found := RGB.fullmatch(text)) is not None:
        r, g, b = (min(CHANNEL, round(float(found[channel]))) for channel in (1, 2, 3))
        rgb = (r, g, b)
    else:
        raise DetectiveError(f"{where}: цвет «{value}» — пишите числом, #rrggbb или rgb(): иначе его не проверить")
    return distance(rgb, RED) < delta_e


def distance(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    """Разница цветов ΔE76: расстояние в пространстве Lab, где оно близко к тому, как цвет видит глаз."""
    return math.dist(_lab(a), _lab(b))


def _lab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    def linear(channel: int) -> float:
        c = channel / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(c) for c in rgb)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t: float) -> float:
        return t ** (1 / 3) if t > (6 / 29) ** 3 else t / (3 * (6 / 29) ** 2) + 4 / 29

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)
