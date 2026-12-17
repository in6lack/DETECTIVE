"""Звук: чтение и запись через ffmpeg, темп, разрез в тишине (ФТ-3)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from detective.config import AudioConfig, CutConfig, WallConfig
from detective.ffmpeg import ffmpeg

type Pcm = np.ndarray[tuple[int], np.dtype[np.float32]]

FLOOR = 1e-9  # чтобы не брать логарифм нуля
LOSSLESS = ["-c:a", "flac", "-sample_fmt", "s32"]  # FLAC из s32 ffmpeg пишет 24-битным


@dataclass(frozen=True)
class Cut:
    at: int  # отсчёт
    db: float  # громкость на разрезе


class Audio:
    def __init__(self, config: AudioConfig) -> None:
        self._config = config
        self.rate = config.rate

    @property
    def _raw(self) -> list[str]:
        return ["-f", "f32le", "-ac", "1", "-ar", str(self.rate)]

    def read(self, path: Path, chain: str | None = None) -> Pcm:
        """Звук файла; chain — фильтры ffmpeg по дороге."""
        filters = ["-af", chain] if chain else []
        return self._pcm(self._ffmpeg(["-i", str(path), *filters, *self._raw, "-"]))

    def write(self, path: Path, pcm: Pcm) -> None:
        """MP3 или, по расширению .flac, без потерь — целиком или никак: файл готовится рядом и заменяет прежний."""
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.stem}.tmp{path.suffix}")
        codec = LOSSLESS if path.suffix == ".flac" else ["-b:a", self._config.bitrate]
        self._ffmpeg([*self._raw, "-i", "-", *codec, "-y", str(tmp)], pcm.tobytes())
        tmp.replace(path)

    def tempo(self, pcm: Pcm, tempo: float) -> Pcm:
        """Темп без смены высоты голоса."""
        if tempo == 1.0 or not len(pcm):
            return pcm
        return self._pcm(
            self._ffmpeg([*self._raw, "-i", "-", "-filter:a", f"atempo={tempo:g}", *self._raw, "-"], pcm.tobytes())
        )

    def muffled(self, pcm: Pcm, wall: WallConfig) -> Pcm:
        """Голос за стеной. Длиннее исходного на отзвук."""
        delays, levels = ("|".join(f"{told:g}" for told in part) for part in (wall.echo.keys(), wall.echo.values()))
        chain = (
            f"apad=pad_dur={wall.tail_s:g},lowpass=f={wall.high_hz:g}:p=2,lowpass=f={wall.dull_hz:g}:p=1,"
            f"highpass=f={wall.low_hz:g},aecho=1:{wall.direct:g}:{delays}:{levels}"
        )
        return self._pcm(self._ffmpeg([*self._raw, "-i", "-", "-af", chain, *self._raw, "-"], pcm.tobytes()))

    def resampled(self, pcm: Pcm, rate: int) -> Pcm:
        return self._pcm(self._ffmpeg([*self._raw, "-i", "-", "-f", "f32le", "-ar", str(rate), "-"], pcm.tobytes()))

    def silence(self, seconds: float) -> Pcm:
        return np.zeros(round(seconds * self.rate), np.float32)

    def _ffmpeg(self, args: list[str], data: bytes | None = None) -> bytes:
        return ffmpeg(args, self._config.timeout_s, data)

    @staticmethod
    def _pcm(raw: bytes) -> Pcm:
        return np.frombuffer(raw, np.float32)


def loudness(pcm: Pcm) -> float:
    """Громкость отрезка в дБ."""
    return float(20 * np.log10(np.sqrt(np.mean(np.square(pcm, dtype=np.float64))) + FLOOR)) if len(pcm) else -np.inf


def level(pcm: Pcm, rate: int, config: CutConfig) -> float:
    """Громкость речи в дБ: тишина между словами не в счёт."""
    window = max(1, round(config.window_s * rate))
    frames = [pcm[start : start + window] for start in range(0, len(pcm), window)]
    heard = [frame for frame in frames if loudness(frame) >= config.quiet_db]
    return loudness(np.concatenate(heard)) if heard else -np.inf


def quiet_cut(
    pcm: Pcm, rate: int, at_s: float, config: CutConfig, word_s: float | None = None, speech_s: float | None = None
) -> Cut | None:
    """Где резать у границы at_s: в самом тихом месте паузы, ближайшей к ней. Граница сервиса неточна, но пауза всегда
    рядом — не дальше before_s до неё и after_s после; пауза дальше стоит уже за словом. word_s — где по меткам
    сервиса начинается слово перед границей: пауза перед ним — не та. speech_s — где по ним начинается первое слово
    за границей: сервис отводит время и пометке «как сказать», и пауза бывает в её конце. None — паузы рядом нет."""
    window = max(1, round(config.window_s * rate))
    at = round(at_s * rate)
    reach, shortest = round(config.scan_s * rate), config.min_s * rate
    earliest, latest = at - round(config.before_s * rate), at + round(config.after_s * rate)
    if word_s is not None:
        earliest = max(earliest, round((word_s + config.word_s) * rate))
    speech = at if speech_s is None else max(at, round(speech_s * rate))
    latest = max(latest, speech)
    best: tuple[int, list[tuple[int, float]]] | None = None
    for run in _quiet_runs(pcm, max(0, at - reach), min(len(pcm), speech + reach), window, config.quiet_db):
        start, end = run[0][0], run[-1][0] + window
        if end - start < shortest or end < earliest or start > latest:
            continue
        distance = max(start - at, at - end, 0)
        if best is None or distance < best[0]:
            best = distance, run
    if best is None:
        return None
    start, db = min(best[1], key=lambda frame: frame[1])
    return Cut(start + window // 2, db)


def _quiet_runs(pcm: Pcm, first: int, last: int, window: int, quiet_db: float) -> list[list[tuple[int, float]]]:
    """Отрезки тишины: окна подряд тише quiet_db — начало окна и его громкость."""
    runs: list[list[tuple[int, float]]] = []
    ongoing = False
    for start in range(first, last - window + 1, window):
        db = loudness(pcm[start : start + window])
        if db < quiet_db:
            if not ongoing:
                runs.append([])
            runs[-1].append((start, db))
        ongoing = db < quiet_db
    return runs


def sounding(pcm: Pcm, rate: int, config: CutConfig) -> tuple[int, int]:
    """Где звучит запись: отсчёты первого и последнего звука. Одна тишина — пустой отрезок."""
    window = max(1, round(config.window_s * rate))
    loud = [c for c in range(0, len(pcm), window) if loudness(pcm[c : c + window]) >= config.quiet_db]
    return (loud[0], min(len(pcm), loud[-1] + window)) if loud else (0, 0)


def widened(sound: tuple[int, int], length: int, margin: int) -> tuple[int, int]:
    """Звук с тишиной margin по краям — сколько её есть в записи длины length. Пустой отрезок так и остаётся пустым."""
    first, last = sound
    return (max(0, first - margin), min(length, last + margin)) if first < last else (0, 0)
