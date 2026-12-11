"""Файл времени серии (US-4): когда звучит каждая реплика, слово и ремарка — для графики и субтитров."""

from __future__ import annotations

from typing import Any

from detective.voicing.montage import SceneSound
from detective.voicing.script import Scene

DIGITS = 3  # знаков секунды после запятой


def timeline(
    audio: str, duration_s: float, scenes: list[Scene], sounds: list[SceneSound], starts: list[float], rate: int
) -> dict[str, Any]:
    """Всё время — от начала серии, в секундах."""
    told = []
    for scene, sound, start in zip(scenes, sounds, starts, strict=True):
        end = start + len(sound.pcm) / rate
        told.append(
            {
                "number": scene.number,
                "title": scene.title,
                "start_s": round(start, DIGITS),
                "end_s": round(end, DIGITS),
                "events": _events(scene, sound, start, end),
            }
        )
    return {"audio": audio, "duration_s": round(duration_s, DIGITS), "scenes": told}


def _events(scene: Scene, sound: SceneSound, start: float, end: float) -> list[dict[str, Any]]:
    """Реплики и ремарки сцены по порядку сценария; ремарка занимает время от прежней реплики до следующей."""
    events: list[dict[str, Any]] = []
    before = start
    for line in (spoken.later(start) for spoken in sound.lines):
        events += _remarks(line.line.remarks, before, line.start_s)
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
    return events + _remarks(scene.tail, before, end)


def _remarks(remarks: tuple[str, ...], start: float, end: float) -> list[dict[str, Any]]:
    return [
        {"kind": "remark", "text": text, "start_s": round(start, DIGITS), "end_s": round(end, DIGITS)}
        for text in remarks
    ]
