"""Сцена загадки — её место в объёме (`shorts/<загадка>/scene.yaml`; `docs/TZ/shorts.md`, ФТ-3, ФТ-12).

Мир в метрах: x вдоль улицы, y вверх, z от фасада к зрителю; фасад — z = 0, снег на тротуаре — y = 0. Предметы — из
общей библиотеки: у каждого вида свой модуль страницы `tools/graphics/page/scenery/kinds/<вид>.js`, а здесь — его поля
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
LIGHTS = ("lamp", "lantern", "window", "door", "table-lamp")  # что горит, когда состояние его зажжёт
# Части предметов: страница строит их ровно по этим габаритам. Числа — пропорции библиотеки, не сцены.
WINDOW_SILL, WINDOW_LINTEL, WINDOW_OUT, WINDOW_FRAME = 0.12, 0.14, 0.16, 0.1  # подоконник, перемычка, вынос, рама
SHOP_RISER, SHOP_FRAME, SHOP_OUT = 0.1, 0.1, 0.16  # цоколь витрины от стены, рама, вынос подоконника
SIGN_OUT = 0.14  # толщина вывески
LEAF = 0.05  # толщина двери
DOOR_BACK = 0.005  # толщина глубины проёма за дверью: плоскость, которая горит светом из лавки
PANEL_OUT, PANEL_SIDE, PANEL_END = 0.03, 0.1, 0.2  # филёнки двери: выступ, отступ от краёв полотна, от низа и верха
LAMP_POST, LAMP_HEAD, LAMP_HALF = 0.08, 0.5, 0.2  # радиус столба, высота фонаря на нём, его полуширина
LANTERN_ROD, LANTERN_HEAD, LANTERN_HALF = 0.015, 0.32, 0.11  # подвес фонаря у двери: радиус тяги, высота, полуширина
ROOF_WIDE, ROOF_LOW, ROOF_HIGH = 1.6, 0.225, 0.025  # шапка фонаря: радиус к полуширине, низ и верх от верха фонаря
PRINT_DEPTH = 0.01  # след в снегу
CRACK_OUT = 0.005  # трещины пробоины выступают перед стеклом (kinds/glass.js)
CORNICE_OVERHANG = 0.15  # карниз шире дома с каждой стороны
DRY_LIFT = 0.004  # сухое место — пласт над землёй, чтобы не мерцало с ней; тоньше следа
BLIND = 0.01  # толщина шторы: полотно у внутреннего края проёма
# Настольная лампа: подставка — радиус и высота, ножка — радиус, лампочка — радиус; колпак над лампочкой — от неё
# до низа, радиус низа и высота (верх вдвое уже — kinds/table-lamp.js). Колпак узкий и сбоку лампочку открывает: к
# головам людей, на 10–18° выше лампочки, свет идёт прямо (`shorts/04-blind/CASE.md`, «Пробные связки»).
TABLE_FOOT, TABLE_STEM, TABLE_BULB = (0.09, 0.03), 0.012, 0.03
TABLE_SHADE = (0.05, 0.07, 0.11)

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


class Facade(Thing):
    """Предмет фасада. across — он на той стороне улицы и смотрит на −z: координаты пишутся как есть, в мире, а
    строится он как обычный, фасадом к +z, и отражается по z в плоскости своего front."""

    front: float = 0.0
    across: bool = False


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


class House(Facade):
    """Дом: стена с проёмами и тело за ней. Проёмы — ниши глубиной recess, а не дыры в коробке: из двери падает свет,
    и тень от фасада вокруг неё настоящая."""

    kind: Literal["house"]
    x: tuple[float, float]
    height: Size
    depth: Size
    recess: Size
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


class Window(Facade):
    """Окно на фасаде: at — левый нижний угол стекла."""

    kind: Literal["window"]
    at: tuple[float, float]
    size: tuple[Size, Size]


class Shopfront(Facade):
    """Витрина: цоколь, подоконник, рама и средники bars; за стеклом — темнота лавки. Само стекло — предмет glass."""

    kind: Literal["shopfront"]
    x: tuple[float, float]
    y: tuple[float, float]  # стекло: от верха цоколя до рамы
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


class Glass(Facade):
    kind: Literal["glass"]
    x: tuple[float, float]
    y: tuple[float, float]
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


class Sign(Facade):
    """Вывеска с надписью шрифтом шапки."""

    kind: Literal["sign"]
    x: tuple[float, float]
    y: tuple[float, float]
    text: str = Field(min_length=1)


class Door(Facade):
    """Дверь в проёме дома: front — где полотно; открытая — полотна нет, а горит она светом из глубины, с back. back —
    глубже полотна: за ним у двери этой стороны улицы, перед ним — у двери той (across)."""

    kind: Literal["door"]
    x: tuple[float, float]
    height: Size
    front: float
    back: float
    open: bool = False

    @model_validator(mode="after")
    def _depth(self) -> Self:
        _range(self.x, f"{self.id}: x")
        if (self.back <= self.front) if self.across else (self.back >= self.front):
            raise ValueError(f"{self.id}: глубина проёма (back) не за полотном")
        return self


class Lamp(Thing):
    """Уличный фонарь на тротуаре."""

    kind: Literal["lamp"]
    at: Flat
    height: Size


class Lantern(Thing):
    """Фонарь у двери: висит на тяге длиной drop с высоты hang — под козырьком или на кронштейне."""

    kind: Literal["lantern"]
    at: Flat
    hang: Size
    drop: float = Field(ge=0)

    @model_validator(mode="after")
    def _above(self) -> Self:
        if self.hang - self.drop - LANTERN_HEAD <= 0:
            raise ValueError(f"{self.id}: фонарь ниже земли")
        return self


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


class Dry(Thing):
    """Сухое место на мокрой земле — где ночью стояла машина (`docs/ARCHIVE/TZ-rain.md`, ФТ-2): контур outline на
    земле с верхом top, край неровный на ragged метров в обе стороны. Тон — той земли, на которой оно лежит: сухой
    камень среди того же камня, мокрого."""

    kind: Literal["dry"]
    outline: Annotated[tuple[Flat, ...], Field(min_length=3)]
    top: float
    ragged: float = Field(ge=0)


type Turn = Literal[0, 90, 180, 270]  # части предметов — коробки по осям, поэтому поворот только на прямой угол


class Car(Thing):
    """Машина начала тридцатых (`docs/ARCHIVE/TZ-rain.md`, ФТ-4): середина в at, перед повёрнут на turn градусов, как у
    фигурки и на странице: 0 — к +x, 90 — к −z, 180 — к −x, 270 — к +z; base — высота земли под колёсами: у мостовой —
    её верх. style — седан или лондонский кэб: у кэба
    открытое место шофёра с площадкой для багажа, сложенный верх над задним сиденьем и флажок счётчика. tone — тон
    кузова; spare — тон чехла запасного колеса сзади, None — колесо без чехла. Фары не горят: ночью машина без огней."""

    kind: Literal["car"]
    at: Flat
    base: float = 0.0
    turn: Turn = 0
    style: Literal["saloon", "cab"] = "saloon"
    tone: Share
    spare: Share | None = None


class Bicycle(Thing):
    """Велосипед, лежащий на боку: середина между осями колёс в at, перед — по turn, как у машины; рама — к +z при
    turn 0, руль торчит вверх; base — высота земли под ним, как у машины."""

    kind: Literal["bicycle"]
    at: Flat
    base: float = 0.0
    turn: Turn = 0


class RoomWindow(Strict):
    """Окно комнаты: проём в её стене на улицу от x[0] до x[1], от подоконника y[0] до верха y[1]; blind — проём
    закрыт шторой."""

    x: tuple[float, float]
    y: tuple[float, float]
    blind: bool = False


class Room(Facade):
    """Комната первого этажа изнутри (`docs/TZ/room.md`, ФТ-1): дом от x[0] до x[1] глубиной depth и высотой height,
    в нём на полу y = 0 — комната под потолком ceiling, со стенами толщиной wall; стена на улицу — фасад front, в ней
    окно. Выше потолка дом сплошной. Стены изнутри — тона inside, снаружи — tone, пол — floor. Камера стоит в пустой
    комнате, а в стены не заходит: комната — части, а не одна коробка."""

    kind: Literal["room"]
    x: tuple[float, float]
    depth: Size
    height: Size
    ceiling: Size
    wall: Size
    tone: Share
    inside: Share
    floor: Share
    window: RoomWindow

    @model_validator(mode="after")
    def _fits(self) -> Self:
        _range(self.x, f"{self.id}: x")
        w, (wx0, wx1), (sill, top) = self.wall, self.window.x, self.window.y
        if not (2 * w < self.x[1] - self.x[0] and 2 * w < self.depth):
            raise ValueError(f"{self.id}: стены толщиной {w:g} не оставляют комнаты")
        if not self.ceiling < self.height:
            raise ValueError(f"{self.id}: потолок {self.ceiling:g} не ниже дома {self.height:g}")
        _range(self.window.x, f"{self.id}: окно x")
        _range(self.window.y, f"{self.id}: окно y")
        if not (self.x[0] + w <= wx0 and wx1 <= self.x[1] - w and sill > 0 and top < self.ceiling):
            raise ValueError(f"{self.id}: окно {self.window.x}×{self.window.y} не внутри стены комнаты")
        return self


class TableLamp(Thing):
    """Настольная лампа (`docs/TZ/room.md`, ФТ-3): стоит в at на высоте base — на столике; лампочка — на высоте bulb
    от пола, под узким колпаком, сбоку открыта. Горит, когда её зажжёт картинка: светит из лампочки во все стороны,
    тени чёткие."""

    kind: Literal["table-lamp"]
    at: Flat
    base: float = 0.0
    bulb: Size

    @model_validator(mode="after")
    def _stands(self) -> Self:
        if self.bulb - TABLE_BULB <= self.base + TABLE_FOOT[1]:
            raise ValueError(f"{self.id}: лампочка на {self.bulb:g} — не над подставкой на {self.base:g}")
        return self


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
    на turn градусов. base — высота низа силуэта: 0 — на земле, у той, что выглянула из окна, — подоконник. role —
    роль сценария, чьи реплики комикс пишет в пузыре к этой фигурке."""

    kind: Literal["figure"]
    silhouette: str = Field(pattern=NAME)
    at: Flat
    base: float = 0.0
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
    | Lantern
    | Pavement
    | Kerb
    | Road
    | Dry
    | Car
    | Bicycle
    | Room
    | TableLamp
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


