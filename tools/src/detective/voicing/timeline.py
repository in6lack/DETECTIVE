"""Файл времени серии (US-4): когда звучит каждая реплика, слово и ремарка — для графики и субтитров."""

from __future__ import annotations

from collections.abc import Mapping
from itertools import accumulate, pairwise
from typing import Any

from detective.voicing.montage import SceneSound
from detective.voicing.script import Scene

DIGITS = 3  # знаков секунды после запятой


def timeline(
    audio: str,
    duration_s: float,
    scenes: list[Scene],
    sounds: list[SceneSound],
    starts: list[float],
    rate: int,
    pauses: Mapping[str, float],
) -> dict[str, Any]:
    """Всё время — от начала серии, в секундах; pauses — свои паузы ремарок."""
    told = []
    for scene, sound, start in zip(scenes, sounds, starts, strict=True):
        end = start + len(sound.pcm) / rate
        told.append(
            {
                "number": scene.number,
                "title": scene.title,
                "start_s": round(start, DIGITS),
                "end_s": round(end, DIGITS),
                "events": _events(scene, sound, start, end, pauses),
            }
        )
    return {"audio": audio, "duration_s": round(duration_s, DIGITS), "scenes": told}


def _events(
    scene: Scene, sound: SceneSound, start: float, end: float, pauses: Mapping[str, float]
) -> list[dict[str, Any]]:
    """Реплики и ремарки сцены по порядку сценария; ремарки занимают время от прежней реплики до следующей."""
    events: list[dict[str, Any]] = []
    before = start
    for line in (spoken.later(start) for spoken in sound.lines):
        events += _remarks(line.line.remarks, before, line.start_s, pauses)
        events.append(
            {
                "kind": "line",
                "role": line.line.role,
                "narration": line.narration,
                "text": line.line.text,
                "script_line": line.line.at,
                "fragment": line.fragment,
                "start_s": round(line.start_s, DIGITS),
                "end_s": round(line.end_s, DIGITS),
                "words": [
                    {"text": w.text, "start_s": round(w.start_s, DIGITS), "end_s": round(w.end_s, DIGITS)}
                    for w in line.words
                ],
            }
        )
        before = line.end_s
    return events + _remarks(scene.tail, before, end, pauses)


def _remarks(remarks: tuple[str, ...], start: float, end: float, pauses: Mapping[str, float]) -> list[dict[str, Any]]:
    """Ремарки одной тишины. Стоящие подряд делят её по своим паузам, как их складывает сборка: заставка кончается
    там, где начинается следующая картина. Своих пауз нет ни у одной — делить нечем, и тишина у них общая."""
    if any(text in pauses for text in remarks):
        before = list(accumulate((pauses.get(text, 0.0) for text in remarks[:-1]), initial=0.0))
        spans = list(pairwise([*(start + passed for passed in before), end]))
    else:
        spans = [(start, end)] * len(remarks)
    return [
        {"kind": "remark", "text": text, "start_s": round(begin, DIGITS), "end_s": round(until, DIGITS)}
        for text, (begin, until) in zip(remarks, spans, strict=True)
    ]
