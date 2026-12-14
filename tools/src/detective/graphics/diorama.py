"""Сцена загадки — её место в объёме (`shorts/<загадка>/scene.yaml`; `docs/TZ/shorts.md`, ФТ-3, ФТ-12).

Мир в метрах: x вдоль улицы, y вверх, z от фасада к зрителю; фасад — z = 0, снег на тротуаре — y = 0. Предметы — из
общей библиотеки: у каждого вида свой модуль страницы `tools/graphics/page/diorama/kinds/<вид>.js`, а здесь — его поля
и габариты частей. Габариты — общий договор: по ним Python проверяет камеру, а страница строит предмет. Картинка
загадки — состояние сцены: время, огни, видимые предметы, погода. Сборка берёт состояние, подставляет силуэты фигурок
из `series/drawings/parts.svg` и проверяет красное (ФТ-5): красное можно только в разрешённых силуэтах — галстуке
Лазара.
"""

from __future__ import annotations

import hashlib
import json
import math
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import Field, RootModel, model_validator

from detective.config import CircleConfig, ShortsConfig, Strict, load
from detective.errors import DetectiveError
from detective.graphics.colors import is_red

SCENE = "scene.yaml"
NAME = r"^[a-z0-9]+(-[a-z0-9]+)*$"
SVG = "http://www.w3.org/2000/svg"
COLORED = ("fill", "stroke", "stop-color", "flood-color", "lighting-color", "color")  # атрибуты с цветом
LIGHTS = ("lamp", "window", "door")  # что горит, когда состояние его зажжёт
# Части предметов: страница строит их ровно по этим габаритам. Числа — пропорции библиотеки, не сцены.
WINDOW_SILL, WINDOW_LINTEL, WINDOW_OUT, WINDOW_FRAME = 0.12, 0.14, 0.16, 0.1  # подоконник, перемычка, вынос, рама
SHOP_RISER, SHOP_FRAME, SHOP_OUT = 0.1, 0.1, 0.16  # цоколь витрины от стены, рама, вынос подоконника
SIGN_OUT = 0.14  # толщина вывески
LEAF = 0.05  # толщина двери
DOOR_BACK = 0.005  # толщина глубины проёма за дверью: плоскость, которая горит светом из лавки
LAMP_POST, LAMP_HEAD, LAMP_HALF = 0.08, 0.5, 0.2  # радиус столба, высота фонаря на нём, его полуширина
PRINT_DEPTH = 0.01  # след в снегу
CORNICE_OVERHANG = 0.15  # карниз шире дома с каждой стороны

ET.register_namespace("", SVG)

type Vec = tuple[float, float, float]
type Flat = tuple[float, float]  # точка на земле: x, z
type Box = tuple[float, float, float, float, float, float]  # x0, y0, z0, x1, y1, z1
type Share = Annotated[float, Field(ge=0, le=1)]
type Size = Annotated[float, Field(gt=0)]


def _range(value: tuple[float, float], what: str) -> None:
    if not value[0] < value[1]:
        raise ValueError(f"{what}: {value[0]:g} не меньше {value[1]:g}")


class Thing(Strict):
    """Предмет сцены: id — имя, по которому его зовут состояния, места и обводка."""

    id: str = Field(pattern=NAME)
    hidden: bool = False  # виден только в состояниях, которые его показывают (show)


class Block(Thing):
    """Простое тело: коробка от угла до угла; тон — от чёрного 0 до белого 1."""

    kind: Literal["box"]
    box: tuple[Vec, Vec]
    tone: Share
    shine: Share = 0.0

    @model_validator(mode="after")
    def _corners(self) -> Self:
        for axis, name in enumerate("xyz"):
            _range((self.box[0][axis], self.box[1][axis]), f"{self.id}: {name}")
        return self


class Cylinder(Thing):
    """Простое тело: столб от основания at вверх."""

    kind: Literal["cylinder"]
    at: Vec
    radius: Size
    height: Size
    tone: Share
    shine: Share = 0.0


class Opening(Strict):
    """Проём в стене дома: дверь или витрина; глубина — recess дома."""

    x: tuple[float, float]
    y: tuple[float, float]


class Cornice(Strict):
    y: float
    height: Size
    depth: Size  # вынос от стены
    tone: Share


