"""Звук работы: `sound.yaml` дела или загадки — паузы по ремаркам, таймер загадки, шумы и музыка сцен;
`series/sounds.yaml` — файлы фонотеки, которые лежат в `sounds/` (US-5, ФТ-10, ФТ-12)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, RootModel, model_validator

from detective.config import Level, Strict, load
from detective.graphics.episode import Place

SCORE = "sound.yaml"
ONCE = ("flash", "click", "lamp")  # звуки кода, которые звучат один раз
LASTING = ("pencil", "clock", "telephone")  # и те, что звучат до места to
CODE = ONCE + LASTING
type Edge = Literal["cut", "fade"]


class Sound(Strict):
    """Звук сцены: что звучит, с какого места и до какого. Без to файл звучит до своего конца, но не дольше сцены."""

    play: str  # имя файла из списка фонотеки или звук кода
    at: Place
    to: Place | None = None
    level: Level | None = None  # громкость к голосу; у звуков кода по умолчанию — из config.yaml
    under: Level | None = None  # громкость музыки под речью; по умолчанию — sound.under_speech_db из config.yaml
    begin: Edge = "cut"
    end: Edge = "fade"
    loop: bool = False  # повторять файл, пока не придёт to
    from_s: float = Field(default=0.0, ge=0)  # с какой секунды файла
    record: bool = False  # как с пластинки граммофона

    @model_validator(mode="after")
    def _whole(self) -> Self:
        if self.loop and self.to is None:
            raise ValueError("повторять файл можно только до места to")
        if self.play in CODE and (self.loop or self.from_s or self.record):
            raise ValueError(f"{self.play} делает код: loop, from_s и record — только у файлов")
        if self.play in LASTING and self.to is None:
            raise ValueError(f"{self.play} звучит до места to: оно нужно")
        if self.play in ONCE and self.to is not None:
            raise ValueError(f"{self.play} звучит один раз: места to у него нет")
        return self


class Timer(Strict):
    """Таймер короткой загадки (`docs/TZ/shorts.md`, ФТ-4): две ремарки и подгонялка сыщика между ними. Отсчёт идёт
    от начала первой ровно `shorts.timer_s`: её пауза, подгонялка, пауза второй."""

    start: str  # ремарка после вопроса; её пауза в pauses — timer_s − nudge_s
    end: str  # ремарка после подгонялки; её паузу досчитывает voice по озвученному дублю


class Delivery(Strict):
    """Как звучит одна реплика, не похожая на остальные у своей роли."""

    gain_db: float | None = Field(default=None, ge=-30, le=20)  # на сколько громче записи — вместо громкости роли
    wall: bool = False  # слышна через стену, voicing.wall в config.yaml

    @model_validator(mode="after")
    def _whole(self) -> Self:
        if self.gain_db is None and not self.wall:
            raise ValueError("реплика ничем не отличается: нужны gain_db или wall")
        return self


class Score(Strict):
    """Паузы по ремаркам — тишина, которую озвучка оставляет на ремарке, — таймер загадки и звуки сцен по номерам."""

    pauses: dict[str, Annotated[float, Field(ge=0)]] = Field(default_factory=dict)
    aloud_s: float | None = Field(default=None, ge=0)  # тишина между рассказом и репликой рассказчика вслух, если
    # они подряд: голос один, и без неё они сливаются; None — как между рассказом и чужой репликой
    lines: dict[str, Delivery] = Field(default_factory=dict)  # по тексту абзаца реплики: он в сценарии ровно один
    timer: Timer | None = None  # только у короткой загадки
    scenes: dict[int, tuple[Sound, ...]] = Field(default_factory=dict)


class Recording(Strict):
    """Файл фонотеки: где лежит, музыка ли это, откуда взят, на каких условиях, и его сумма."""

    file: str  # в папке звуков
    music: bool = False  # музыка уходит под речь
    source: str
    license: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Library(RootModel[dict[str, Recording]]):
    @model_validator(mode="after")
    def _names(self) -> Self:
        if taken := sorted(set(self.root) & set(CODE)):
            raise ValueError(f"эти имена заняты звуками кода: {', '.join(taken)}")
        return self


def load_score(folder: Path) -> Score:
    """Звук дела; нет файла — нет ни пауз, ни звуков."""
    file = folder / SCORE
    return load(file, Score) if file.is_file() else Score()


def load_library(file: Path) -> Library:
    """Список фонотеки; нет файла — нет и записей."""
    return load(file, Library) if file.is_file() else Library({})
