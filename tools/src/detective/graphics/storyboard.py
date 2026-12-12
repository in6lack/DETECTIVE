"""Раскадровка дела: `shots/scene-NN.yaml` — планы сцен, `pictures.yaml` — иллюстрации, `inventory.yaml` — опись,
`sheet.yaml` — карточки и заметки листа Киры, `documents.yaml` — документы дела."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, RootModel, model_validator

from detective.config import Strict, load
from detective.errors import DetectiveError
from detective.graphics.episode import Place
from detective.graphics.look import Look, load_look

PICTURES = "pictures.yaml"
INVENTORY = "inventory.yaml"
SHEET = "sheet.yaml"
DOCUMENTS = "documents.yaml"
LINE = "line "  # строка описи на листе: «line 3»
GROUPS = ("lines", "cards", "nicknames")  # части листа, которые можно взять крупно целиком
CATALOGUE = Path("tools/graphics/page/evidence/catalogue.json")  # улики, которые умеет рисовать код

type Share = Annotated[float, Field(ge=0, le=1)]  # доля кадра
type Zoom = Annotated[float, Field(ge=1)]  # меньше единицы картинка не закрыла бы кадр
type ActionKind = Literal["write", "circle", "tick", "flash", "pin", "note", "thread", "snap", "turn", "clock"]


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


class Sheet(Strict):
    """Лист Киры: что на нём с начала плана. Карточки, прозвища и заметки зовутся по именам из sheet.yaml, строки
    описи — номерами; close — что взять крупно: имя, «line 3» или целую часть листа (GROUPS)."""

    view: Literal["sheet"]
    cards: tuple[str, ...] = ()
    nicknames: tuple[str, ...] = ()  # рубашкой вверх: видны прозвище и сумма
    turned: tuple[str, ...] = ()  # перевёрнутые прозвища: виден портрет
    lines: tuple[int, ...] = ()
    notes: tuple[str, ...] = ()
    threads: tuple[str, ...] = ()  # красные нити от середины к карточкам
    close: str | None = None

    @model_validator(mode="after")
    def _known(self) -> Self:
        if extra := set(self.turned) - set(self.nicknames):
            raise ValueError(f"перевернуть можно только прозвище на листе: {', '.join(sorted(extra))}")
        if extra := set(self.threads) - set(self.cards):
            raise ValueError(f"нить тянется только к карточке на листе: {', '.join(sorted(extra))}")
        return self


class Document(Strict):
    """Документ дела во весь кадр; close — строка, которую взять крупно."""

    view: Literal["document"]
    document: str
    close: str | None = None


class Title(Strict):
    """Надпись во весь кадр: заставка и конец."""

    view: Literal["title"]
    title: str
    above: str | None = None
    below: str | None = None


class Unwritten(Strict):
    """Вид, который ещё не умеем рисовать: в черновике — карточка с описанием."""

    view: Literal["house", "hours"]
    about: str


type Show = Annotated[Picture | Inventory | Sheet | Document | Title | Unwritten, Field(discriminator="view")]
type Value = int | str | tuple[float, float] | bool


class Cue(Strict):
    """Что случается внутри плана: пишется строка описи или заметка, красный карандаш обводит место, ставится галочка,
    вспышка; на листе Киры ещё ложится карточка, тянется и рвётся нить, переворачивается прозвище, идут часы."""

    at: Place
    write: int | None = None
    circle: str | None = None
    tick: str | None = None
    flash: tuple[Share, Share] | None = None  # где вспыхивает на картинке
    pin: str | None = None  # карточка или прозвище
    note: str | None = None
    thread: str | None = None  # к какой карточке
    snap: str | None = None
    turn: str | None = None
    clock: Literal[True] | None = None  # часы идут, пока звучит место

    @model_validator(mode="after")
    def _one(self) -> Self:
        if sum(value is not None for _, value in self._actions()) != 1:
            names = ", ".join(kind for kind, _ in self._actions())
            raise ValueError(f"событие — что-то одно из {names}")
        return self

    @property
    def action(self) -> tuple[ActionKind, Value]:
        return next((kind, value) for kind, value in self._actions() if value is not None)

    def _actions(self) -> Iterator[tuple[ActionKind, Value | None]]:
        yield from (("write", self.write), ("circle", self.circle), ("tick", self.tick), ("flash", self.flash))
        yield from (("pin", self.pin), ("note", self.note), ("thread", self.thread), ("snap", self.snap))
        yield from (("turn", self.turn), ("clock", self.clock))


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


class CardEntry(Strict):
    """Карточка человека на листе: портрет — кусок иллюстрации, подпись рукой Киры."""

    name: str
    picture: str
    crop: tuple[Share, Share, Share, Share] | None = None  # слева, сверху, ширина, высота; без него — середина


class NicknameEntry(Strict):
    """Прозвище из книги: на рубашке — прозвище и сумма, на лице — портрет того, чьё оно."""

    name: str
    sum: str
    card: str


class SheetBook(Strict):
    """Что бывает на листе Киры этого дела; centre — карточка в середине, остальные — по кругу в своём порядке."""

    centre: str
    cards: dict[str, CardEntry]
    nicknames: dict[str, NicknameEntry] = Field(default_factory=dict)
    notes: dict[str, str] = Field(default_factory=dict)  # строки без номера: запах

    @model_validator(mode="after")
    def _names(self) -> Self:
        if self.centre not in self.cards:
            raise ValueError(f"карточки {self.centre} для середины нет в cards")
        if strange := [name for name, entry in self.nicknames.items() if entry.card not in self.cards]:
            raise ValueError(f"у прозвищ нет карточки хозяина: {', '.join(strange)}")
        names = [*self.cards, *self.nicknames, *self.notes]
        if twice := sorted({name for name in names if names.count(name) > 1 or name in GROUPS}):
            raise ValueError(f"имя занято дважды или частью листа: {', '.join(twice)}")
        return self


class Row(Strict):
    """Строка документа: текст, сумма у правого края, заглавное слово словаря — или неразборчиво зачёркнутая строка.
    По name к строке привязывают события и крупный план."""

    text: str | None = None
    right: str | None = None
    head: str | None = None
    scrawl: bool = False
    name: str | None = None

    @model_validator(mode="after")
    def _filled(self) -> Self:
        if self.scrawl == (self.text is not None or self.head is not None):
            raise ValueError("строка — или текст, или зачёркнутое (scrawl)")
        return self


class DocumentEntry(Strict):
    """Документ: на какой бумаге, чьей рукой и что в нём."""

    paper: Literal["ledger", "print"]  # книга-разворот в линейку; страница печатной книги
    hand: Literal["kira", "jimmy", "hale", "typed", "print"]
    heading: str | None = None
    rows: Annotated[tuple[Row, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _names(self) -> Self:
        names = [row.name for row in self.rows if row.name is not None]
        if twice := sorted({name for name in names if names.count(name) > 1}):
            raise ValueError(f"имя строки занято дважды: {', '.join(twice)}")
        return self

    def row(self, name: str) -> Row | None:
        return next((row for row in self.rows if row.name == name), None)


class Documents(RootModel[dict[str, DocumentEntry]]):
    pass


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
    sheet: SheetBook | None = None
    documents: dict[str, DocumentEntry] = field(default_factory=dict)


def load_storyboard(root: Path, case: Path, scenes: list[int]) -> Storyboard:
    """Раскадровка сцен дела."""
    files = {number: board_file(case, number) for number in scenes}
    if missing := [str(number) for number, file in files.items() if not file.is_file()]:
        raise DetectiveError(f"нет раскадровки сцен {', '.join(missing)}: {case / 'shots'}")
    pictures, inventory, sheet, documents = case / PICTURES, case / INVENTORY, case / SHEET, case / DOCUMENTS
    return Storyboard(
        boards={number: load(file, Board).root for number, file in files.items()},
        pictures=load(pictures, Pictures).root if pictures.is_file() else {},
        inventory=load(inventory, InventoryLines).root if inventory.is_file() else {},
        evidence=load(root / CATALOGUE, Catalogue).root,
        look=load_look(root / "series", case),
        sheet=load(sheet, SheetBook) if sheet.is_file() else None,
        documents=load(documents, Documents).root if documents.is_file() else {},
    )


def board_file(case: Path, scene: int) -> Path:
    return case / "shots" / f"scene-{scene:02d}.yaml"
