"""Черновик: неподвижные кадры с номерами планов под звук серии (US-4)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from detective import codec
from detective.config import GraphicsConfig
from detective.ffmpeg import ffmpeg
from detective.files import write
from detective.graphics.jobs import Drawing
from detective.graphics.plans import ScenePlans

FRAMES, LABELS = "draft.ffconcat", "draft.ass"
STYLES = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BorderStyle, Outline, Alignment, MarginL, MarginR, \
MarginV, Encoding
Style: label,{font},{size},&H00FFFFFF,&H60000000,3,{pad},7,{margin},{margin},{margin},1

[Events]
Format: Start, End, Style, Text
"""


@dataclass(frozen=True)
class Reel:
    """Сцены подряд: кадры черновика с длиной каждого и подписи."""

    start: int  # кадр серии, с которого начинается черновик
    length: int
    stills: tuple[tuple[Path, int], ...]  # кадр и сколько кадров он виден
    labels: tuple[tuple[int, int, str], ...]  # начало и конец подписи от начала черновика


def reel(scenes: list[ScenePlans], drawings: list[list[Drawing]], fps: int) -> Reel:
    start = scenes[0].start
    length = sum(scene.length for scene in scenes)
    stills: list[tuple[Path, int]] = []
    labels: list[tuple[int, int, str]] = []
    for drawing in (drawing for scene in drawings for drawing in scene):
        plan = drawing.plan
        seen = [(still.since, still.file) for still in drawing.stills]
        for (since, file), until in zip(seen, [*(since for since, _ in seen[1:]), plan.length], strict=True):
            stills.append((file, until - since))
        at = plan.start - start
        labels.append((at, at + plan.length, f"{plan.label}  {plan.shot.name}  {_clock(plan.start, fps)}"))
    return Reel(start, length, tuple(stills), tuple(labels))


def assemble(made: Reel, sound: Path, out: Path, config: GraphicsConfig) -> None:
    """Собрать черновик в файл out. sound — сведение на те же кадры; сжатый звук сверяется с ним (архив PROGRESS,
    12.12.2026)."""
    draft, fps = config.draft, config.frame.fps
    folder = out.parent
    width = round(config.frame.width * draft.height / config.frame.height / 2) * 2
    write(folder / FRAMES, _concat(made.stills, fps).encode())
    write(folder / LABELS, _labels(made.labels, fps, width, config).encode())
    given = codec.pcm(["-i", str(sound)], "anull", draft.timeout_s)
    tmp = folder / f".{out.stem}.tmp{out.suffix}"
    # Путь к подписям — внутри строки фильтров, где двоеточия и кавычки значат своё; черновик — не в том же месте.
    labels = str(folder / LABELS).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
    try:
        ffmpeg(
            [
                "-f", "concat", "-safe", "0", "-i", str(folder / FRAMES), *codec.INPUT,
                "-filter_complex",
                f"[0:v]scale={width}:{draft.height},fps={fps},ass='{labels}',format=yuv420p[v]",
                "-map", "[v]", "-map", "1:a", "-frames:v", str(made.length),
                "-c:v", "libx264", "-preset", draft.preset, "-tune", "stillimage", "-crf", str(draft.crf),
                *codec.encoding(draft.audio_bitrate), "-movflags", "+faststart", "-y", str(tmp),
            ],
            draft.timeout_s,
            given,
        )  # fmt: skip
        codec.verify(given, tmp, config.codec, draft.timeout_s)
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)


def _concat(stills: tuple[tuple[Path, int], ...], fps: int) -> str:
    """Список кадров. Без framerate ffmpeg мерил бы время кадра своими 1/25 секунды; длины последнего кадра он не
    соблюдает, поэтому тот повторён, а лишнее отрежет сборка."""
    lines = ["ffconcat version 1.0"]
    for file, frames in (*stills, stills[-1]):
        name = str(file).replace("'", r"'\''")
        lines += [f"file '{name}'", f"option framerate {fps}", f"duration {frames / fps:.6f}"]
    return "\n".join(lines) + "\n"


def _labels(labels: tuple[tuple[int, int, str], ...], fps: int, width: int, config: GraphicsConfig) -> str:
    draft = config.draft
    head = STYLES.format(
        width=width, height=draft.height, font=draft.label_font, size=draft.label_px,
        pad=draft.label_px // 4, margin=draft.label_px,
    )  # fmt: skip
    lines = (f"Dialogue: {_ass(start, fps)},{_ass(end, fps)},label,{text}\n" for start, end, text in labels)
    return head + "".join(lines)


def _ass(frame: int, fps: int) -> str:
    """Время подписи: часы, минуты, секунды, сотые. Сотые грубее кадра, поэтому граница — на полкадра раньше него."""
    hundredths = max(0, round((frame - 0.5) * 100 / fps))
    return f"{hundredths // 360000}:{hundredths // 6000 % 60:02d}:{hundredths // 100 % 60:02d}.{hundredths % 100:02d}"


def _clock(frame: int, fps: int) -> str:
    seconds = frame // fps
    return f"{seconds // 60}:{seconds % 60:02d}"
