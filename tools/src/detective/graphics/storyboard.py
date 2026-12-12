"""Раскадровка дела: `shots/scene-NN.yaml` — планы сцен, `pictures.yaml` — иллюстрации, `inventory.yaml` — опись."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, RootModel, model_validator

from detective.config import Strict, load
from detective.errors import DetectiveError
from detective.graphics.episode import Place
from detective.graphics.look import Look, load_look

PICTURES = "pictures.yaml"
INVENTORY = "inventory.yaml"
CATALOGUE = Path("tools/graphics/page/evidence/catalogue.json")  # улики, которые умеет рисовать код

type Share = Annotated[float, Field(ge=0, le=1)]  # доля кадра
type Zoom = Annotated[float, Field(ge=1)]  # меньше единицы картинка не закрыла бы кадр
type ActionKind = Literal["write", "circle", "tick", "flash"]


class Picture(Strict):
    """Иллюстрация: медленный наезд, погода, вспышка."""

    view: Literal["picture"]
    picture: str
    zoom: tuple[Zoom, Zoom] = (1.02, 1.1)  # крупность в начале и в конце плана
    focus: tuple[Share, Share] = (0.5, 0.5)  # куда наезжаем
    weather: Literal["rain", "fog"] | None = None
    dim: Share = 0.0  # насколько темно до последней вспышки


class Inventory(Strict):
    """Опись Киры: строки от руки и улика рядом — или одна улика во весь кадр."""

    view: Literal["inventory"]
    written: tuple[int, ...] = ()  # строки, которые уже на листе
    full: str | None = None  # улика во весь кадр

    @model_validator(mode="after")
    def _one(self) -> Self:
        if self.written and self.full is not None:
            raise ValueError("улика во весь кадр строк описи не оставляет")
        return self


class Title(Strict):
    """Надпись во весь кадр: заставка и конец."""

    view: Literal["title"]
    title: str
    above: str | None = None
    below: str | None = None


class Unwritten(Strict):
    """Вид, который ещё не умеем рисовать: в черновике — карточка с описанием."""

    view: Literal["sheet", "house", "hours", "document"]
    about: str


type Show = Annotated[Picture | Inventory | Title | Unwritten, Field(discriminator="view")]


class Cue(Strict):
    """Что случается внутри плана: пишется строка описи, красный карандаш обводит место, ставится галочка, вспышка."""

    at: Place
    write: int | None = None
    circle: str | None = None
    tick: str | None = None
    flash: tuple[Share, Share] | None = None  # где вспыхивает на картинке

    @model_validator(mode="after")
    def _one(self) -> Self:
        if sum(value is not None for _, value in self._actions()) != 1:
            raise ValueError("событие — это write, circle, tick или flash: что-то одно")
        return self

    @property
    def action(self) -> tuple[ActionKind, int | str | tuple[float, float]]:
        return next((kind, value) for kind, value in self._actions() if value is not None)

    def _actions(self) -> Iterator[tuple[ActionKind, int | str | tuple[float, float] | None]]:
        yield from (("write", self.write), ("circle", self.circle), ("tick", self.tick), ("flash", self.flash))


class Shot(Strict):
    """План — кусок видео от одного места сценария до следующего плана."""

    name: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    at: Place
    show: Show
    cues: tuple[Cue, ...] = ()
    must: tuple[str, ...] = ()  # что обязано быть в кадре
    never: tuple[str, ...] = ()  # и чего быть не может


class Board(RootModel[Annotated[tuple[Shot, ...], Field(min_length=1)]]):
    """Планы сцены."""


class Face(Strict):
    """Лицо на картинке — овал, который затушёвывают углём (ФТ-6); всё — в долях картинки."""

    at: tuple[Share, Share]  # середина
    size: tuple[Share, Share]  # полуоси
    strength: Share = 1.0


class PictureEntry(Strict):
    about: str  # что нарисовано — по-русски, для карточки в черновике
    draw: str | None = None  # описание для генератора — по-английски, приметы людей и мест в скобках
    take: int | None = Field(default=None, ge=1)  # выбранный дубль
    faces: Literal["none"] | Annotated[tuple[Face, ...], Field(min_length=1)] | None = None  # лица на этом дубле


class InventoryLine(Strict):
    """Строка описи и то, что рядом с ней: улика из кода или кусок иллюстрации."""

    text: str
    evidence: str | None = None
    picture: str | None = None
    crop: tuple[Share, Share, Share, Share] | None = None  # слева, сверху, ширина, высота

    @model_validator(mode="after")
    def _one(self) -> Self:
        if self.evidence is not None and self.picture is not None:
            raise ValueError("рядом со строкой — или улика, или иллюстрация")
        if (self.picture is None) != (self.crop is None):
            raise ValueError("иллюстрации нужен crop, а без неё он ни к чему")
        return self


class Pictures(RootModel[dict[str, PictureEntry]]):
    pass


class InventoryLines(RootModel[dict[int, InventoryLine]]):
    pass


class Spot(BaseModel):
    """Место на рисунке улики: что обвести и где поставить галочку."""

    circle: tuple[float, float, float, float] | None = None
    tick: tuple[float, float] | None = None


class EvidenceEntry(BaseModel):
    spots: dict[str, Spot] = {}


class Catalogue(RootModel[dict[str, EvidenceEntry]]):
    pass


@dataclass(frozen=True)
class Storyboard:
    """Всё, что раскадровке известно о деле; boards — по номеру сцены."""

    boards: dict[int, tuple[Shot, ...]]
    pictures: dict[str, PictureEntry]
    inventory: dict[int, InventoryLine]
    evidence: dict[str, EvidenceEntry]
    look: Look


def load_storyboard(root: Path, case: Path, scenes: list[int]) -> Storyboard:
    """Раскадровка сцен дела."""
    files = {number: board_file(case, number) for number in scenes}
    if missing := [str(number) for number, file in files.items() if not file.is_file()]:
        raise DetectiveError(f"нет раскадровки сцен {', '.join(missing)}: {case / 'shots'}")
    pictures, inventory = case / PICTURES, case / INVENTORY
    return Storyboard(
        boards={number: load(file, Board).root for number, file in files.items()},
        pictures=load(pictures, Pictures).root if pictures.is_file() else {},
        inventory=load(inventory, InventoryLines).root if inventory.is_file() else {},
        evidence=load(root / CATALOGUE, Catalogue).root,
        look=load_look(root / "series", case),
    )


def board_file(case: Path, scene: int) -> Path:
    return case / "shots" / f"scene-{scene:02d}.yaml"