class House(Thing):
    """Дом: стена с проёмами и тело за ней. Проёмы — ниши глубиной recess, а не дыры в коробке: из двери падает свет,
    и тень от фасада вокруг неё настоящая."""

    kind: Literal["house"]
    x: tuple[float, float]
    height: Size
    depth: Size
    recess: Size
    front: float = 0.0
    tone: Share
    openings: tuple[Opening, ...] = ()
    cornice: Cornice | None = None

    @model_validator(mode="after")
    def _openings(self) -> Self:
        _range(self.x, f"{self.id}: x")
        if self.recess >= self.depth:
            raise ValueError(f"{self.id}: ниша глубже дома")
        for one in self.openings:
            _range(one.x, f"{self.id}: проём x")
            _range(one.y, f"{self.id}: проём y")
            if not (self.x[0] < one.x[0] and one.x[1] < self.x[1] and one.y[0] >= 0 and one.y[1] < self.height):
                raise ValueError(f"{self.id}: проём {one.x}×{one.y} не внутри стены")
        for a, b in pairwise(sorted(self.openings, key=lambda o: o.x)):
            if b.x[0] < a.x[1]:
                raise ValueError(f"{self.id}: проёмы {a.x} и {b.x} заходят друг на друга")
        return self


class Window(Thing):
    """Окно на фасаде: at — левый нижний угол стекла."""

    kind: Literal["window"]
    at: tuple[float, float]
    size: tuple[Size, Size]
    front: float = 0.0


class Shopfront(Thing):
    """Витрина: цоколь, подоконник, рама и средники bars; за стеклом — темнота лавки. Само стекло — предмет glass."""

    kind: Literal["shopfront"]
    x: tuple[float, float]
    y: tuple[float, float]  # стекло: от верха цоколя до рамы
    front: float = 0.0
    bars: tuple[float, ...] = ()
    tone: Share  # цоколь

    @model_validator(mode="after")
    def _bars(self) -> Self:
        _range(self.x, f"{self.id}: x")
        _range(self.y, f"{self.id}: y")
        if any(not self.x[0] < bar < self.x[1] for bar in self.bars):
            raise ValueError(f"{self.id}: средник не внутри витрины")
        return self


class Hole(Strict):
    """Пробоина в стекле: середина, радиус и сколько трещин от неё."""

    at: tuple[float, float]
    radius: Size
    cracks: int = Field(ge=0)


class Glass(Thing):
    kind: Literal["glass"]
    x: tuple[float, float]
    y: tuple[float, float]
    front: float = 0.0
    hole: Hole | None = None

    @model_validator(mode="after")
    def _hole(self) -> Self:
        _range(self.x, f"{self.id}: x")
        _range(self.y, f"{self.id}: y")
        if (hole := self.hole) is not None:
            (hx, hy), r = hole.at, hole.radius
            if not (self.x[0] < hx - r and hx + r < self.x[1] and self.y[0] < hy - r and hy + r < self.y[1]):
                raise ValueError(f"{self.id}: пробоина не внутри стекла")
        return self


class Sign(Thing):
    """Вывеска с надписью шрифтом шапки."""

    kind: Literal["sign"]
    x: tuple[float, float]
    y: tuple[float, float]
    front: float = 0.0
    text: str = Field(min_length=1)


class Door(Thing):
    """Дверь в проёме дома: front — где полотно; открытая — полотна нет, а горит она светом из глубины, с back."""

    kind: Literal["door"]
    x: tuple[float, float]
    height: Size
    front: float
    back: float
    open: bool = False

    @model_validator(mode="after")
    def _depth(self) -> Self:
        _range(self.x, f"{self.id}: x")
        if self.back >= self.front:
            raise ValueError(f"{self.id}: глубина проёма (back) не за полотном")
        return self


class Lamp(Thing):
    """Уличный фонарь на тротуаре."""

    kind: Literal["lamp"]
    at: Flat
    height: Size


class Pavement(Thing):
    """Тротуар: верх — y = 0; лежит снег — белый, нет — камень тона tone."""

    kind: Literal["pavement"]
    x: tuple[float, float]
    z: tuple[float, float]
    depth: Size
    tone: Share


class Kerb(Thing):
    """Бордюр: каменная полоса между тротуаром и мостовой; top — верх, обычно чуть ниже снега."""

    kind: Literal["kerb"]
    x: tuple[float, float]
    z: tuple[float, float]
    top: float
    bottom: float
    tone: Share


class Road(Thing):
    kind: Literal["road"]
    x: tuple[float, float]
    z: tuple[float, float]
    top: float
    depth: Size
    tone: Share