class Note(Strict):
    """Подпись с выноской: подпись — серединой в точке label, выноска — к точке at. Короткая подпись сводки или метка
    места на картинке загадки."""

    text: str = Field(min_length=1)
    at: Vec
    label: Vec


class State(Strict):
    """Картинка загадки: время, что горит, кто и что видно, погода."""

    time: Literal["night", "dawn"]
    lit: tuple[str, ...] = ()
    show: tuple[str, ...] = ()  # скрытые предметы, которые здесь видны
    hide: tuple[str, ...] = ()  # видимые предметы, которых здесь нет
    snow: Snow = Snow()
    wet: bool = False  # земля мокрая: мостовая, тротуар и бордюр темнее и блестят (docs/ARCHIVE/TZ-rain.md, ФТ-1)
    rain: bool = False  # идёт дождь: косые струи, только на мокрой земле (ФТ-3)
    pins: tuple[Note, ...] = ()  # метки мест: на каждом плане с этой картинкой, весь план (docs/ARCHIVE/TZ-pins.md)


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


class Section(Strict):
    """Разрез улицы в сводке (`docs/ARCHIVE/TZ-sightlines.md`): плоскость поперёк улицы на x, окно чертежа по z и y и
    предметы вне плоскости, которые чертёж показывает целиком (beyond). Фигурки чертёж показывает всегда — силуэтами."""

    x: float
    z: tuple[float, float]
    y: tuple[float, float]
    beyond: tuple[str, ...] = ()


