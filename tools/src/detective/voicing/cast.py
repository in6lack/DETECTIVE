"""Голоса ролей: постоянные — `series/voices.yaml`, дела — `cases/<дело>/voices.yaml`."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field

from detective.config import Strict, load
from detective.errors import DetectiveError
from detective.voicing.script import Line, Scene
from detective.voicing.service import Turn

FILE = "voices.yaml"


class Narration(Strict):
    """Как роль рассказывает за кадром."""

    direction: str = Field(pattern=r"^[^\[\]]+$")  # ремарка актёру, по-английски: сервис получает её в скобках
    tempo: float = Field(ge=0.5, le=2.0)
    sentence_s: float = Field(ge=0)  # сколько тишины добавить между фразами,
    paragraph_s: float = Field(ge=0)  # между абзацами рассказа
    turn_s: float = Field(ge=0)  # и между рассказом и диалогом


class Voice(Strict):
    voice: str  # номер голоса в сервисе
    name: str  # как он там называется
    tempo: float = Field(default=1.0, ge=0.5, le=2.0)  # доля от скорости записи; пределы — фильтра atempo
    gain_db: float = Field(default=0.0, ge=-20, le=20)  # на сколько громче записи: библиотека пишет голоса по-разному
    narration: Narration | None = None  # есть у рассказчика: его реплики без (aloud) — рассказ за кадром


class SeriesVoices(Strict):
    model: str
    voices: dict[str, Voice]


class CaseVoices(Strict):
    voices: dict[str, Voice]


class Cast(Strict):
    model: str
    voices: dict[str, Voice]

    def narration(self, line: Line) -> Narration | None:
        """Как читать реплику за кадром; None — она звучит в сцене."""
        return None if line.aloud else self.voices[line.role].narration

    def tempo(self, line: Line) -> float:
        narration = self.narration(line)
        return narration.tempo if narration else self.voices[line.role].tempo

    def gain(self, line: Line) -> float:
        return self.voices[line.role].gain_db

    def turn(self, line: Line) -> Turn:
        """Что уходит в сервис: текст, а перед ним в квадратных скобках — манера рассказа и пометка реплики."""
        narration = self.narration(line)
        directions = [d for d in (narration.direction if narration else None, line.direction) if d]
        text = f"[{', '.join(directions)}] {line.text}" if directions else line.text
        return Turn(self.voices[line.role].voice, text)


def load_cast(series: Path, case: Path) -> Cast:
    common, own = load(series / FILE, SeriesVoices), load(case / FILE, CaseVoices)
    if both := sorted(common.voices.keys() & own.voices.keys()):
        raise DetectiveError(f"голос задан и серии, и делу: {', '.join(both)}")
    return Cast(model=common.model, voices={**common.voices, **own.voices})


def check_cast(scenes: list[Scene], cast: Cast) -> None:
    """У каждой роли сценария есть голос (US-1.4)."""
    missing: dict[str, int] = {}
    for line in (line for scene in scenes for line in scene.lines):
        if line.role not in cast.voices:
            missing.setdefault(line.role, line.at)
    if missing:
        raise DetectiveError("нет голоса: " + ", ".join(f"{role} (строка {at})" for role, at in missing.items()))