class Prints(Thing):
    """Цепочка следов: идёт по ломаной path шагом step, ступни расходятся на side от оси. who и time — подпись
    сводки: чьи и когда."""

    kind: Literal["prints"]
    path: Annotated[tuple[Flat, ...], Field(min_length=2)]
    step: Size
    side: float = Field(ge=0)
    size: tuple[Size, Size]  # длина и ширина следа
    who: str
    time: str

    @property
    def length(self) -> float:
        return sum(math.dist(a, b) for a, b in pairwise(self.path))


class Shards(Thing):
    """Осколки на земле: count треугольников размером до size в прямоугольнике area."""

    kind: Literal["shards"]
    area: tuple[Flat, Flat]
    count: int = Field(gt=0)
    size: Size

    @model_validator(mode="after")
    def _area(self) -> Self:
        _range((self.area[0][0], self.area[1][0]), f"{self.id}: x")
        _range((self.area[0][1], self.area[1][1]), f"{self.id}: z")
        return self


class Figure(Thing):
    """Фигурка: силуэт из parts.svg, выдавленный на толщину из настроек; стоит ногами в at, лицом к зрителю, повёрнута
    на turn градусов. role — роль сценария, чьи реплики комикс пишет в пузыре к этой фигурке."""

    kind: Literal["figure"]
    silhouette: str = Field(pattern=NAME)
    at: Flat
    height: Size
    turn: float = 0.0
    role: str | None = None


type Object = Annotated[
    Block
    | Cylinder
    | House
    | Window
    | Shopfront
    | Glass
    | Sign
    | Door
    | Lamp
    | Pavement
    | Kerb
    | Road
    | Prints
    | Shards
    | Figure,
    Field(discriminator="kind"),
]


class Trail(Strict):
    """Место сцены — участок цепочки следов: от и до, в метрах по её пути."""

    prints: str
    along: tuple[float, float]


class Area(Strict):
    """Место сцены — коробка: полоса снега под витриной, участок стены."""

    box: tuple[Vec, Vec]


class Snow(Strict):
    lying: bool = True
    falling: bool = False


class State(Strict):
    """Картинка загадки: время, что горит, кто и что видно, погода."""

    time: Literal["night", "dawn"]
    lit: tuple[str, ...] = ()
    show: tuple[str, ...] = ()  # скрытые предметы, которые здесь видны
    hide: tuple[str, ...] = ()  # видимые предметы, которых здесь нет
    snow: Snow = Snow()


class Chain(Strict):
    """Подпись цепочки следов в сводке: текст — из who и time цепочки; выноска — к точке at метров по её пути,
    подпись — серединой в точке label."""

    at: float = Field(ge=0)
    label: Vec


class Claim(Strict):
    """Версия подозреваемого в сводке: ломаная path пунктиром со стрелкой на конце; подпись «who: text» — серединой
    в точке label."""

    who: str = Field(min_length=1)
    text: str = Field(min_length=1)
    path: Annotated[tuple[Vec, ...], Field(min_length=2)]
    label: Vec


class Note(Strict):
    """Короткая подпись сводки: выноска — к точке at, подпись — серединой в точке label."""

    text: str = Field(min_length=1)
    at: Vec
    label: Vec


class Summary(Strict):
    """Сводка улик — схема, которая проступает на последнем плане (US-4): состояние, подписи цепочек следов, версия
    подозреваемого и короткие подписи. Подписаны все цепочки, видные в состоянии: схема не расходится со сценой."""

    state: str
    trails: dict[str, Chain]  # по порядку, в котором проходили: раньше — светлее
    claim: Claim | None = None
    notes: tuple[Note, ...] = ()