class Sight(Strict):
    """Линия взгляда в разрезе: от глаз eye фигурки who к точке at фигурки whom; stops — предмет, у которого она
    обрывается, None — проходит. Где она обрывается на деле, считает sight() по предметам сцены и сверяет со stops."""

    who: str
    eye: Vec
    whom: str
    at: Vec
    stops: str | None = None


class Summary(Strict):
    """Сводка улик — схема, которая проступает на последнем плане (US-4): состояние и короткие подписи, а ещё либо
    схема на земле — подписи цепочек следов и версия подозреваемого; подписаны все цепочки, видные в состоянии, —
    либо разрез улицы с линиями взгляда (`docs/ARCHIVE/TZ-sightlines.md`). Схема не расходится со сценой."""

    state: str
    trails: dict[str, Chain] = Field(default_factory=dict)  # по порядку, в котором проходили: раньше — светлее
    claim: Claim | None = None
    notes: tuple[Note, ...] = ()
    section: Section | None = None
    sights: tuple[Sight, ...] = ()  # по очереди: в каком порядке их рисует сводка


class Book(Strict):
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
        for thing in self.objects:
            if isinstance(thing, Dry) and ground(thing, self.objects) is None:
                problems.append(
                    f"{thing.id}: не на одной земле — контур с краем не лежит целиком на мостовой, тротуаре или "
                    f"бордюре с верхом {thing.top:g}"
                )
        for name in self.states:
            problems += self._weather(name, things)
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

    def _weather(self, name: str, things: dict[str, Object]) -> list[str]:
        """Мокрая земля — не под снегом; сухое место лежит на одной земле и видно только на ней, мокрой."""
        state, problems = self.states[name], []
        if state.wet and state.snow.lying:
            problems.append(f"состояние {name}: мокрая земля под снегом — у мокрой картинки snow: {{lying: false}}")
        if state.rain and not state.wet:
            problems.append(f"состояние {name}: дождь на сухой земле — так не бывает, нужно wet: true")
        if state.rain and state.snow.falling:
            problems.append(f"состояние {name}: дождь со снегом — его сцена не рисует")
        seen = {thing.id for thing in self.visible(name)}
        for thing in things.values():
            if not isinstance(thing, Dry) or thing.id not in seen:
                continue
            if (under := ground(thing, self.objects)) is not None and under.id not in seen:
                problems.append(f"состояние {name}: сухое место {thing.id} видно без земли {under.id}")
            if not state.wet:
                problems.append(f"состояние {name}: сухое место {thing.id} видно на сухой земле — их не отличить")
        return problems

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
        if summary.section is None and (unnamed := [name for name in chains if name not in summary.trails]):
            problems.append(f"сводка: цепочки без подписи — {', '.join(unnamed)}")
        return problems + self._section(summary, things)

    def _section(self, summary: Summary, things: dict[str, Object]) -> list[str]:
        """Разрез: без схемы на земле и с линиями взгляда; всё, на что он ссылается, видно в состоянии сводки."""
        section = summary.section
        if section is None:
            return ["сводка: линии взгляда — только у разреза (section)"] if summary.sights else []
        problems = []
        if summary.trails or summary.claim is not None:
            problems.append("сводка: разрез и схема на земле (цепочки следов, версия) в одной сводке")
        if not summary.sights:
            problems.append("сводка: разрез без линий взгляда")
        for axis, (low, high) in (("z", section.z), ("y", section.y)):
            if not low < high:
                problems.append(f"сводка: окно разреза по {axis} — {low:g} не меньше {high:g}")
        seen = {thing.id for thing in self.visible(summary.state)}

        def missing(name: str, what: str) -> str | None:
            if name not in things:
                return f"сводка: {what} — нет предмета {name}"
            return None if name in seen else f"сводка: {what} — {name} в состоянии {summary.state} не видно"

        problems += [why for name in section.beyond if (why := missing(name, "предмет за разрезом"))]
        for sight in summary.sights:
            line = f"линия {sight.who} → {sight.whom}"
            for name in (sight.who, sight.whom):
                if (why := missing(name, line)) is not None:
                    problems.append(why)
                elif not isinstance(things[name], Figure):
                    problems.append(f"сводка: {line} — {name} не фигурка")
            if sight.stops is not None and (why := missing(sight.stops, f"{line}, преграда")) is not None:
                problems.append(why)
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
    """Части предмета и их габариты в мире. figure — ширина силуэта к росту и толщина фигурки, м."""
    shape = _shape(built(thing), figure)
    if not (isinstance(thing, Facade) and thing.across):
        return shape
    f = thing.front
    return {name: (x0, y0, 2 * f - z1, x1, y1, 2 * f - z0) for name, (x0, y0, z0, x1, y1, z1) in shape.items()}


