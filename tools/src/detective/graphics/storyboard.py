"""Раскадровка дела: `shots/scene-NN.yaml` — планы сцен, `pictures.yaml` — иллюстрации, `inventory.yaml` — опись,
`sheet.yaml` — карточки и заметки листа Киры, `documents.yaml` — документы дела, `house.yaml` — план дома и пути точек,
`hours.yaml` — хронология."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any, Literal, NamedTuple, Self

from pydantic import BaseModel, Field, RootModel, model_validator

from detective.config import Strength, Strict, load
from detective.errors import DetectiveError
from detective.graphics.episode import Place
from detective.graphics.look import Look, load_look
from detective.graphics.move import Camera
from detective.graphics.scenery import Book, load_scene

PICTURES = "pictures.yaml"
INVENTORY = "inventory.yaml"
SHEET = "sheet.yaml"
DOCUMENTS = "documents.yaml"
HOUSE = "house.yaml"
HOURS = "hours.yaml"
WINDOW = "window"  # окно хронологии, которое можно обвести
LINE = "line "  # строка описи на листе: «line 3»
GROUPS = ("lines", "cards", "nicknames")  # части листа, которые можно взять крупно целиком
DAY_MIN = 24 * 60
EVIDENCE = Path("tools/graphics/page/evidence/items")  # улики, которые умеет рисовать код: запись о виде каждой
LIMITS = Path("tools/graphics/page/limits.json")  # сколько чего помещается в кадр: раскладка — дело страницы

type Share = Annotated[float, Field(ge=0, le=1)]  # доля кадра
type Zoom = Annotated[float, Field(ge=1)]  # меньше единицы картинка не закрыла бы кадр
type ActionKind = Literal[
    "write", "circle", "tick", "flash", "pin", "note", "thread", "snap", "turn", "clock", "walk", "timer", "paper",
    "fade", "underline",
]
# События, что идут, пока звучит место: строка и заметка пишутся, часы идут, точка движется, строка подчёркнута; с to —
# до конца другого.
WHILE_SOUNDING: tuple[ActionKind, ...] = ("write", "note", "clock", "walk", "underline")
type Hand = Literal["kira", "jimmy", "hale", "typed", "print"]  # чьей рукой: у каждой руки свой шрифт
type Point = tuple[float, float]  # точка плана дома, в футах от левого верхнего угла этажа
type Box = tuple[float, float, float, float]  # слева, сверху, ширина, высота
type Clock = Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]  # «21:30»


class Picture(Strict):
    """Иллюстрация: медленный наезд, погода, вспышка."""

    view: Literal["picture"]
    picture: str
    zoom: tuple[Zoom, Zoom] = (1.02, 1.1)  # крупность в начале и в конце плана
    focus: tuple[Share, Share] = (0.5, 0.5)  # куда наезжаем
    weather: Literal["rain", "fog"] | None = None
    dim: Share = 0.0  # насколько темно до последней вспышки


class Scene(Strict):
    """Картинка загадки — её сцена в объёме, на которую смотрит камера плана (`docs/TZ/shorts.md`)."""

    view: Literal["scene"]
    picture: str
    camera: Camera
    caption: str | None = Field(default=None, min_length=1)  # надпись рубрики поверх плана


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


class House(Strict):
    """План дома из house.yaml: точки людей и карточки сбоку. dots — какие точки стоят с начала плана и где: имя
    места; cards — какие карточки из sheet.yaml уже лежат."""

    view: Literal["house"]
    dots: dict[str, str] = Field(default_factory=dict)
    cards: tuple[str, ...] = ()


class Hours(Strict):
    """Хронология из hours.yaml: все полосы целиком."""

    view: Literal["hours"]


type Show = Annotated[
    Picture | Scene | Inventory | Sheet | Document | Title | House | Hours, Field(discriminator="view")
]
type Value = int | str | tuple[float, float] | bool


class Cue(Strict):
    """Что случается внутри плана: пишется строка описи или заметка, красный карандаш обводит место, ставится галочка,
    вспышка, картинка гаснет до чёрного экрана или выходит из него; в документе красный карандаш подчёркивает строку,
    пока её читают; на листе Киры ещё ложится карточка, тянется и рвётся нить, переворачивается прозвище, идут часы; на
    плане дома идёт точка; у загадки — секундомер и бумага сводки."""

    at: Place
    to: Place | None = None  # до конца какого места длится событие, что идёт, пока звучит место (WHILE_SOUNDING)
    write: int | None = None
    circle: str | None = None
    tick: str | None = None
    underline: str | None = None  # строка документа: подчёркнута, пока звучит место, потом черта бледнеет
    flash: tuple[Share, Share] | None = None  # где вспыхивает на картинке
    fade: Literal["out", "in"] | None = None  # картинка гаснет до чёрного экрана или выходит из него
    pin: str | None = None  # карточка или прозвище
    walk: str | None = None  # путь точки из house.yaml: идёт, пока звучит место
    note: str | None = None
    thread: str | None = None  # к какой карточке
    snap: str | None = None
    turn: str | None = None
    clock: Literal[True] | None = None  # часы идут, пока звучит место
    timer: Literal[True] | None = None  # таймер загадки: секундомер с первой ремарки таймера ровно shorts.timer_s
    paper: Literal[True] | None = None  # сводка загадки: макет бледнеет до бумаги, проступает схема

    @model_validator(mode="after")
    def _one(self) -> Self:
        if sum(value is not None for _, value in self._actions()) != 1:
            names = ", ".join(kind for kind, _ in self._actions())
            raise ValueError(f"событие — что-то одно из {names}")
        if self.to is not None and self.action[0] not in WHILE_SOUNDING:
            raise ValueError(f"до места (to) идут только {', '.join(WHILE_SOUNDING)}, а не {self.action[0]}")
        return self

    @property
    def action(self) -> tuple[ActionKind, Value]:
        return next((kind, value) for kind, value in self._actions() if value is not None)

    @property
    def settled(self) -> dict[str, Any]:
        """Событие так, как его задали, без полей по умолчанию: по нему считают отпечаток плана, и новое поле событий
        не снимает отметки сверенных планов."""
        return self.model_dump(mode="json", exclude_defaults=True)

    def _actions(self) -> Iterator[tuple[ActionKind, Value | None]]:
        yield from (("write", self.write), ("circle", self.circle), ("tick", self.tick), ("flash", self.flash))
        yield from (("pin", self.pin), ("note", self.note), ("thread", self.thread), ("snap", self.snap))
        yield from (("turn", self.turn), ("clock", self.clock), ("walk", self.walk), ("timer", self.timer))
        yield from (("paper", self.paper), ("fade", self.fade), ("underline", self.underline))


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


# Образец — дубль картинки этого же дела, lazar-portrait/9, или другого: 02-pass/lazar-portrait/9.
type Sample = Annotated[str, Field(pattern=r"^([\w-]+/)?[\w-]+/[1-9]\d*$")]


class PictureEntry(Strict):
    about: str  # что нарисовано — по-русски, для карточки в черновике
    state: str | None = None  # у загадки: состояние её сцены (scene.yaml)
    draw: str | None = None  # описание для генератора — по-английски, приметы людей и мест в скобках
    like: dict[Sample, str] = Field(default_factory=dict)  # образцы: дубль — что на нём, по-английски
    coal: Strength | None = None  # сила прохода углём, если нужна не та, что в config.yaml
    take: int | None = Field(default=None, ge=1)  # выбранный дубль
    faces: Literal["none"] | Annotated[tuple[Face, ...], Field(min_length=1)] | None = None  # лица на этом дубле

    @model_validator(mode="after")
    def _described(self) -> Self:
        if self.like and self.draw is None:
            raise ValueError("образцы есть, а описания draw нет")
        if self.coal is not None and not self.like:
            raise ValueError("сила угля (coal) — только у картинки по образцам (like)")
        return self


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
    """Строка документа: текст, сумма у правого края, заглавное слово словаря или заголовок столбца — или неразборчиво
    зачёркнутая строка. По name к строке привязывают события и крупный план; column — столбец страницы блокнота."""

    text: str | None = None
    right: str | None = None
    head: str | None = None
    scrawl: bool = False
    name: str | None = None
    column: Literal[0, 1] | None = None

    @model_validator(mode="after")
    def _filled(self) -> Self:
        if self.scrawl == (self.text is not None or self.head is not None):
            raise ValueError("строка — или текст, или зачёркнутое (scrawl)")
        return self


class DocumentEntry(Strict):
    """Документ: на какой бумаге, чьей рукой и что в нём. Блокнот — страница в два столбца, у каждой строки свой,
    заголовок столбца — head, — или сплошной список во всю ширину, где длинная строка переносится; строки блокнота
    дописывают по ходу плана (note)."""

    paper: Literal["ledger", "print", "notebook"]  # книга-разворот в линейку; страница печатной книги; блокнот
    hand: Hand
    heading: str | None = None
    rows: Annotated[tuple[Row, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _names(self) -> Self:
        names = [row.name for row in self.rows if row.name is not None]
        if twice := sorted({name for name in names if names.count(name) > 1}):
            raise ValueError(f"имя строки занято дважды: {', '.join(twice)}")
        if self.paper != "notebook" and any(row.column is not None for row in self.rows):
            raise ValueError("столбцы — только в блокноте")
        if self.paper == "notebook" and any(row.scrawl or row.right is not None for row in self.rows):
            raise ValueError("в блокноте нет сумм и зачёркнутого")
        if self.paper == "notebook" and len({row.column is None for row in self.rows}) > 1:
            raise ValueError("в блокноте столбец — у каждой строки или ни у одной")
        if self.paper == "notebook" and any(row.head is not None and row.column is None for row in self.rows):
            raise ValueError("заголовок (head) в блокноте — только у столбца")
        if self.paper == "ledger" and any(row.head is not None for row in self.rows):
            raise ValueError("в книге нет заглавных слов (head)")
        if self.paper == "print" and any(row.scrawl or row.right is not None for row in self.rows):
            raise ValueError("на печатной странице нет сумм и зачёркнутого")
        return self

    def row(self, name: str) -> Row | None:
        return next((row for row in self.rows if row.name == name), None)


class Documents(RootModel[dict[str, DocumentEntry]]):
    pass


class Floor(Strict):
    title: str


class Room(Strict):
    """Комната — прямоугольник; стены — её края, кроме дверей."""

    floor: str
    box: Box


class Door(Strict):
    """Проём в стене: отрезок на краю комнаты."""

    floor: str
    line: tuple[Point, Point]


class Stairs(Strict):
    """Лестница: прямоугольник, по которому идут вдоль оси run; ступени — поперёк, концы пролёта открыты."""

    floor: str
    box: Box
    run: Literal["x", "y"]
    steps: int = Field(ge=1)


class Label(Strict):
    """Надпись на плане: середина надписи."""

    floor: str
    at: Point
    text: str


class Thing(Strict):
    """Вещь на плане — знаком, как она видна сверху; надпись к ней — в labels."""

    floor: str
    at: Point
    kind: Literal["vase", "nail"]


class Spot(Strict):
    """Место, где стоит или через которое идёт точка."""

    floor: str
    at: Point


class Route(Strict):
    """Путь точки по местам; между этажами точка переходит по лестнице."""

    who: str
    through: Annotated[tuple[str, ...], Field(min_length=2)]


class HouseBook(Strict):
    """План дома: этажи слева направо, всё в футах от левого верхнего угла этажа; people — подписи точек."""

    floors: Annotated[dict[str, Floor], Field(min_length=1)]
    rooms: Annotated[tuple[Room, ...], Field(min_length=1)]
    doors: tuple[Door, ...] = ()
    stairs: tuple[Stairs, ...] = ()
    labels: tuple[Label, ...] = ()
    things: dict[str, Thing] = Field(default_factory=dict)  # по имени вещь обводят
    places: dict[str, Spot]
    people: dict[str, str]
    routes: dict[str, Route] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _known(self) -> Self:
        problems = []
        parts: list[Room | Door | Stairs | Label | Thing | Spot] = [*self.rooms, *self.doors, *self.stairs]
        parts += [*self.labels, *self.things.values(), *self.places.values()]
        if floors := sorted({part.floor for part in parts} - set(self.floors)):
            problems.append(f"нет этажей {', '.join(floors)}")
        if twice := sorted(set(self.things) & set(self.people)):
            problems.append(f"имя занято и точкой, и вещью: {', '.join(twice)}")
        drawn: set[str] = (
            {room.floor for room in self.rooms}
            | {s.floor for s in self.stairs}
            | {label.floor for label in self.labels}
        )
        if empty := [name for name in self.floors if name not in drawn]:
            problems.append(f"на этажах {', '.join(empty)} ничего нет")
        problems += [f"дверь {door.line} не на краю комнаты" for door in self.doors if not self._on_wall(door)]
        if outside := self._outside():
            problems.append(f"за пределами нарисованного на этаже: {', '.join(outside)}")
        for name, route in self.routes.items():
            if route.who not in self.people:
                problems.append(f"путь {name}: нет точки {route.who} в people")
            if strange := [place for place in route.through if place not in self.places]:
                problems.append(f"путь {name}: нет мест {', '.join(strange)}")
            if any(a == b for a, b in pairwise(route.through)):
                problems.append(f"путь {name}: место повторяется подряд")
            problems += [
                f"путь {name}: {a} — {b} идёт сквозь стену"
                for a, b in pairwise(route.through)
                if a in self.places and b in self.places and self._through_wall(self.places[a], self.places[b])
            ]
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def _outside(self) -> list[str]:
        """Вещи и места за пределами нарисованного на их этаже: по нему план вписывают в кадр, дальше — за кадром."""
        named: list[tuple[str, Thing | Spot]] = [*self.things.items(), *self.places.items()]
        boxes = [(room.floor, room.box) for room in self.rooms] + [(s.floor, s.box) for s in self.stairs]
        drawn: dict[str, list[Point]] = {}
        for floor, (x, y, width, height) in boxes:
            drawn.setdefault(floor, []).extend([(x, y), (x + width, y + height)])
        for label in self.labels:
            drawn.setdefault(label.floor, []).append(label.at)
        return [
            name
            for name, spot in named
            if spot.floor in drawn
            and not all(
                min(p[i] for p in drawn[spot.floor]) <= spot.at[i] <= max(p[i] for p in drawn[spot.floor])
                for i in (0, 1)
            )
        ]

    def _through_wall(self, start: Spot, end: Spot) -> bool:
        """Прямой ход между местами одного этажа задевает стену не в проёме или бок лестницы."""
        if start.floor != end.floor:
            return False  # между этажами — по лестнице
        walls = [wall for room in self.rooms if room.floor == start.floor for wall in _edges(room.box)]
        sides = [
            edge
            for stairs in self.stairs
            if stairs.floor == start.floor
            for edge in _edges(stairs.box)
            if edge.across == (1 if stairs.run == "x" else 0)  # концы пролёта открыты
        ]
        doors = [_span(door) for door in self.doors if door.floor == start.floor]
        corners = [side._replace(low=at, high=at) for side in sides for at in (side.low, side.high)]  # угол обходят
        return any(_blocked(start.at, end.at, wall, doors) for wall in walls) or any(
            _blocked(start.at, end.at, side, corners) for side in sides
        )

    def _on_wall(self, door: Door) -> bool:
        if (door.line[0][0] == door.line[1][0]) == (door.line[0][1] == door.line[1][1]):
            return False  # проём идёт вдоль стены, а стены здесь только прямые
        gap = _span(door)
        return any(
            (edge.across, edge.wall) == (gap.across, gap.wall) and edge.low <= gap.low and gap.high <= edge.high
            for room in self.rooms
            if room.floor == door.floor
            for edge in _edges(room.box)
        )


class _Edge(NamedTuple):
    """Прямой отрезок плана: across — поперёк какой оси стоит (0 — x, 1 — y), wall — где, low и high — концы."""

    across: int
    wall: float
    low: float
    high: float


def _foot(value: float) -> float:
    """Координата плана до тысячной фута: стена соседних комнат одна, даже если её посчитали по-разному."""
    return round(value, 3)


def _edges(box: Box) -> list[_Edge]:
    return [
        _Edge(across, _foot(wall), _foot(box[1 - across]), _foot(box[1 - across] + box[3 - across]))
        for across in (0, 1)
        for wall in (box[across], box[across] + box[across + 2])
    ]


def _span(door: Door) -> _Edge:
    start, end = door.line
    across = 0 if start[0] == end[0] else 1
    low, high = sorted((start[1 - across], end[1 - across]))
    return _Edge(across, _foot(start[across]), _foot(low), _foot(high))


def _blocked(start: Point, end: Point, edge: _Edge, doors: list[_Edge]) -> bool:
    """Ход задевает отрезок там, где нет проёма; ход вдоль самой стены — только в пределах проёма."""
    across, along = edge.across, 1 - edge.across
    a, b = _foot(start[across]), _foot(end[across])
    if (a - edge.wall) * (b - edge.wall) > 0:
        return False
    if a == b:  # весь ход — по линии стены
        low, high = sorted((_foot(start[along]), _foot(end[along])))
        low, high = max(low, edge.low), min(high, edge.high)
    else:
        k = (edge.wall - a) / (b - a)
        low = high = _foot(start[along] + k * (end[along] - start[along]))
    if low > high or not edge.low <= low <= high <= edge.high:
        return False
    return not any(
        (door.across, door.wall) == (across, edge.wall) and door.low <= low and high <= door.high for door in doors
    )


class HoursRow(Strict):
    """Полоса хронологии: подпись и когда человека не было на месте."""

    name: str
    out: tuple[tuple[Clock, Clock], ...] = ()


class HoursBook(Strict):
    """Хронология: чьей рукой, заголовок, шкала от start до end с отметками через tick_min минут, окно, полосы.
    Шкала переходит через полночь, если конец не позже начала: 21:00–00:30."""

    hand: Hand
    heading: str | None = None
    start: Clock
    end: Clock
    tick_min: int = Field(gt=0)
    window: tuple[Clock, Clock] | None = None
    rows: Annotated[dict[str, HoursRow], Field(min_length=1)]

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.start == self.end:
            raise ValueError(f"шкала начинается и кончается в {self.start}")
        if WINDOW in self.rows:
            raise ValueError(f"имя {WINDOW} занято окном")
        spans = {f"окно {self.window[0]}–{self.window[1]}": [self.window]} if self.window else {}
        spans |= {f"полоса {name}": list(row.out) for name, row in self.rows.items()}
        for what, times in spans.items():
            edges = [self.at(clock) for span in times for clock in span]
            if edges != sorted(set(edges)) or (edges and edges[-1] > self.length):
                raise ValueError(f"{what}: время не по порядку или вне шкалы {self.start}–{self.end}")
        return self

    @property
    def length(self) -> int:
        """Минут на шкале."""
        return self.at(self.end)

    def at(self, clock: str) -> int:
        """Минут от начала шкалы: после полуночи счёт идёт дальше."""
        return (minutes(clock) - minutes(self.start)) % DAY_MIN

    def inside_window(self) -> list[tuple[str, tuple[Clock, Clock]]]:
        """Выходы, что заходят в окно, — их обводит окно: у каждого своя дыра."""
        if self.window is None:
            return []
        begin, until = (self.at(clock) for clock in self.window)
        return [
            (name, out)
            for name, row in self.rows.items()
            for out in row.out
            if self.at(out[0]) < until and self.at(out[1]) > begin
        ]


def minutes(clock: str) -> int:
    """Минуты от полуночи: «21:30» — 1290."""
    hours, mins = clock.split(":")
    return int(hours) * 60 + int(mins)


class Pictures(RootModel[dict[str, PictureEntry]]):
    pass


class InventoryLines(RootModel[dict[int, InventoryLine]]):
    pass


class EvidenceSpot(BaseModel):
    """Место на рисунке улики: что обвести и где поставить галочку."""

    circle: tuple[float, float, float, float] | None = None
    tick: tuple[float, float] | None = None


class EvidenceEntry(BaseModel):
    spots: dict[str, EvidenceSpot] = {}


class Limits(Strict):
    """Сколько чего помещается в кадр."""

    ring: int  # карточек вокруг середины листа
    grid: int  # карточек рядом с планом дома
    faces: int  # затушёванных лиц на одной картинке


@dataclass(frozen=True)
class Storyboard:
    """Всё, что раскадровке известно о деле или загадке; boards — по номеру сцены."""

    boards: dict[int, tuple[Shot, ...]]
    pictures: dict[str, PictureEntry]
    inventory: dict[int, InventoryLine]
    evidence: dict[str, EvidenceEntry]
    look: Look
    limits: Limits
    sheet: SheetBook | None = None
    documents: dict[str, DocumentEntry] = field(default_factory=dict)
    house: HouseBook | None = None
    hours: HoursBook | None = None
    short: bool = False  # короткая загадка: картинки — состояния её сцены, а не дубли генератора
    scene: Book | None = None  # сцена загадки


def load_storyboard(root: Path, case: Path, scenes: list[int], short: bool = False) -> Storyboard:
    """Раскадровка сцен дела или загадки."""
    files = {number: board_file(case, number) for number in scenes}
    if missing := [str(number) for number, file in files.items() if not file.is_file()]:
        raise DetectiveError(f"нет раскадровки сцен {', '.join(missing)}: {case / 'shots'}")
    pictures, inventory, sheet, documents = case / PICTURES, case / INVENTORY, case / SHEET, case / DOCUMENTS
    house, hours = case / HOUSE, case / HOURS
    return Storyboard(
        boards={number: load(file, Board).root for number, file in files.items()},
        pictures=load(pictures, Pictures).root if pictures.is_file() else {},
        inventory=load(inventory, InventoryLines).root if inventory.is_file() else {},
        evidence={file.stem: load(file, EvidenceEntry) for file in sorted((root / EVIDENCE).glob("*.json"))},
        look=load_look(root / "series", case),
        limits=load(root / LIMITS, Limits),
        sheet=load(sheet, SheetBook) if sheet.is_file() else None,
        documents=load(documents, Documents).root if documents.is_file() else {},
        house=load(house, HouseBook) if house.is_file() else None,
        hours=load(hours, HoursBook) if hours.is_file() else None,
        short=short,
        scene=load_scene(case) if short else None,
    )


def board_file(case: Path, scene: int) -> Path:
    return case / "shots" / f"scene-{scene:02d}.yaml"