class Book(Strict):
    look: Literal["diorama", "comic"]  # как рисуется загадка: диорамой или комиксом — выбор владельца для каждой
    objects: Annotated[tuple[Object, ...], Field(min_length=1)]
    marks: dict[str, Trail | Area] = Field(default_factory=dict)
    states: Annotated[dict[str, State], Field(min_length=1)]
    summary: Summary | None = None

    @model_validator(mode="after")
    def _references(self) -> Self:
        problems: list[str] = []
        ids = [thing.id for thing in self.objects]
        if twice := sorted({name for name in ids if ids.count(name) > 1}):
            raise ValueError(f"id повторяется: {', '.join(twice)}")
        things = {thing.id: thing for thing in self.objects}
        for name, state in self.states.items():
            checks: list[tuple[tuple[str, ...], str, Callable[[Object], bool]]] = [
                (state.show, "скрытые предметы", lambda thing: thing.hidden),
                (state.hide, "видимые предметы", lambda thing: not thing.hidden),
                (state.lit, "огни", lambda thing: thing.kind in LIGHTS),
            ]
            for listed, what, fits in checks:
                if unknown := [one for one in listed if one not in things]:
                    problems.append(f"состояние {name}: нет предметов {', '.join(unknown)}")
                elif wrong := [one for one in listed if not fits(things[one])]:
                    problems.append(f"состояние {name}: {', '.join(wrong)} — не {what}")
        for name, mark in self.marks.items():
            if isinstance(mark, Trail):
                trail = things.get(mark.prints)
                if not isinstance(trail, Prints):
                    problems.append(f"место {name}: нет цепочки следов {mark.prints}")
                elif not 0 <= mark.along[0] < mark.along[1] <= trail.length:
                    problems.append(f"место {name}: участок {mark.along} не на пути длиной {trail.length:.2f} м")
            else:
                for axis, letter in enumerate("xyz"):
                    if mark.box[0][axis] > mark.box[1][axis]:
                        problems.append(f"место {name}: {letter} задом наперёд")
        if self.summary is not None:
            problems += self._summary(self.summary, things)
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def _summary(self, summary: Summary, things: dict[str, Object]) -> list[str]:
        if summary.state not in self.states:
            return [f"сводка: нет состояния {summary.state}"]
        problems = []
        chains = [thing.id for thing in self.visible(summary.state) if isinstance(thing, Prints)]
        for name, chain in summary.trails.items():
            trail = things.get(name)
            if not isinstance(trail, Prints):
                problems.append(f"сводка: нет цепочки следов {name}")
            elif name not in chains:
                problems.append(f"сводка: цепочки {name} в состоянии {summary.state} не видно")
            elif chain.at > trail.length:
                problems.append(f"сводка: выноска {name} на {chain.at:g} м — дальше пути длиной {trail.length:.2f} м")
        if unnamed := [name for name in chains if name not in summary.trails]:
            problems.append(f"сводка: цепочки без подписи — {', '.join(unnamed)}")
        return problems

    def visible(self, state: str) -> list[Object]:
        """Предметы, видные в состоянии."""
        chosen = self.states[state]
        return [
            thing
            for thing in self.objects
            if (not thing.hidden or thing.id in chosen.show) and thing.id not in chosen.hide
        ]


class _Scene(RootModel[Book]):
    pass


def load_scene(folder: Path) -> Book | None:
    """Сцена загадки или None, если её нет."""
    file = folder / SCENE
    return load(file, _Scene).root if file.is_file() else None


# ---------------------------------------------------------------------------------------------------------- габариты