def built(thing: Object) -> Object:
    """Предмет таким, каким его строит страница: фасадом к +z. У предмета той стороны улицы (across) страница отражает
    построенное по z в плоскости front; здесь отражается то, что меряют от неё, — глубина проёма двери."""
    if isinstance(thing, Door) and thing.across:
        return thing.model_copy(update={"back": 2 * thing.front - thing.back})
    return thing


def _shape(thing: Object, figure: tuple[float, float]) -> dict[str, Box]:
    """Части предмета, построенного фасадом к +z."""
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
            pane = {"pane": (x0, y0, f, x1, y1, f + PRINT_DEPTH)}
            if thing.hole is None:
                return pane
            return pane | {"cracks": (x0, y0, f + PRINT_DEPTH, x1, y1, f + PRINT_DEPTH + CRACK_OUT)}
        case Sign():
            (x0, x1), (y0, y1), f = thing.x, thing.y, thing.front
            return {"board": (x0, y0, f, x1, y1, f + SIGN_OUT)}
        case Door():
            (x0, x1), f, b = thing.x, thing.front, thing.back
            back = {"back": (x0, 0.0, b, x1, thing.height, b + DOOR_BACK)}  # глубина проёма: горит или темна
            if thing.open:
                return back
            h, side = thing.height, PANEL_SIDE
            panels = (x0 + side, PANEL_END, f, x1 - side, h - PANEL_END, f + PANEL_OUT)  # выступают перед полотном
            return {"leaf": (x0, 0.0, f - LEAF, x1, h, f), "panels": panels} | back
        case Lamp():
            (x, z), h, r = thing.at, thing.height, LAMP_POST
            half = LAMP_HALF
            return {
                "post": (x - r, 0.0, z - r, x + r, h - LAMP_HEAD, z + r),
                "head": (x - half, h - LAMP_HEAD, z - half, x + half, h, z + half),
                "roof": _roof(x, z, h, LAMP_HEAD, half),
            }
        case Lantern():
            (x, z), r, half = thing.at, LANTERN_ROD, LANTERN_HALF
            low = thing.hang - thing.drop
            return {
                "rod": (x - r, low, z - r, x + r, thing.hang, z + r),
                "head": (x - half, low - LANTERN_HEAD, z - half, x + half, low, z + half),
                "roof": _roof(x, z, low, LANTERN_HEAD, half),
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
        case Dry():
            x0, z0, x1, z1 = _spread(thing)
            return {"patch": (x0, thing.top, z0, x1, thing.top + DRY_LIFT, z1)}
        case Car():
            return _turned(CARS[thing.style], thing.at, thing.base, thing.turn)
        case Bicycle():
            return _turned(BICYCLE, thing.at, thing.base, thing.turn)
        case Room():
            return _room(thing)
        case TableLamp():
            return _table_lamp(thing)
        case Prints():
            xs, zs = [p[0] for p in thing.path], [p[1] for p in thing.path]
            pad = thing.side + max(thing.size)
            return {"trail": (min(xs) - pad, 0.0, min(zs) - pad, max(xs) + pad, PRINT_DEPTH, max(zs) + pad)}
        case Shards():
            ((x0, z0), (x1, z1)), s = thing.area, thing.size  # осколок выходит за площадку и встаёт над снегом
            return {"heap": (x0 - s, 0.0, z0 - s, x1 + s, s, z1 + s)}
        case Figure():
            (x, z), h, y = thing.at, thing.height, thing.base
            ratio, depth = figure
            half_x = h * ratio / 2
            half_z = depth / 2 if thing.turn == 0 else half_x
            return {"body": (x - half_x, y, z - half_z, x + half_x, y + h, z + half_z)}


def _chassis(front: float, back: float, nose: float, tail: float, track: float) -> dict[str, Box]:
    """Общее у седана и кэба: колёса на осях front и back, крылья над ними и подножки между, фары и бампер у носа
    nose, запасное колесо за хвостом tail. Перед — к +x, левый борт — к −z."""
    r, w = CAR_WHEEL
    gap, half = CAR_WING
    reach = r + gap
    out: dict[str, Box] = {}
    for i, (x, side) in enumerate([(front, -1), (front, 1), (back, -1), (back, 1)]):
        z = side * track
        out[f"wheel-{i}"] = (x - r, 0.0, z - w / 2, x + r, 2 * r, z + w / 2)
        out[f"wing-{i}"] = (x - reach, r, z - half, x + reach, r + reach, z + half)  # дуга над колесом от оси
    step = (back + reach, CAR_STEP[0], track - half, front - reach, CAR_STEP[1], track + half)
    out["step-left"] = (step[0], step[1], -step[5], step[3], step[4], -step[2])
    out["step-right"] = step
    lx, ly, lz, lr = CAR_LAMP
    out["lamp-left"] = (nose, ly - lr, -lz - lr, nose + lx, ly + lr, -lz + lr)
    out["lamp-right"] = (nose, ly - lr, lz - lr, nose + lx, ly + lr, lz + lr)
    bx, by0, by1, bz = CAR_BUMPER
    out["bumper"] = (nose + lx, by0, -bz, nose + lx + bx, by1, bz)
    sx, sy, sr = CAR_SPARE
    out["spare"] = (tail - sx, sy - sr, -sr, tail, sy + sr, sr)
    return out


def _box_of(x: tuple[float, float], y: tuple[float, float], z: tuple[float, float]) -> Box:
    return (x[0], y[0], z[0], x[1], y[1], z[1])


# Седан начала тридцатых, вроде «морриса-каули»: 3,8 м в длину, 1,7 м в высоту. Перед — к +x, середина — в нуле.
CAR_WHEEL = (0.34, 0.13)  # радиус и ширина колеса
CAR_WING = (0.06, 0.13)  # крыло — полукруглая дуга над колесом от высоты оси: зазор до шины и полуширина
CAR_STEP = (0.38, 0.44)  # подножка: низ и верх
CAR_LAMP = (0.2, 1.06, 0.45, 0.11)  # фара: длина, высота середины, от оси вбок, радиус
CAR_BUMPER = (0.07, 0.38, 0.48, 0.62)  # бампер: толщина, низ, верх, полуширина
CAR_SPARE = (0.15, 0.65, 0.35)  # запасное колесо сзади: толщина, высота середины, радиус
CARS: dict[str, dict[str, Box]] = {
    "saloon": _chassis(front=1.05, back=-1.15, nose=1.55, tail=-1.8, track=0.62)
    | {
        "body": _box_of((-1.75, 0.55), (0.40, 1.05), (-0.52, 0.52)),
        "bonnet": _box_of((0.55, 1.55), (0.55, 1.10), (-0.45, 0.45)),
        "radiator": _box_of((1.48, 1.55), (0.50, 1.15), (-0.32, 0.32)),
        "cabin": _box_of((-1.60, 0.55), (1.05, 1.70), (-0.60, 0.60)),
        "glass-left": _box_of((-1.45, 0.40), (1.13, 1.55), (-0.61, -0.60)),
        "glass-right": _box_of((-1.45, 0.40), (1.13, 1.55), (0.60, 0.61)),
        "screen": _box_of((0.55, 0.56), (1.12, 1.62), (-0.55, 0.55)),
    },
    # Лондонский кэб, вроде «остина» с высокой крышей: длиннее и выше седана, шофёр сидит открыто справа, слева от него
    # площадка для багажа, над задним сиденьем сложенный кожаный верх, у стекла — флажок счётчика.
    "cab": _chassis(front=1.25, back=-1.25, nose=1.70, tail=-2.05, track=0.60)
    | {
        "body": _box_of((-2.00, 0.55), (0.42, 1.08), (-0.52, 0.52)),
        "bonnet": _box_of((0.55, 1.70), (0.58, 1.15), (-0.45, 0.45)),
        "radiator": _box_of((1.63, 1.70), (0.52, 1.22), (-0.33, 0.33)),
        "cabin": _box_of((-1.90, -0.10), (1.08, 1.95), (-0.60, 0.60)),
        "glass-left": _box_of((-1.55, -0.30), (1.20, 1.70), (-0.61, -0.60)),
        "glass-right": _box_of((-1.55, -0.30), (1.20, 1.70), (0.60, 0.61)),
        "canopy": _box_of((-0.10, 0.62), (1.85, 1.95), (-0.60, 0.60)),
        "screen": _box_of((0.55, 0.56), (1.15, 1.85), (-0.55, 0.55)),
        "platform": _box_of((-0.10, 0.50), (1.08, 1.16), (-0.60, -0.05)),
        "hood": _box_of((-2.05, -1.50), (1.70, 2.02), (-0.64, 0.64)),
        "flag": _box_of((0.40, 0.50), (1.16, 1.48), (-0.60, -0.54)),
    },
}
# Велосипед на боку: колёса плашмя, оси — на линии z = 0 в ±0,53 м; рама, седло и руль — к +z, руль торчит вверх.
BICYCLE: dict[str, Box] = {
    "wheel-back": _box_of((-0.87, -0.19), (0.0, 0.04), (-0.34, 0.34)),
    "wheel-front": _box_of((0.19, 0.87), (0.0, 0.04), (-0.34, 0.34)),
    "frame": _box_of((-0.55, 0.55), (0.02, 0.06), (-0.02, 0.58)),
    "saddle": _box_of((-0.35, -0.10), (0.02, 0.10), (0.55, 0.66)),
    "bars": _box_of((0.33, 0.43), (0.0, 0.48), (0.58, 0.68)),
    "pedal": _box_of((-0.06, 0.06), (0.0, 0.20), (-0.03, 0.08)),
}


def _turned(local: dict[str, Box], at: Flat, base: float, turn: int) -> dict[str, Box]:
    """Части, построенные перед к +x вокруг нуля на земле y = 0, — повёрнутые на turn градусов, как rotation.y на
    странице, и сдвинутые в at и на высоту base. Поворот на прямой угол оставляет коробки коробками."""
    c, s = round(math.cos(math.radians(turn))), round(math.sin(math.radians(turn)))
    out: dict[str, Box] = {}
    for name, (x0, y0, z0, x1, y1, z1) in local.items():
        xs = (x0 * c + z0 * s, x1 * c + z1 * s)
        zs = (-x0 * s + z0 * c, -x1 * s + z1 * c)
        out[name] = (min(xs) + at[0], y0 + base, min(zs) + at[1], max(xs) + at[0], y1 + base, max(zs) + at[1])
    return out


type Ground = Pavement | Kerb | Road


def ground(patch: Dry, objects: tuple[Object, ...]) -> Ground | None:
    """Земля под сухим местом: мостовая, тротуар или бордюр с его верхом, на которых целиком лежит его контур вместе с
    неровным краем; None — такой нет."""
    x0, z0, x1, z1 = _spread(patch)
    for thing in objects:
        if isinstance(thing, Pavement | Kerb | Road):
            top = 0.0 if isinstance(thing, Pavement) else thing.top
            if top == patch.top and thing.x[0] <= x0 and x1 <= thing.x[1] and thing.z[0] <= z0 and z1 <= thing.z[1]:
                return thing
    return None


def _spread(patch: Dry) -> tuple[float, float, float, float]:
    """Сухое место на земле с неровным краем: x0, z0, x1, z1."""
    xs, zs, r = [p[0] for p in patch.outline], [p[1] for p in patch.outline], patch.ragged
    return min(xs) - r, min(zs) - r, max(xs) + r, max(zs) + r


def _roof(x: float, z: float, top: float, tall: float, half: float) -> Box:
    """Четырёхскатная шапка фонаря: углами по диагоналям, шире самого фонаря; top — верх фонаря, tall — его высота."""
    reach = half * ROOF_WIDE * math.sqrt(0.5)
    return (x - reach, top - tall * ROOF_LOW, z - reach, x + reach, top + tall * ROOF_HIGH, z + reach)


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


def _room(room: Room) -> dict[str, Box]:
    """Комната из частей: пол, сплошной дом над потолком, задняя и боковые стены, стена на улицу — кусками вокруг
    окна, подоконник и перемычка снаружи, как у окна фасада, и штора у внутреннего края проёма."""
    (x0, x1), f, w = room.x, room.front, room.wall
    back, c = f - room.depth, room.ceiling
    (wx0, wx1), (sill, top) = room.window.x, room.window.y
    inner = f - w
    out: dict[str, Box] = {
        "floor": (x0, -w, back, x1, 0.0, f),
        "upper": (x0, c, back, x1, room.height, f),
        "back": (x0, 0.0, back, x1, c, back + w),
        "left": (x0, 0.0, back + w, x0 + w, c, inner),
        "right": (x1 - w, 0.0, back + w, x1, c, inner),
        "front-left": (x0, 0.0, inner, wx0, c, f),
        "front-right": (wx1, 0.0, inner, x1, c, f),
        "front-below": (wx0, 0.0, inner, wx1, sill, f),
        "front-above": (wx0, top, inner, wx1, c, f),
        "sill": (wx0 - WINDOW_FRAME, sill - WINDOW_SILL, f, wx1 + WINDOW_FRAME, sill, f + WINDOW_OUT),
        "lintel": (wx0 - WINDOW_FRAME, top, f, wx1 + WINDOW_FRAME, top + WINDOW_LINTEL, f + WINDOW_FRAME),
    }
    if room.window.blind:
        out["blind"] = (wx0, sill, inner, wx1, top, inner + BLIND)
    return out


def _table_lamp(lamp: TableLamp) -> dict[str, Box]:
    """Настольная лампа из частей: подставка на base, ножка до лампочки, лампочка и колпак над ней."""
    (x, z), y, b = lamp.at, lamp.base, lamp.bulb
    (fr, fh), sr, br = TABLE_FOOT, TABLE_STEM, TABLE_BULB
    gap, low, tall = TABLE_SHADE
    return {
        "foot": (x - fr, y, z - fr, x + fr, y + fh, z + fr),
        "stem": (x - sr, y + fh, z - sr, x + sr, b - br, z + sr),
        "bulb": (x - br, b - br, z - br, x + br, b + br, z + br),
        "shade": (x - low, b + gap, z - low, x + low, b + gap + tall, z + low),
    }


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


@dataclass(frozen=True)
class Seen:
    """Чем кончается линия взгляда: точка конца — на преграде или в цели — и преграда; None — дошла до цели."""

    end: Vec
    stop: str | None


def sight(book: Book, line: Sight, figure: tuple[float, float]) -> Seen:
    """Где обрывается линия взгляда (`docs/ARCHIVE/TZ-sightlines.md`, ФТ-3): первая часть видного в сводке предмета
    на отрезке от глаз до цели, кроме фигурок самого свидетеля и того, на кого он смотрит. Глаза и цель — на своих
    фигурках, а преграда — та, что записана в stops; иначе отказ с местом."""
    assert book.summary is not None  # линии бывают только у сводки
    things = {thing.id: thing for thing in book.visible(book.summary.state)}
    what = f"сводка: линия {line.who} → {line.whom}"
    for name, point in ((line.who, line.eye), (line.whom, line.at)):
        if not any(_inside(point, box) for box in parts(things[name], figure).values()):
            raise DetectiveError(f"{what}: точка {_point(point)} не на фигурке {name}")
    first: tuple[float, str] | None = None
    for thing in things.values():
        if thing.id in (line.who, line.whom):
            continue
        for box in parts(thing, figure).values():
            if (t := _entry(line.eye, line.at, box)) is not None and (first is None or t < first[0]):
                first = (t, thing.id)
    if first is None:
        seen = Seen(line.at, None)
    else:
        t, stop = first
        (ax, ay, az), (bx, by, bz) = line.eye, line.at
        seen = Seen((ax + (bx - ax) * t, ay + (by - ay) * t, az + (bz - az) * t), stop)
    if seen.stop != line.stops:
        actual = "проходит" if seen.stop is None else f"обрывается у {seen.stop} в {_point(seen.end)}"
        written = "проходит" if line.stops is None else f"обрывается у {line.stops}"
        raise DetectiveError(f"{what} по предметам сцены {actual}, а в scene.yaml — {written}")
    return seen


def _inside(point: Vec, box: Box) -> bool:
    return all(box[axis] <= point[axis] <= box[axis + 3] for axis in range(3))


def _entry(start: Vec, end: Vec, box: Box) -> float | None:
    """Доля отрезка от start до end, на которой он входит в коробку; None — не входит. Касание грани — не вход:
    отрезок должен пройти сквозь коробку, а не по её краю."""
    low, high = 0.0, 1.0
    for axis in range(3):
        a, b = start[axis], end[axis]
        lo, hi = box[axis], box[axis + 3]
        if a == b:
            if not lo < a < hi:
                return None
            continue
        t0, t1 = sorted(((lo - a) / (b - a), (hi - a) / (b - a)))
        low, high = max(low, t0), min(high, t1)
    return low if low < high else None


def _point(point: Vec) -> str:
    return "(" + ", ".join(f"{value:.2f}" for value in point) + ")"


def section(book: Book, figure: tuple[float, float], facing: int) -> dict[str, Any]:
    """Разрез улицы для страницы — из самой сцены (ФТ-2): сечения плоскостью частей видных предметов, кроме фигурок, —
    прямоугольники (z0, y0, z1, y1); предметы за разрезом — прямоугольники их частей целиком; фигурки — где стоят и
    какого роста; линии взгляда — от глаз до конца to и преграда stop. facing — куда смотрит камера плана вдоль x: z на
    чертеже идёт вправо при +1 и влево при −1."""
    summary = book.summary
    assert summary is not None and summary.section is not None  # иначе сцена не прошла бы проверку
    cut = summary.section
    things = {thing.id: thing for thing in book.visible(summary.state)}

    def flat(box: Box) -> list[float]:
        return [box[2], box[1], box[5], box[4]]

    cuts = [
        flat(box)
        for thing in things.values()
        if not isinstance(thing, Figure)
        for box in parts(thing, figure).values()
        if box[0] < cut.x < box[3]
    ]
    beyond = [flat(box) for name in cut.beyond for box in parts(things[name], figure).values()]
    figures = [
        {"id": thing.id, "z": thing.at[1], "base": thing.base, "height": thing.height}
        for thing in things.values()
        if isinstance(thing, Figure)
    ]
    sights = []
    for line in summary.sights:
        seen = sight(book, line, figure)
        sights.append({"who": line.who, "eye": list(line.eye), "to": list(seen.end), "stop": seen.stop})
    return {
        "frame": {"z": list(cut.z), "y": list(cut.y)},
        "facing": facing,
        "cuts": cuts,
        "beyond": beyond,
        "figures": figures,
        "sights": sights,
    }


def schema(book: Book, tones: tuple[float, ...]) -> dict[str, Any]:
    """Схема сводки для страницы — из самой сцены (ФТ-13): цепочки следов с путём, тоном и подписью из who и time,
    версия подозреваемого пунктиром, короткие подписи. tones — доли туши цепочек по их порядку в сводке. Разрез
    сводки добавляет section()."""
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
    chosen, look = book.states[state], shorts.scene
    red = shorts.red
    if is_red(look.warm, red.delta_e, "shorts.scene.warm"):
        raise DetectiveError(f"цвет огней {look.warm} — красное до слов выдаёт разгадку")
    symbols = _symbols(silhouettes)
    figure = (look.figure.width, look.figure.depth)
    objects: list[dict[str, Any]] = []
    for thing in book.visible(state):
        page = built(thing)  # страница строит предмет фасадом к +z и сама отражает тот, что на той стороне
        entry = page.model_dump(mode="json") | {"parts": {k: list(v) for k, v in _shape(page, figure).items()}}
        if thing.kind in LIGHTS:
            entry["lit"] = thing.id in chosen.lit
        if isinstance(thing, Figure):
            entry["svg"], entry["red"] = _silhouette(symbols, thing.silhouette, silhouettes.name, shorts)
            entry["depth"] = look.figure.depth
        if isinstance(thing, TableLamp):  # свет лампы — из настроек: без лампы сцена та же, что до комнат
            entry["light"] = shorts.room.lamp.model_dump(mode="json")
        if isinstance(thing, Room) and thing.window.blind:
            entry["cloth"] = shorts.room.blind
        if isinstance(thing, Dry):
            under = ground(thing, book.objects)
            assert under is not None  # иначе сцена не прошла бы проверку
            entry["tone"] = under.tone
        objects.append(entry)
    scene: dict[str, Any] = {
        "time": chosen.time,
        "snow": chosen.snow.model_dump(),
        "warm": look.warm,
        "objects": objects,
    }
    if chosen.wet:  # сухая земля — сцена та же, что до мокрой: отпечатки прежних планов не меняются
        scene["wet"] = shorts.weather.wet.model_dump(mode="json")
    if chosen.rain:  # без дождя сцена та же, что до него
        scene["rain"] = shorts.weather.rain.model_dump(mode="json")
    if chosen.pins:  # без меток сцена та же, что до них: отпечаток и отметки сверки прежних планов не меняются
        scene["pins"] = [pin.model_dump(mode="json") for pin in chosen.pins]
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
