"""Основа без цвета: Klein рисует то серым, то рыжим, а картинки серии — тушь на сепии. Красный галстук остаётся."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from detective.config import ToneConfig
from detective.ffmpeg import ffmpeg

LUMA = (0.299, 0.587, 0.114)  # яркость точки, BT.601
RAW = ["-f", "rawvideo", "-pix_fmt", "rgb24"]


def tone(source: Path, out: Path, size: tuple[int, int], config: ToneConfig, timeout_s: float) -> None:
    """Картинка source размера size — в файл out от туши до бумаги, с нетронутым красным."""
    width, height = size
    told = ffmpeg(["-i", str(source), "-vf", f"scale={width}:{height}", "-frames:v", "1", *RAW, "-"], timeout_s)
    rgb = np.frombuffer(told, np.uint8).reshape(height, width, 3).astype(np.float32)
    ink, paper = np.array(config.ink, np.float32), np.array(config.paper, np.float32)
    light = np.minimum(rgb @ np.array(LUMA, np.float32) / 255 / config.white, 1)
    flat = ink + (paper - ink) * light[..., None]
    red, green, blue = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    tie = (
        (red - green > config.red.over_green)
        & (np.abs(green - blue) < config.red.green_blue)
        & (green < config.red.green_max)
    )
    toned = np.where(tie[..., None], rgb, flat).round().astype(np.uint8)
    ffmpeg([*RAW, "-s", f"{width}x{height}", "-i", "-", "-frames:v", "1", "-y", str(out)], timeout_s, toned.tobytes())
