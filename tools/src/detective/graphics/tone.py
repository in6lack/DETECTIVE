"""Цвет серии: Klein рисует то серым, то рыжим, ChatGPT желтит и бурит, а картинки серии — тушь на сепии. Картинка
получает её тушь и бумагу, красный галстук остаётся."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from detective.config import ToneConfig
from detective.ffmpeg import ffmpeg

LUMA = (0.299, 0.587, 0.114)  # яркость точки, BT.601
RAW = ["-f", "rawvideo", "-pix_fmt", "rgb24"]
DARKEST = 1 / 255  # темнее бумаги не бывает: у сплошь чёрной картинки измерять нечего


@dataclass(frozen=True)
class Paper:
    """Где у картинки бумага: level — её яркость, 0–1; без неё — яркость, которой не ярче доля точек share."""

    level: float | None = None
    share: float = 1

    def of(self, light: NDArray[np.floating]) -> float:
        return self.level or max(float(np.quantile(light, self.share)), DARKEST)


def tone(source: Path, out: Path, size: tuple[int, int], config: ToneConfig, paper: Paper, timeout_s: float) -> None:
    """Картинка source размера size — в файл out от туши до бумаги, с нетронутым красным."""
    width, height = size
    told = ffmpeg(["-i", str(source), "-vf", f"scale={width}:{height}", "-frames:v", "1", *RAW, "-"], timeout_s)
    rgb = np.frombuffer(told, np.uint8).reshape(height, width, 3).astype(np.float32)
    ink, sheet = np.array(config.ink, np.float32), np.array(config.paper, np.float32)
    light = rgb @ np.array(LUMA, np.float32) / 255
    flat = ink + (sheet - ink) * np.minimum(light / paper.of(light), 1)[..., None]
    red, green, blue = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    over = red - green
    tie = (
        (over > config.red.over_green)
        & (over > config.red.over_green_share * red)
        & (np.abs(green - blue) < config.red.green_blue_share * red)
    )
    toned = np.where(tie[..., None], rgb, flat).round().astype(np.uint8)
    ffmpeg([*RAW, "-s", f"{width}x{height}", "-i", "-", "-frames:v", "1", "-y", str(out)], timeout_s, toned.tobytes())