def parts(thing: Object, figure: tuple[float, float]) -> dict[str, Box]:
    """Части предмета и их габариты. figure — ширина силуэта к росту и толщина фигурки, м."""
    match thing:
        case Block():
            (x0, y0, z0), (x1, y1, z1) = thing.box
            return {"body": (x0, y0, z0, x1, y1, z1)}
        case Cylinder():
            (x, y, z), r = thing.at, thing.radius
            return {"body": (x - r, y, z - r, x + r, y + thing.height, z + r)}
        case House():
            return _house(thing)
        case Window():
            (x, y), (w, h), f = thing.at, thing.size, thing.front
            return {
                "pane": (x, y, f, x + w, y + h, f + PRINT_DEPTH),
                "sill": (x - WINDOW_FRAME, y - WINDOW_SILL, f, x + w + WINDOW_FRAME, y, f + WINDOW_OUT),
                "lintel": (x - WINDOW_FRAME, y + h, f, x + w + WINDOW_FRAME, y + h + WINDOW_LINTEL, f + WINDOW_FRAME),
            }
        case Shopfront():
            (x0, x1), (y0, y1), f = thing.x, thing.y, thing.front
            out = {
                "riser": (x0, 0.0, f, x1, y0, f + SHOP_RISER),
                "sill": (x0, y0, f, x1, y0 + SHOP_FRAME / 2, f + SHOP_OUT),
                "top": (x0, y1 - SHOP_FRAME, f, x1, y1, f + SHOP_RISER),
                "left": (x0, y0, f, x0 + SHOP_FRAME, y1, f + SHOP_RISER),
                "right": (x1 - SHOP_FRAME, y0, f, x1, y1, f + SHOP_RISER),
            }
            half = SHOP_FRAME / 2
            out |= {f"bar-{i}": (b - half, y0, f, b + half, y1, f + SHOP_RISER) for i, b in enumerate(thing.bars)}
            return out
        case Glass():
            (x0, x1), (y0, y1), f = thing.x, thing.y, thing.front
            return {"pane": (x0, y0, f, x1, y1, f + PRINT_DEPTH)}
        case Sign():
            (x0, x1), (y0, y1), f = thing.x, thing.y, thing.front
            return {"board": (x0, y0, f, x1, y1, f + SIGN_OUT)}
        case Door():
            (x0, x1), f, b = thing.x, thing.front, thing.back
            back = {"back": (x0, 0.0, b, x1, thing.height, b + DOOR_BACK)}  # глубина проёма: горит или темна
            return back if thing.open else {"leaf": (x0, 0.0, f - LEAF, x1, thing.height, f)} | back
        case Lamp():
            (x, z), h, r = thing.at, thing.height, LAMP_POST
            half = LAMP_HALF
            return {
                "post": (x - r, 0.0, z - r, x + r, h - LAMP_HEAD, z + r),
                "head": (x - half, h - LAMP_HEAD, z - half, x + half, h, z + half),
            }
        case Pavement():
            (x0, x1), (z0, z1) = thing.x, thing.z
            return {"body": (x0, -thing.depth, z0, x1, 0.0, z1)}
        case Kerb():
            (x0, x1), (z0, z1) = thing.x, thing.z
            return {"body": (x0, thing.bottom, z0, x1, thing.top, z1)}
        case Road():
            (x0, x1), (z0, z1) = thing.x, thing.z
            return {"body": (x0, thing.top - thing.depth, z0, x1, thing.top, z1)}
        case Prints():
            xs, zs = [p[0] for p in thing.path], [p[1] for p in thing.path]
            pad = thing.side + max(thing.size)
            return {"trail": (min(xs) - pad, 0.0, min(zs) - pad, max(xs) + pad, PRINT_DEPTH, max(zs) + pad)}
        case Shards():
            ((x0, z0), (x1, z1)), s = thing.area, thing.size  # осколок выходит за площадку и встаёт над снегом
            return {"heap": (x0 - s, 0.0, z0 - s, x1 + s, s, z1 + s)}
        case Figure():
            (x, z), h = thing.at, thing.height
            ratio, depth = figure
            half_x = h * ratio / 2
            half_z = depth / 2 if thing.turn == 0 else half_x
            return {"body": (x - half_x, 0.0, z - half_z, x + half_x, h, z + half_z)}


def _house(house: House) -> dict[str, Box]:
    """Дом из частей: тело за нишами и стена перед ним, разрезанная проёмами на столбцы и куски."""
    (x0, x1), top, f = house.x, house.height, house.front
    inner = f - house.recess
    out: dict[str, Box] = {"body": (x0, 0.0, f - house.depth, x1, top, inner)}
    edges = sorted({x0, x1, *(x for one in house.openings for x in one.x)})
    for column, (left, right) in enumerate(pairwise(edges)):
        holes = sorted(one.y for one in house.openings if one.x[0] <= left and right <= one.x[1])
        bottom = 0.0
        for piece, (low, high) in enumerate([*holes, (top, top)]):
            if low > bottom:
                out[f"wall-{column}-{piece}"] = (left, bottom, inner, right, low, f)
            bottom = high
    if (c := house.cornice) is not None:
        out["cornice"] = (x0 - CORNICE_OVERHANG, c.y, f, x1 + CORNICE_OVERHANG, c.y + c.height, f + c.depth)
    return out


def boxes(book: Book, state: str, figure: tuple[float, float]) -> list[tuple[str, Box]]:
    """Габариты всех видимых в состоянии частей: имя предмета и коробка."""
    return [(thing.id, box) for thing in book.visible(state) for box in parts(thing, figure).values()]


# ----------------------------------------------------------------------------------------------------------- обводка


@dataclass(frozen=True)
class Target:
    """Что обводит красный карандаш: точки цели в метрах — по ним страница строит овал и проверяет, не закрыта ли
    цель, — и предметы, которые её не закрывают: она сама."""

    points: tuple[Vec, ...]
    own: tuple[str, ...]


