"""Громкость по EBU R128 — тем же замером, каким YouTube меряет ролик (КУ-4): ffmpeg, фильтр ebur128."""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from detective.errors import DetectiveError
from detective.ffmpeg import report

SUMMARY = re.compile(r"Summary:.*?I:\s+(-?[\d.]+|-inf) LUFS.*?Peak:\s+(-?[\d.]+|-inf) dBFS", re.DOTALL)
FLOOR_LUFS = -70.0  # тише этого ebur128 звука не слышит
BLOCK_S = 0.4  # ebur128 слушает кусками по столько: звук короче он не измерит


@dataclass(frozen=True)
class Loudness:
    lufs: float
    peak_db: float  # истинный пик


def measure(source: list[str], chain: str, timeout_s: float, data: bytes | None = None) -> Loudness:
    """Громкость и истинный пик звука после цепочки фильтров; source — вход ffmpeg, data — что подать на него."""
    told = report([*source, "-af", f"{chain},ebur128=peak=true", "-f", "null", "-"], timeout_s, data)
    found = SUMMARY.findall(told)
    if not found:
        raise DetectiveError("ffmpeg не сказал, какой громкости звук")
    lufs, peak = (float(value) for value in found[-1])
    if lufs <= FLOOR_LUFS:
        raise DetectiveError("в звуке нечего слушать: одна тишина")
    return Loudness(lufs, peak)


def lufs(pcm: np.ndarray[tuple[int], np.dtype[np.float32]], rate: int, timeout_s: float) -> float:
    """Громкость отсчётов. Звук короче куска замера дополнен тишиной: щелчок меряется в куске, где прозвучал."""
    short = round(BLOCK_S * rate) - len(pcm)
    padded = np.concatenate([pcm, np.zeros(max(0, short), np.float32)]).astype(np.float32)
    raw = ["-f", "f32le", "-ac", "1", "-ar", str(rate), "-i", "-"]
    return measure(raw, "anull", timeout_s, padded.tobytes()).lufs
