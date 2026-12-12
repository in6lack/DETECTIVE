"""Время серии (`out/<дело>/timeline.json`) и места в нём: слова сценария и ремарки (ФТ-1)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from detective.config import Strict
from detective.errors import DetectiveError
from detective.voicing.timing import SPOKEN, WORD

START = "start"
PREVIEW_WORDS = 6  # сколько слов показать в списке совпадений


class Told(BaseModel):
    model_config = ConfigDict(frozen=True)


class Word(Told):
    text: str
    start_s: float
    end_s: float


class LineEvent(Told):
    kind: Literal["line"]
    role: str
    text: str
    start_s: float
    end_s: float
    words: tuple[Word, ...]


class RemarkEvent(Told):
    kind: Literal["remark"]
    text: str
    start_s: float
    end_s: float


class SceneTime(Told):
    number: int
    title: str
    start_s: float
    end_s: float
    events: tuple[Annotated[LineEvent | RemarkEvent, Field(discriminator="kind")], ...]


class Episode(Told):
    duration_s: float
    scenes: tuple[SceneTime, ...]

    def end_of(self, scene: SceneTime) -> float:
        """До какой секунды идут планы сцены: до начала следующей, в последней — до конца серии."""
        after = [other.start_s for other in self.scenes if other.number == scene.number + 1]
        return after[0] if after else self.duration_s


def read_episode(told: dict[str, Any]) -> Episode:
    try:
        return Episode.model_validate(told)
    except ValidationError as exc:
        raise DetectiveError(f"файл времени серии не по форме, соберите её заново (voice): {exc}") from exc


class Place(Strict):
    """Место в сцене: её начало, цитата из одного абзаца или ремарка."""

    start: bool = False
    quote: str | None = None
    remark: str | None = None
    role: str | None = None  # кто говорит: если цитата встречается не раз
    nth: int | None = Field(default=None, ge=1)  # которая по счёту
    edge: Literal["start", "end"] = "start"
    plus_s: float = 0.0  # сдвиг

    @model_validator(mode="before")
    @classmethod
    def _short(cls, data: Any) -> Any:
        if isinstance(data, str):
            return {"start": True} if data == START else {"quote": data}
        return data

    @model_validator(mode="after")
    def _one(self) -> Self:
        if sum((self.start, self.quote is not None, self.remark is not None)) != 1:
            raise ValueError("место — это start, цитата или ремарка: что-то одно")
        if self.start and (self.role, self.nth, self.edge, self.plus_s) != (None, None, "start", 0.0):
            raise ValueError("у начала сцены уточнений нет")
        if self.remark is not None and self.role is not None:
            raise ValueError("у ремарки роли нет")
        if self.quote is not None and not _sounds(self.quote):
            raise ValueError("в цитате нет слов")
        return self

    def __str__(self) -> str:
        return START if self.start else f"«{self.quote or self.remark}»"


@dataclass(frozen=True)
class Span:
    """Сколько звучит место, в секундах от начала серии."""

    start_s: float
    end_s: float


class PlaceError(DetectiveError):
    """Места в сцене нет, или таких мест несколько."""


def find(scene: SceneTime, place: Place) -> Span:
    """Где в серии звучит место."""
    if place.start:
        return Span(scene.start_s, scene.start_s)
    if place.remark is not None:
        wanted = place.remark.strip()
        found = [("ремарка", e.start_s, e.end_s) for e in scene.events if e.kind == "remark" and e.text == wanted]
    else:
        assert place.quote is not None  # иначе место не прошло бы проверку
        found = list(_quoted(scene, place.quote, place.role))
    if not found:
        raise PlaceError(f"в сцене {scene.number} нет {'ремарки' if place.remark else 'слов'} {place}")
    if place.nth is None and len(found) > 1:
        listed = "; ".join(f"{who} на {stamp(start)}" for who, start, _ in found)
        raise PlaceError(f"{place} — в сцене {scene.number} таких мест {len(found)}: {listed}; уточните role или nth")
    if (place.nth or 1) > len(found):
        raise PlaceError(f"{place} — в сцене {scene.number} таких мест {len(found)}, а нужно {place.nth}-е")
    _, start, end = found[(place.nth or 1) - 1]
    if place.edge == "end":
        start = end
    return Span(start + place.plus_s, end + place.plus_s)


def said(scene: SceneTime, start_s: float, end_s: float) -> str:
    """Слова, которые начинаются на отрезке серии."""
    words = (w.text for e in scene.events if e.kind == "line" for w in e.words if start_s <= w.start_s < end_s)
    return " ".join(words)


def stamp(seconds: float) -> str:
    """Время серии с десятыми: 7:28.3."""
    tenths = round(seconds * 10)
    return f"{tenths // 600}:{tenths % 600 // 10:02d}.{tenths % 10}"


def _quoted(scene: SceneTime, quote: str, role: str | None) -> Iterable[tuple[str, float, float]]:
    wanted = _sounds(quote)
    for event in scene.events:
        if event.kind != "line" or role not in (None, event.role):
            continue
        spoken = [_sound(word.text) for word in event.words]
        for first in range(len(spoken) - len(wanted) + 1):
            if spoken[first : first + len(wanted)] == wanted:
                yield event.role, event.words[first].start_s, event.words[first + len(wanted) - 1].end_s


def _sounds(text: str) -> list[str]:
    """Слова цитаты — так же, как их делит файл времени."""
    return [_sound(match[0]) for match in WORD.finditer(text)]


def _sound(word: str) -> str:
    """Слово без знаков по краям и без разницы в буквах и апострофах."""
    found = SPOKEN.search(word)
    return (found[0] if found else word).replace("’", "'").casefold()
