"""Звук ролика: сжатие в Opus и сверка сжатого с поданным (архив PROGRESS, 12.12.2026)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pytest

from detective import codec
from detective.config import CodecConfig
from detective.errors import DetectiveError

CHECK = CodecConfig(click=0.25, window_ms=10)
TIMEOUT_S = 60


def voice(seconds: float) -> np.ndarray[tuple[int], np.dtype[np.float32]]:
    """Звук вроде речи: два тона, громкость то растёт, то падает."""
    t = np.arange(round(seconds * codec.RATE)) / codec.RATE
    swell = 0.5 + 0.5 * np.sin(2 * np.pi * 3 * t) ** 2
    return (0.3 * swell * (np.sin(2 * np.pi * 220 * t) + 0.5 * np.sin(2 * np.pi * 1300 * t))).astype(np.float32)


def encoded(pcm: np.ndarray[tuple[int], np.dtype[np.float32]], out: Path) -> Path:
    args = ["ffmpeg", "-v", "error", *codec.INPUT, *codec.encoding("128k"), "-y", str(out)]
    subprocess.run(args, input=pcm.tobytes(), capture_output=True, check=True)
    return out


def test_clean_encoding_passes(tmp_path: Path) -> None:
    given = voice(2)
    codec.verify(given.tobytes(), encoded(given, tmp_path / "a.mp4"), CHECK, TIMEOUT_S)


def test_click_the_encoder_made_is_refused_with_its_time(tmp_path: Path) -> None:
    """Сбой кодера: в сжатом звуке всплеск, которого не было в поданном. Так AAC щёлкал в сцене 2 (12.12.2026)."""
    given = voice(2)
    broken = given.copy()
    at = round(1.3 * codec.RATE)
    broken[at : at + 96] += np.where(np.arange(96) % 2, 0.6, -0.6).astype(np.float32)
    with pytest.raises(DetectiveError, match=r"кодер исказил звук: 0:01"):
        codec.verify(given.tobytes(), encoded(broken, tmp_path / "a.mp4"), CHECK, TIMEOUT_S)


def test_lost_sound_is_refused(tmp_path: Path) -> None:
    given = voice(2)
    with pytest.raises(DetectiveError, match="кодер исказил звук"):
        codec.verify(given.tobytes(), encoded(given[: len(given) // 2], tmp_path / "a.mp4"), CHECK, TIMEOUT_S)
