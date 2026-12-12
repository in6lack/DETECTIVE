"""Чистовик: как сжимается ролик плана и как ролики склеиваются со звуком серии (US-1).

Каждый план сжимается один раз, когда его рисуют; склейка его не пережимает. Звук берётся из серии без потерь и
сжимается тоже один раз, уже с громкостью для YouTube (КУ-4). Пик записи намного выше её громкости, поэтому громкость
не поднять одним усилением: речь проходит компрессор, усиливается до цели и упирается в ограничитель пиков. Сколько
усилить, говорит замер: первый — после компрессора, второй — уточняет то, что срезал ограничитель.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from detective.config import GraphicsConfig, LoudnessConfig
from detective.errors import DetectiveError
from detective.ffmpeg import report
from detective.files import write

# Кадр из Chrome — JPEG: полный размах яркости и цвета по BT.601. Ролик HD ждут в BT.709 с урезанным размахом —
# так его покажет любой плеер.
COLOR = "scale=in_color_matrix=bt601:in_range=full:out_color_matrix=bt709:out_range=limited,format=yuv420p"
TAGS = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
SUMMARY = re.compile(r"Summary:.*?I:\s+(-?[\d.]+|-inf) LUFS.*?Peak:\s+(-?[\d.]+|-inf) dBFS", re.DOTALL)
LUFS_FLOOR = -70.0  # тише этого ebur128 звука не слышит


@dataclass(frozen=True)
class Loudness:
    lufs: float
    peak_db: float  # истинный пик


def encoding(config: GraphicsConfig) -> list[str]:
    """Как сжимать ролик плана: всё, что идёт в ffmpeg после входа."""
    film = config.film
    return ["-vf", COLOR, "-c:v", "libx264", "-preset", film.preset, "-crf", str(film.crf), *TAGS]


def assemble(clips: list[Path], sound: Path, start: int, length: int, out: Path, config: GraphicsConfig) -> Loudness:
    """Склеить ролики планов со звуком серии в файл out; start и length — кадры серии. Вернуть громкость файла."""
    film, fps = config.film, config.frame.fps
    listing = out.with_suffix(".ffconcat")
    lines = ["ffconcat version 1.0", *(f"file '{_quoted(clip)}'" for clip in clips)]
    write(listing, ("\n".join(lines) + "\n").encode())
    trim = f"atrim=start={start / fps:.6f}:end={(start + length) / fps:.6f},asetpts=PTS-STARTPTS"
    level = film.loudness
    compressor = f"{trim},{_compressor(level)}"
    gain = level.target_lufs - _measure(["-i", str(sound)], compressor, film.timeout_s).lufs
    gain += level.target_lufs - _measure(["-i", str(sound)], _chain(compressor, gain, config), film.timeout_s).lufs
    tmp = out.with_name(f".{out.stem}.tmp{out.suffix}")
    report(
        [
            "-f", "concat", "-safe", "0", "-i", str(listing), "-i", str(sound),
            "-filter_complex", f"[1:a]{_chain(compressor, gain, config)}[a]",
            "-map", "0:v", "-map", "[a]", "-frames:v", str(length),
            "-c:v", "copy", "-c:a", "aac", "-b:a", film.audio_bitrate, "-movflags", "+faststart", "-y", str(tmp),
        ],
        film.timeout_s,
    )  # fmt: skip
    made = _measure(["-i", str(tmp)], "anull", film.timeout_s)
    tmp.replace(out)
    return made


def _compressor(level: LoudnessConfig) -> str:
    c = level.compressor
    return (
        f"acompressor=threshold={c.threshold_db:g}dB:ratio={c.ratio:g}:attack={c.attack_ms:g}"
        f":release={c.release_ms:g}:knee={c.knee_db:g}"
    )


def _chain(compressor: str, gain_db: float, config: GraphicsConfig) -> str:
    """Звук целиком: компрессор, усиление и ограничитель; пики ловятся на частоте выше, чем у файла."""
    limiter, rate = config.film.loudness.limiter, config.film.audio_rate
    ceiling = 10 ** (limiter.ceiling_db / 20)
    return (
        f"{compressor},volume={gain_db:.2f}dB,aresample={limiter.rate},"
        f"alimiter=limit={ceiling:.4f}:attack={limiter.attack_ms:g}:release={limiter.release_ms:g}:level=false,"
        f"aresample={rate}"
    )


def _measure(source: list[str], chain: str, timeout_s: float) -> Loudness:
    """Громкость и истинный пик звука после цепочки фильтров."""
    told = report([*source, "-af", f"{chain},ebur128=peak=true", "-f", "null", "-"], timeout_s)
    found = SUMMARY.findall(told)
    if not found:
        raise DetectiveError("ffmpeg не сказал, какой громкости звук")
    lufs, peak = (float(value) for value in found[-1])
    if lufs <= LUFS_FLOOR:
        raise DetectiveError("в звуке нечего слушать: одна тишина")
    return Loudness(lufs, peak)


def _quoted(file: Path) -> str:
    return str(file).replace("'", r"'\''")