def unseen(book: Book, state: str, name: str) -> str | None:
    """Почему цель name не обвести в состоянии state: её нет в сцене или она там скрыта. None — обвести можно."""
    visible = {thing.id for thing in book.visible(state)}
    if (mark := book.marks.get(name)) is not None:
        if isinstance(mark, Trail) and mark.prints not in visible:
            return f"место {name} — на следах {mark.prints}, а в картинке {state} их нет"
        return None
    if all(thing.id != name for thing in book.objects):
        return f"нет предмета или места {name} в {SCENE}"
    return None if name in visible else f"предмет {name} в картинке {state} скрыт"


def aim(book: Book, name: str, figure: tuple[float, float], circle: CircleConfig) -> Target:
    """Точки цели: участок цепочки — по её пути, место-коробка и предмет — сеткой по граням частей."""
    if (mark := book.marks.get(name)) is not None:
        if isinstance(mark, Area):
            return Target(tuple(_lattice(_box(mark.box), circle)), ())
        trail = next(thing for thing in book.objects if thing.id == mark.prints)
        assert isinstance(trail, Prints)  # иначе сцена не прошла бы проверку
        return Target(_trail(trail.path, mark.along, circle.step_m), (trail.id,))
    thing = next(thing for thing in book.objects if thing.id == name)
    if isinstance(thing, Prints):
        return Target(_trail(thing.path, (0.0, thing.length), circle.step_m), (name,))
    points = [point for box in parts(thing, figure).values() for point in _lattice(box, circle)]
    return Target(tuple(points), (name,))


# ------------------------------------------------------------------------------------------------------------ сводка


def schema(book: Book, tones: tuple[float, ...]) -> dict[str, Any]:
    """Схема сводки для страницы — из самой сцены (ФТ-13): цепочки следов с путём, тоном и подписью из who и time,
    версия подозреваемого пунктиром, короткие подписи. tones — доли туши цепочек по их порядку в сводке."""
    summary = book.summary
    assert summary is not None and len(tones) >= len(summary.trails)  # иначе раскадровка не прошла бы проверку
    things = {thing.id: thing for thing in book.objects}
    trails = []
    for (name, chain), tone in zip(summary.trails.items(), tones, strict=False):
        trail = things[name]
        assert isinstance(trail, Prints)
        trails.append(
            {
                "id": name,
                "text": f"{trail.who[:1].upper()}{trail.who[1:]}\n{trail.time}",  # чьи — строкой, когда — под ними
                "path": [[x, 0.0, z] for x, z in trail.path],
                "at": list(_trail(trail.path, (chain.at, chain.at), 1.0)[0]),  # точка пути на chain.at метрах
                "label": list(chain.label),
                "tone": tone,
            }
        )
    claim = summary.claim
    return {
        "trails": trails,
        "claim": None
        if claim is None
        else {"text": f"{claim.who}: {claim.text}", "path": [list(p) for p in claim.path], "label": list(claim.label)},
        "notes": [{"text": note.text, "at": list(note.at), "label": list(note.label)} for note in summary.notes],
    }


def _box(corners: tuple[Vec, Vec]) -> Box:
    (x0, y0, z0), (x1, y1, z1) = corners
    return (x0, y0, z0, x1, y1, z1)


def _trail(path: tuple[Flat, ...], along: tuple[float, float], step: float) -> tuple[Vec, ...]:
    """Точки на снегу по ломаной path от along[0] до along[1] метров пути через step, концы — всегда."""
    count = max(1, math.ceil((along[1] - along[0]) / step))
    wanted = [along[0] + (along[1] - along[0]) * i / count for i in range(count + 1)]
    out: list[Vec] = []
    walked = 0.0
    legs = list(pairwise(path))
    for n, ((ax, az), (bx, bz)) in enumerate(legs):
        length = math.dist((ax, az), (bx, bz))
        while wanted and (wanted[0] <= walked + length or n == len(legs) - 1):
            k = (wanted.pop(0) - walked) / length
            out.append((ax + (bx - ax) * k, 0.0, az + (bz - az) * k))
        walked += length
    return tuple(out)


