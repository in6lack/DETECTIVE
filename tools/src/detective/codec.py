"""Звук ролика: сжатие в Opus и сверка сжатого с поданным (архив PROGRESS, 12.12.2026).

Встроенный в ffmpeg кодер AAC на отдельных местах голоса щёлкал: ошибка до 0,8 полной шкалы при обычной 0,001–0,003,
пик выше нуля. Opus от libopus YouTube называет для MP4 наравне с AAC-LC; на звуке семи сцен у него щелчков нет.

Сверка ловит грубый сбой кодера: окно, где сжатый звук разошёлся с поданным больше допуска. Форму волны Opus держит не
точно — он хранит энергию полос, а не отсчёты, — поэтому мера абсолютная, а не к громкости места. Худшее окно у Opus на
семи сценах — 0,135, щелчки AAC — от 0,3. Слабый щелчок в тихом месте такая сверка пропустит.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from detective.config import CodecConfig
from detective.errors import DetectiveError
from detective.ffmpeg import ffmpeg
from detective.voicing.studio import clock

RATE = 48000  # Opus работает на этой частоте: другую он пересчитал бы сам
SHOWN = 5  # столько мест сбоя назвать в отказе
BLOCK_WINDOWS = 6000  # сверять кусками по столько окон: серия целиком — сотни мегабайт
PCM = ["-f", "f32le", "-ac", "1", "-ar", str(RATE)]
INPUT = [*PCM, "-i", "-"]  # вход ffmpeg для звука, поданного отсчётами


def pcm(source: list[str], chain: str, timeout_s: float) -> bytes:
    """Звук, который пойдёт в кодер: вход source после цепочки фильтров, отсчётами на частоте Opus."""
    return ffmpeg([*source, "-af", chain, *PCM, "-"], timeout_s)


def encoding(bitrate: str) -> list[str]:
    """Как сжимать звук ролика: всё, что идёт в ffmpeg после входов."""
    return ["-c:a", "libopus", "-b:a", bitrate]


def verify(given: bytes, made: Path, check: CodecConfig, timeout_s: float) -> None:
    """Отказ, если звук файла made разошёлся с поданным кодеру given. Звука, которого в файле нет, считается тишиной."""
    want = np.frombuffer(given, np.float32)
    got = np.frombuffer(ffmpeg(["-i", str(made), "-vn", *PCM, "-"], timeout_s), np.float32)
    got = np.concatenate([got[: len(want)], np.zeros(max(0, len(want) - len(got)), np.float32)])
    window = round(check.window_ms / 1000 * RATE)
    block = window * BLOCK_WINDOWS
    bad: list[tuple[int, float]] = []
    for start in range(0, len(want), block):
        part = np.abs(got[start : start + block] - want[start : start + block])
        part = np.pad(part, (0, -len(part) % window))
        worst = part.reshape(-1, window).max(axis=1)
        bad += [(start + int(i) * window, float(worst[i])) for i in np.flatnonzero(worst > check.click)]
    if bad:
        places = ", ".join(f"{clock(at / RATE)} ({error:.2f})" for at, error in bad[:SHOWN])
        more = f" и ещё {len(bad) - SHOWN}" if len(bad) > SHOWN else ""
        raise DetectiveError(
            f"кодер исказил звук: {places}{more} — расхождение с поданным выше допуска {check.click:g}"
        )
