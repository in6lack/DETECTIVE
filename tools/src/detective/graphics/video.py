"""Чистовик: как сжимается ролик плана и как ролики склеиваются со звуком (US-1).

Каждый план сжимается один раз, когда его рисуют; склейка его не пережимает. Звук — сведение без потерь ровно на
отрезок ролика, и сжимается он тоже один раз, уже с громкостью для YouTube (КУ-4). Пик записи намного выше её
громкости, поэтому громкость не поднять одним усилением: звук проходит компрессор, усиливается до цели и упирается в
ограничитель пиков. Сколько усилить, говорит замер: первый — после компрессора, второй — уточняет то, что срезал
ограничитель. Сжатый звук сверяется с поданным кодеру, а пик готового файла — с допустимым: чистовик со сбоем кодера
не выходит (архив PROGRESS, 12.12.2026). У строгого чистовика (загадки) и громкость вне допуска — отказ; всё
проверяется на временном файле, и при отказе прежний готовый файл остаётся.
"""

from __future__ import annotations

from pathlib import Path

from detective import codec
from detective.config import GraphicsConfig, LoudnessConfig
from detective.errors import DetectiveError
from detective.ffmpeg import report
from detective.files import write
from detective.loudness import Loudness, measure

# Кадр из Chrome — JPEG: полный размах яркости и цвета по BT.601. Ролик HD ждут в BT.709 с урезанным размахом —
# так его покажет любой плеер.
COLOR = "scale=in_color_matrix=bt601:in_range=full:out_color_matrix=bt709:out_range=limited,format=yuv420p"
TAGS = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]


def encoding(config: GraphicsConfig) -> list[str]:
    """Как сжимать ролик плана: всё, что идёт в ffmpeg после входа."""
    film = config.film
    return ["-vf", COLOR, "-c:v", "libx264", "-preset", film.preset, "-crf", str(film.crf), *TAGS]


def assemble(
    clips: list[Path], sound: Path, length: int, out: Path, config: GraphicsConfig, *, strict: bool = False
) -> Loudness:
    """Склеить ролики планов со звуком в файл out; sound — сведение на те же length кадров. Вернуть громкость файла.
    strict — громкость вне допуска не выпускает файл, а не только печатается."""
    film = config.film
    listing = out.with_suffix(".ffconcat")
    lines = ["ffconcat version 1.0", *(f"file '{_quoted(clip)}'" for clip in clips)]
    write(listing, ("\n".join(lines) + "\n").encode())
    level = film.loudness
    compressor = _compressor(level)
    gain = level.target_lufs - measure(["-i", str(sound)], compressor, film.timeout_s).lufs
    gain += level.target_lufs - measure(["-i", str(sound)], _chain(compressor, gain, config), film.timeout_s).lufs
    given = codec.pcm(["-i", str(sound)], _chain(compressor, gain, config), film.timeout_s)
    tmp = out.with_name(f".{out.stem}.tmp{out.suffix}")
    try:
        report(
            [
                "-f", "concat", "-safe", "0", "-i", str(listing), *codec.INPUT,
                "-map", "0:v", "-map", "1:a", "-frames:v", str(length),
                "-c:v", "copy", *codec.encoding(film.audio_bitrate), "-movflags", "+faststart", "-y", str(tmp),
            ],
            film.timeout_s,
            given,
        )  # fmt: skip
        codec.verify(given, tmp, config.codec, film.timeout_s)
        made = measure(["-i", str(tmp)], "anull", film.timeout_s)
        if made.peak_db > level.peak_max_db:
            raise DetectiveError(f"пик {made.peak_db:.1f} дБ выше допустимого {level.peak_max_db:g}: чистовик не вышел")
        if strict and abs(made.lufs - level.target_lufs) > level.tolerance_lu:
            aim = f"{level.target_lufs:g} ±{level.tolerance_lu:g}"
            raise DetectiveError(f"громкость {made.lufs:.1f} LUFS мимо цели {aim}: чистовик не вышел")
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)
    return made


def _compressor(level: LoudnessConfig) -> str:
    c = level.compressor
    return (
        f"acompressor=threshold={c.threshold_db:g}dB:ratio={c.ratio:g}:attack={c.attack_ms:g}"
        f":release={c.release_ms:g}:knee={c.knee_db:g}"
    )


def _chain(compressor: str, gain_db: float, config: GraphicsConfig) -> str:
    """Звук целиком: компрессор, усиление и ограничитель; пики ловятся на частоте выше, чем у файла."""
    limiter = config.film.loudness.limiter
    ceiling = 10 ** (limiter.ceiling_db / 20)
    return (
        f"{compressor},volume={gain_db:.2f}dB,aresample={limiter.rate},"
        f"alimiter=limit={ceiling:.4f}:attack={limiter.attack_ms:g}:release={limiter.release_ms:g}:level=false,"
        f"aresample={codec.RATE}"
    )


def _quoted(file: Path) -> str:
    return str(file).replace("'", r"'\''")