def _lattice(box: Box, circle: CircleConfig) -> list[Vec]:
    """Точки на гранях коробки: сетка через step_m, но не больше samples вдоль стороны; плоская сторона — один ряд."""
    axes: list[list[float]] = []
    for low, high in ((box[0], box[3]), (box[1], box[4]), (box[2], box[5])):
        count = 1 if high == low else min(circle.samples, max(2, math.ceil((high - low) / circle.step_m) + 1))
        axes.append([low + (high - low) * i / max(1, count - 1) for i in range(count)])
    edge = [{values[0], values[-1]} for values in axes]
    return [
        (x, y, z) for x in axes[0] for y in axes[1] for z in axes[2] if x in edge[0] or y in edge[1] or z in edge[2]
    ]


# ------------------------------------------------------------------------------------------------------------ сборка


@dataclass(frozen=True)
class Assembled:
    """Собранная картинка загадки: то, что читает страница, его отпечаток и виды предметов в ней."""

    data: bytes
    digest: str
    kinds: tuple[str, ...]


def assemble(book: Book, state: str, silhouettes: Path, shorts: ShortsConfig) -> Assembled:
    """Состояние state — в сцену для страницы: видимые предметы с габаритами частей, огни, силуэты. Отказ — с местом."""
    if state not in book.states:
        raise DetectiveError(f"нет состояния {state} в {SCENE}, есть: {', '.join(book.states)}")
    chosen, look = book.states[state], shorts.diorama
    red = shorts.red
    if is_red(look.warm, red.delta_e, "shorts.diorama.warm"):
        raise DetectiveError(f"цвет огней {look.warm} — красное до слов выдаёт разгадку")
    symbols = _symbols(silhouettes)
    figure = (look.figure.width, look.figure.depth)
    objects: list[dict[str, Any]] = []
    for thing in book.visible(state):
        entry = thing.model_dump(mode="json") | {"parts": {k: list(v) for k, v in parts(thing, figure).items()}}
        if thing.kind in LIGHTS:
            entry["lit"] = thing.id in chosen.lit
        if isinstance(thing, Figure):
            entry["svg"], entry["red"] = _silhouette(symbols, thing.silhouette, silhouettes.name, shorts)
            entry["depth"] = look.figure.depth
        objects.append(entry)
    scene = {"time": chosen.time, "snow": chosen.snow.model_dump(), "warm": look.warm, "objects": objects}
    data = json.dumps(scene, ensure_ascii=False, sort_keys=True).encode()
    kinds = tuple(sorted({entry["kind"] for entry in objects}))
    return Assembled(data, hashlib.sha256(data).hexdigest(), kinds)


def _symbols(file: Path) -> dict[str, ET.Element]:
    try:
        root = ET.parse(file).getroot()
    except FileNotFoundError as exc:
        raise DetectiveError(f"нет файла {file}") from exc
    except ET.ParseError as exc:
        raise DetectiveError(f"{file} не разобран: {exc}") from exc
    return {element.get("id", ""): element for element in root.iter(f"{{{SVG}}}symbol")}


def _silhouette(symbols: dict[str, ET.Element], name: str, file: str, shorts: ShortsConfig) -> tuple[str, list[str]]:
    """Силуэт фигурки отдельным SVG и его красные краски, как они записаны: красное — только у разрешённых силуэтов
    (галстук Лазара); комикс оставляет его красным поверх туши."""
    if name not in symbols:
        raise DetectiveError(f"нет силуэта {name} в {file}, есть: {', '.join(sorted(symbols))}")
    symbol = symbols[name]
    red: set[str] = set()
    for element in symbol.iter():
        tag = element.tag.rpartition("}")[2]
        if tag == "style":
            raise DetectiveError(f"{file}#{name}: <style> — краску силуэта пишут в его элементах, иначе не проверить")
        styled = (part.partition(":") for part in element.get("style", "").split(";") if part.strip())
        paints = [(attribute, element.get(attribute)) for attribute in COLORED]
        paints += [(key.strip(), value) for key, _, value in styled if key.strip() in COLORED]
        for attribute, value in paints:
            if value is None:
                continue
            where = f"{file}#{name}: <{tag}> {attribute}"
            if "url(" in value:
                raise DetectiveError(f"{where}={value}: краска силуэта — цвет числом, иначе её не проверить")
            if is_red(value, shorts.red.delta_e, where):
                if name not in shorts.red.allowed:
                    raise DetectiveError(f"{where}={value} — красное до слов выдаёт разгадку")
                red.add(value.strip().lower())
    wrapper = ET.Element(f"{{{SVG}}}svg")
    wrapper.extend(list(symbol))
    return ET.tostring(wrapper, encoding="unicode"), sorted(red)
