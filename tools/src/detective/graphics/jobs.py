"""Задание отрисовщику: что и на каких кадрах рисовать. Про сценарий отрисовщик не знает.

Готовый кадр лежит под отпечатком всего, от чего зависит: самого плана, картинок, модулей страницы, настроек кадра
(ФТ-3). Поэтому правка одного плана остальных не трогает.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

from detective.config import GraphicsConfig, ShortsConfig
from detective.errors import DetectiveError
from detective.files import digest, fingerprint
from detective.graphics.episode import SceneTime
from detective.graphics.gallery import Gallery
from detective.graphics.plans import Plan, ScenePlans, facing, spoken, summary_circles
from detective.graphics.scenery import Assembled, Figure, aim, schema, section
from detective.graphics.storyboard import (
    DAY_MIN,
    Document,
    Hours,
    HoursBook,
    House,
    HouseBook,
    Inventory,
    Picture,
    Scene,
    Sheet,
    SheetBook,
    Storyboard,
    Title,
    minutes,
)
from detective.graphics.video import encoding

PAGE = Path("tools/graphics/page")
EVIDENCE = PAGE / "evidence/items"  # улики: модуль и запись о виде на каждую
KINDS = PAGE / "scenery/kinds"  # библиотека предметов сцены: модуль на вид предмета
FONTS = Path("tools/graphics/node_modules/@fontsource")  # шрифты страницы: файл называет код, а не импорт
THREE = Path("tools/graphics/node_modules/three/package.json")  # three.js, которым страница рисует сцену загадки
KEY_CHARS = 16  # столько знаков отпечатка в имени папки
FRAME_DIGITS = 5
CLIP = "clip-"  # ролик плана в папке его кадров: clip-<отпечаток сжатия>.mp4
BETWEEN = 3  # контрольный кадр — через треть пути между сверяемыми: посередине плавный ход не отличить от ровного
MOMENTARY = ("flash",)  # событие, после которого кадр возвращается к прежнему
LOCAL = re.compile(r"""['"](\.{1,2}/[^'"]+)['"]""")  # файл рядом: импорт модуля или картинка страницы
CARD_HEADING = "иллюстрация"  # карточка в черновике бывает только вместо иллюстрации


@dataclass(frozen=True)
class Still:
    """Неподвижный кадр плана: виден с кадра since, нарисован в кадре frame — оба от начала плана."""

    since: int
    frame: int
    file: Path


@dataclass(frozen=True)
class Drawing:
    """Что рисовать на плане."""

    plan: Plan
    view: dict[str, Any]
    missing: tuple[str, ...]  # картинки, которых ещё нет
    stills: tuple[Still, ...]  # что показывает черновик
    last: Path  # последний кадр: черновик его не показывает, но по нему план сверяют
    probes: tuple[Still, ...]  # контрольные кадры между ними: их не смотрят, они выдают другое движение
    clip: Path  # ролик плана для чистовика
    sight: str  # отпечаток всего, из чего план нарисован, без времени: у планов загадки время входит

    @property
    def checked(self) -> dict[Path, int]:
        """Кадры, по которым план сверяют."""
        return {still.file: still.frame for still in self.stills} | {self.last: self.plan.length - 1}

    @property
    def files(self) -> dict[Path, int]:
        """Все кадры, которые нужно нарисовать."""
        return self.checked | {probe.file: probe.frame for probe in self.probes}

    @property
    def complete(self) -> bool:
        """Нарисовано то, что задумано: картинки есть, карточек вместо них нет."""
        return not self.missing


class Artist:
    """Переводит планы в задания."""

    def __init__(
        self,
        root: Path,
        out: Path,
        board: Storyboard,
        config: GraphicsConfig,
        scenes: Callable[[str, str], tuple[Path, Assembled]] | None = None,
        *,
        tick_s: float,
        shorts: ShortsConfig | None = None,
    ) -> None:
        """scenes — сборщик картинки загадки: имя и состояние сцены → собранный файл и его содержимое; зовётся только
        для нужных. tick_s — шаг часов: стрелка прыгает на тике, который слышно (sound.clock_period_s). shorts —
        настройки загадки; у дела их нет."""
        self._root = root
        self._tick = round(tick_s * config.frame.fps)
        effects, fps = config.effects, config.frame.fps  # черта: за сколько кадров проведена и за сколько бледнеет
        self._underline = {"draw": round(effects.underline_s * fps), "fade": round(effects.underline_fade_s * fps)}
        self._out = out
        self._board = board
        self._config = config
        self._scenes = scenes
        self._shorts = shorts
        self._digests: dict[Path, str] = {}
        # Папку кадров определяет то, что на экране; ролик в ней — ещё и то, как он сжат.
        self._encoding = fingerprint([encoding(config), config.film.quality])[:KEY_CHARS]

    def drawings(self, scene: ScenePlans) -> list[Drawing]:
        return [self._drawing(plan, scene.time) for plan in scene.plans]

    def folder(self, scene: int) -> Path:
        """Где лежат готовые кадры сцены."""
        return self._out / "film" / f"scene-{scene:02d}"

    def job(self, drawings: list[Drawing]) -> dict[str, Any]:
        """Задание черновика: неподвижные кадры. Готовые кадры отрисовщик пропустит сам."""
        shots = []
        for drawing in drawings:
            files = [{"frame": frame, "file": self._path(file)} for file, frame in drawing.files.items()]
            shots.append({"label": drawing.plan.label, "view": drawing.view, "stills": files, "clip": None})
        return {"frame": self._config.frame.model_dump(), "encode": [], "shots": shots}

    def clips(self, drawings: list[Drawing]) -> dict[str, Any]:
        """Задание чистовика: ролик каждого плана. Готовые ролики отрисовщик пропустит сам."""
        shots = [
            {"label": drawing.plan.label, "view": drawing.view, "stills": [], "clip": self._path(drawing.clip)}
            for drawing in drawings
        ]
        frame = self._config.frame.model_dump() | {"quality": self._config.film.quality}
        return {"frame": frame, "encode": encoding(self._config), "shots": shots}

    def _drawing(self, plan: Plan, time: SceneTime) -> Drawing:
        digests: list[str] = []
        missing: list[str] = []
        view = self._view(plan, time, digests, missing)
        page = self._root / PAGE
        modules = parts(page / "index.html") | parts(page / "page.js") | parts(page / "views" / f"{view['kind']}.js")
        for name in evidence(view):  # только свои улики: новая не задевает планов, где её нет
            modules |= parts(self._root / EVIDENCE / f"{name}.js")
        if isinstance(show := plan.shot.show, Scene):
            modules |= {file for kind in self._built(show).kinds for file in parts(self._root / KINDS / f"{kind}.js")}
        made_of = {
            "frame": self._config.frame.model_dump(),
            "pictures": digests,
            "modules": [[self._path(file), self._digest(file)] for file in sorted(modules)],
            "fonts": versions(self._root / FONTS),
        }
        if isinstance(show, Scene):
            made_of["three"] = self._three()
        seen = made_of | {
            "view": view,
            "events": [event.cue.settled for event in plan.events],  # и на каких словах
            "pace": self._pace(plan),
        }
        if isinstance(show, Scene):
            seen |= self._scene_sight(plan)
        sight = fingerprint(seen)
        view |= {
            "length": plan.length,
            "events": [
                {"kind": kind, "value": value, "start": event.start, "end": event.end}
                | ({"tick": self._tick} if kind == "clock" else {})
                | (self._underline if kind == "underline" else {})
                for event in plan.events
                for kind, value in [event.cue.action]
            ],
        }
        folder = self.folder(plan.scene) / fingerprint(made_of | {"view": view})[:KEY_CHARS]

        def file(frame: int) -> Path:
            return folder / f"{frame:0{FRAME_DIGITS}d}.jpg"

        stills = tuple(Still(since, frame, file(frame)) for since, frame in self._changes(plan, view))
        last = plan.length - 1
        probes = tuple(Still(frame, frame, file(frame)) for frame in between([*(s.frame for s in stills), last]))
        clip = folder / f"{CLIP}{self._encoding}.mp4"
        return Drawing(plan, view, tuple(missing), stills, file(last), probes, clip, sight)

    def _pace(self, plan: Plan) -> dict[str, float]:
        """Сколько по настройкам длятся события плана. От слов это не зависит, поэтому переозвучка отметки не снимает, а
        другая длина обводки или вспышки — снимает."""
        effects = self._config.effects.model_dump()
        kinds: set[str] = {event.cue.action[0] for event in plan.events}
        pace = {kind: effects[name] for kind in kinds if (name := f"{kind}_s") in effects}
        fade = {"underline_fade": effects["underline_fade_s"]} if "underline" in kinds else {}
        return pace | fade | ({"clock": self._tick} if "clock" in kinds else {})

    def _view(self, plan: Plan, time: SceneTime, pictures: list[str], missing: list[str]) -> dict[str, Any]:
        """Что нарисовать; pictures пополняется отпечатками картинок, что есть, missing — именами тех, которых нет."""
        show = plan.shot.show
        match show:
            case Picture():
                file = self._picture(show.picture, pictures, missing)
                if file is None:
                    return self._card(plan, self._board.pictures[show.picture].about)
                return {
                    "kind": "picture",
                    "image": file,
                    "faces": self._faces(show.picture),
                    "zoom": list(show.zoom),
                    "focus": list(show.focus),
                    "weather": show.weather,
                    "dim": show.dim,
                }
            case Scene():
                return self._scene(show, plan, time, pictures)
            case Inventory():
                written = [*show.written, *(e.cue.write for e in plan.events if e.cue.write is not None)]
                return {
                    "kind": "inventory",
                    "lines": [self._line(number, pictures, missing) for number in written],
                    "written": len(show.written),
                    "full": show.full,
                    "reveal": round(self._config.effects.reveal_s * self._config.frame.fps),
                    "smallest": self._config.text.min_px,
                }
            case Sheet():
                assert self._board.sheet is not None  # иначе раскадровка не прошла бы проверку
                return self._sheet(show, plan, self._board.sheet, pictures, missing)
            case Document():
                entry = self._board.documents[show.document]
                return {
                    "kind": "document",
                    "paper": entry.paper,
                    "hand": entry.hand,
                    "heading": entry.heading,
                    "rows": [row.model_dump() for row in entry.rows],
                    "close": show.close,
                    "smallest": self._config.text.min_px,
                }
            case Title():
                return {
                    "kind": "title",
                    "title": show.title,
                    "above": show.above,
                    "below": show.below,
                    "smallest": self._config.text.min_px,
                }
            case House():
                assert self._board.house is not None  # иначе раскадровка не прошла бы проверку
                return self._house(show, plan, self._board.house, pictures, missing)
            case Hours():
                assert self._board.hours is not None
                return self._hours(self._board.hours)

    def _scene(self, show: Scene, plan: Plan, time: SceneTime, pictures: list[str]) -> dict[str, Any]:
        """Картинка загадки: собранная сцена, камера плана, панель комикса, надпись рубрики."""
        assert self._shorts is not None and self._scenes is not None  # вид scene бывает только у загадки
        file, made = self._scenes(show.picture, self._state(show))
        pictures.append(made.digest)
        camera = show.camera
        view = {
            "kind": "scene",
            "scene": self._path(file),
            "camera": {
                "from": camera.start.model_dump(mode="json"),
                "to": None if camera.to is None else camera.to.model_dump(mode="json"),
                "settle": plan.settle,
            },
            "near": self._shorts.camera.clear_m / 2,  # ближе допуска камера не подходит: ничего не срежется
            "look": self._look(show, plan, time),
        }
        if show.caption is not None:
            view |= {"caption": show.caption, "smallest": self._config.text.min_px}
        if any(event.cue.timer is not None for event in plan.events):
            view["stopwatch"] = self._shorts.stopwatch.model_dump(mode="json")
        circled = {event.cue.circle for event in plan.events if event.cue.circle is not None}
        if plan.summary is not None:
            view["summary"] = self._summary(plan)
            circled |= set(summary_circles(self._board))
        if circled:
            assert self._board.scene is not None  # иначе раскадровка не прошла бы проверку
            book, figure = self._board.scene, self._shorts.scene.figure
            size = (figure.width, figure.depth)
            aimed = {name: aim(book, name, size, self._shorts.circle) for name in sorted(circled)}
            view["targets"] = {
                name: {"points": [list(point) for point in target.points], "own": list(target.own)}
                for name, target in aimed.items()
            }
            view["circle"] = self._shorts.circle.model_dump(mode="json", include={"pad", "min_px", "hidden", "depth_m"})
        assert self._board.scene is not None  # вид scene бывает только у загадки со сценой
        if self._board.scene.states[self._state(show)].pins:  # сами метки — в собранной сцене, здесь их вид
            view["pins"] = self._shorts.pins.model_dump(mode="json") | {
                "ink": self._shorts.comic.ink,
                "paper": self._shorts.comic.paper,
            }
        view["zones"] = self._shorts.zones.model_dump(mode="json")
        return view

    def _summary(self, plan: Plan) -> dict[str, Any]:
        """Сводка: схема из сцены, обводки улик ответа на кадрах сводки плана, вид подписей и линий; у разреза — ещё
        сам разрез с той стороны, куда смотрит камера, кадры линий взгляда и их вид
        (`docs/ARCHIVE/TZ-sightlines.md`)."""
        assert self._shorts is not None and self._board.scene is not None and plan.summary is not None
        summary = self._shorts.summary
        comic = self._shorts.comic
        book = self._board.scene
        start, end = plan.summary
        circles = summary_circles(self._board)
        cut: dict[str, Any] = {}
        if book.summary is not None and book.summary.section is not None:  # без разреза задание прежнее
            show = plan.shot.show
            assert isinstance(show, Scene)
            side = facing(show.camera)
            assert side is not None  # иначе раскадровка не прошла бы проверку
            figure = (self._shorts.scene.figure.width, self._shorts.scene.figure.depth)
            made = section(book, figure, side)
            for line, (begin, until) in zip(made["sights"], plan.sights, strict=True):
                line |= {"start": begin, "end": until}
            cut = {
                "section": made,
                "sight_px": summary.sight_px,
                "stop_px": summary.stop_px,
                "grey": comic.grey,
            }
        look = {
            "circles": [{"kind": "circle", "value": name, "start": start, "end": end} for name in circles],
            "text_px": summary.text_px,
            "label_px": summary.label_px,
            "trail_px": summary.trail_px,
            "line_px": summary.line_px,
            "dash_px": list(summary.dash_px),
            "ink": comic.ink,
            "paper": comic.paper,
        }
        return schema(book, summary.tones) | cut | look

    def _look(self, show: Scene, plan: Plan, time: SceneTime) -> dict[str, Any]:
        """Вид картинки загадки — панель комикса: контур, пятна и слова под планом."""
        assert self._shorts is not None and self._board.scene is not None
        visible = self._board.scene.visible(self._state(show))
        # В сводке фигурки мелки, а место над ними — схеме: все слова идут подписями внизу.
        speakers = {
            thing.role: thing.id
            for thing in visible
            if isinstance(thing, Figure) and thing.role is not None and plan.summary is None
        }
        lines = [
            {"role": role, "text": text, "start": start, "speaker": speakers.get(role)}
            for role, text, start in spoken(time, plan, self._config.frame.fps)
        ]
        comic = self._shorts.comic.model_dump(mode="json")
        return {**comic, "smallest": self._config.text.min_px, "lines": lines}

    def _built(self, show: Scene) -> Assembled:
        assert self._scenes is not None
        return self._scenes(show.picture, self._state(show))[1]

    def _state(self, show: Scene) -> str:
        state = self._board.pictures[show.picture].state
        assert state is not None  # иначе раскадровка не прошла бы проверку
        return state

    def _scene_sight(self, plan: Plan) -> dict[str, Any]:
        """Что ещё меняет кадры плана загадки (ФТ-16): огни и силуэты и время — длина плана и кадры событий: от них
        зависит ход камеры."""
        assert self._shorts is not None
        return {
            "scene": self._shorts.scene.model_dump(mode="json"),  # огни и силуэты
            "length": plan.length,
            "frames": [[event.start, event.end] for event in plan.events],
        }

    def _three(self) -> str:
        """Версия three.js: другая версия рисует иначе."""
        file = self._root / THREE
        if not file.is_file():
            raise DetectiveError(f"нет three.js ({file}): npm ci в tools/graphics")
        version: str = json.loads(file.read_text(encoding="utf-8"))["version"]
        return version

    def _changes(self, plan: Plan, view: dict[str, Any]) -> Iterator[tuple[int, int]]:
        """Кадры черновика. У загадки ещё ход камеры — кадром через draft_move_s, при 0 — каждым кадром, — каждая
        цифра секундомера и последний кадр плана на его последние draft_last_s: по нему план сверяют (ФТ-10)."""
        seen = dict(changes(plan))
        shorts, fps = self._shorts, self._config.frame.fps
        if shorts is None:
            yield from seen.items()
            return
        if isinstance(plan.shot.show, Scene) and plan.shot.show.camera.to is not None:
            step = max(1, round(shorts.draft_move_s * fps))
            for frame in [*range(step, plan.settle, step), plan.settle]:
                seen.setdefault(frame, frame)
        for event in plan.events:  # каждая цифра секундомера, а не законченный отсчёт, как у прочих событий
            if event.cue.timer is not None:  # цифра — оставшиеся целые секунды: меняется за целое число секунд до конца
                seen |= {frame: frame for frame in (event.start, *range(event.end - fps, event.start, -fps))}
                if event.end < plan.length:  # и кадр, где секундомера уже нет: «1» не стоит дольше отсчёта
                    seen.setdefault(event.end, event.end)
            if event.cue.circle is not None:  # первый красный кадр и готовая обводка
                seen[event.start] = event.start
                if event.end < plan.length:
                    seen.setdefault(event.end, event.end)
            if event.cue.paper is not None:  # бумага начинается и готова
                seen.setdefault(event.start, event.start)
                seen.setdefault(min(event.end, plan.length - 1), min(event.end, plan.length - 1))
        for begin, until in plan.sights:  # линия взгляда начинает расти и готова
            seen.setdefault(begin, begin)
            seen.setdefault(min(until, plan.length - 1), min(until, plan.length - 1))
        if plan.summary is not None:  # обводки сводки: первый красный кадр и готовые
            seen.setdefault(plan.summary[0], plan.summary[0])
            seen.setdefault(min(plan.summary[1], plan.length - 1), min(plan.summary[1], plan.length - 1))
        if view["kind"] == "scene":
            for line in view["look"]["lines"]:  # подпись или пузырь появляются с первым словом
                seen.setdefault(line["start"], line["start"])
        tail = max(plan.length - round(shorts.draft_last_s * fps), max(seen) + 1)
        if tail < plan.length:
            seen[tail] = plan.length - 1
        yield from sorted(seen.items())

    def _sheet(
        self, show: Sheet, plan: Plan, book: SheetBook, pictures: list[str], missing: list[str]
    ) -> dict[str, Any]:
        """Лист Киры: всё, что на нём бывает за план. Место каждой вещи задаёт её номер среди всех вещей дела, поэтому
        от плана к плану вещь лежит там же."""
        cues = [event.cue for event in plan.events]
        pinned = [cue.pin for cue in cues if cue.pin is not None]
        turned = {*show.turned, *(cue.turn for cue in cues if cue.turn is not None)}
        written = {*show.lines, *(cue.write for cue in cues if cue.write is not None)}
        noted = [*show.notes, *(cue.note for cue in cues if cue.note is not None)]
        ring = [name for name in book.cards if name != book.centre]
        numbers, notes, tags = sorted(self._board.inventory), list(book.notes), list(book.nicknames)

        def card(name: str) -> dict[str, Any]:
            return self._person(book, name, -1 if name == book.centre else ring.index(name), pictures, missing)

        def nickname(name: str) -> dict[str, Any]:
            entry = book.nicknames[name]
            face = card(entry.card) if name in turned else None
            return {"name": name, "slot": tags.index(name), "title": entry.name, "sum": entry.sum, "card": face}

        return {
            "kind": "sheet",
            "slots": {"ring": len(ring), "rows": len(numbers) + len(notes), "tags": len(tags)},
            "cards": [card(name) for name in [*show.cards, *(n for n in pinned if n in book.cards)]],
            "nicknames": [nickname(name) for name in [*show.nicknames, *(n for n in pinned if n in book.nicknames)]],
            "lines": [
                {"name": f"line {n}", "row": numbers.index(n), "text": f"{n}. {self._board.inventory[n].text}"}
                for n in sorted(written)
            ],
            "notes": [{"name": n, "row": len(numbers) + notes.index(n), "text": book.notes[n]} for n in noted],
            "turned": list(show.turned),
            "threads": list(show.threads),
            "close": show.close,
            "smallest": self._config.text.min_px,
        }

    def _person(self, book: SheetBook, name: str, slot: int, pictures: list[str], missing: list[str]) -> dict[str, Any]:
        """Карточка человека из sheet.yaml на месте slot."""
        entry = book.cards[name]
        file = self._picture(entry.picture, pictures, missing)
        return {
            "name": name,
            "slot": slot,
            "title": entry.name,
            "image": file,
            "faces": self._faces(entry.picture),
            "crop": None if entry.crop is None else list(entry.crop),
            "missing": None if file is not None else self._board.pictures[entry.picture].about,
        }

    def _house(
        self, show: House, plan: Plan, house: HouseBook, pictures: list[str], missing: list[str]
    ) -> dict[str, Any]:
        """План дома: весь чертёж, точки плана с местами, по которым они ходят, и карточки сбоку. Место карточки — её
        номер в sheet.yaml, поэтому от плана к плану она лежит там же."""
        cues = [event.cue for event in plan.events]
        routes = {cue.walk: house.routes[cue.walk] for cue in cues if cue.walk is not None}
        moving = {*show.dots, *(route.who for route in routes.values())}
        spots = {*show.dots.values(), *(spot for route in routes.values() for spot in route.through)}
        book = self._board.sheet
        laid = [*show.cards, *(cue.pin for cue in cues if cue.pin is not None)]
        names = [] if book is None else list(book.cards)
        return {
            "kind": "house",
            "floors": [{"name": name, "title": floor.title} for name, floor in house.floors.items()],
            "rooms": [room.model_dump(mode="json") for room in house.rooms],
            "doors": [door.model_dump(mode="json") for door in house.doors],
            "stairs": [stairs.model_dump(mode="json") for stairs in house.stairs],
            "labels": [label.model_dump(mode="json") for label in house.labels],
            "things": [{"name": name} | thing.model_dump(mode="json") for name, thing in house.things.items()],
            "places": {name: house.places[name].model_dump(mode="json") for name in sorted(spots)},
            "dots": [
                {"name": name, "label": label, "at": show.dots.get(name)}
                for name, label in house.people.items()
                if name in moving
            ],
            "routes": {name: route.model_dump(mode="json") for name, route in routes.items()},
            "slots": len(names),
            "cards": [self._person(book, name, names.index(name), pictures, missing) for name in laid if book],
            "smallest": self._config.text.min_px,
        }

    def _hours(self, hours: HoursBook) -> dict[str, Any]:
        """Хронология: минуты от начала шкалы и подписи времени так, как их пишут: «9.30»."""
        start = minutes(hours.start)

        def span(clocks: tuple[str, str]) -> dict[str, Any]:
            begin, until = clocks
            return {
                "from": hours.at(begin),
                "to": hours.at(until),
                "text": f"{told(begin)}–{told(until)}",
            }

        return {
            "kind": "hours",
            "hand": hours.hand,
            "heading": hours.heading,
            "minutes": hours.length,
            "ticks": [
                {"at": at, "text": told(f"{(start + at) % DAY_MIN // 60:02d}:{(start + at) % 60:02d}")}
                for at in range(0, hours.length + 1, hours.tick_min)
            ],
            "window": None if hours.window is None else span(hours.window),
            "rows": [
                {"name": name, "title": row.name, "out": [span(out) for out in row.out]}
                for name, row in hours.rows.items()
            ],
            "smallest": self._config.text.min_px,
        }

    def _line(self, number: int, pictures: list[str], missing: list[str]) -> dict[str, Any]:
        line = self._board.inventory[number]
        file = None if line.picture is None else self._picture(line.picture, pictures, missing)
        return {
            "number": number,
            "text": line.text,
            "evidence": line.evidence,
            "image": file,
            "faces": [] if line.picture is None else self._faces(line.picture),
            "crop": None if line.crop is None else list(line.crop),
            "missing": self._board.pictures[line.picture].about if line.picture is not None and file is None else None,
        }

    def _card(self, plan: Plan, about: str) -> dict[str, Any]:
        """Карточка вместо того, чего ещё нет."""
        shot = plan.shot
        return {
            "kind": "card",
            "heading": CARD_HEADING,
            "about": about,
            "must": list(shot.must),
            "never": list(shot.never),
        }

    def _picture(self, name: str, pictures: list[str], missing: list[str]) -> str | None:
        """Выбранный дубль иллюстрации."""
        take = self._board.pictures[name].take
        file = None if take is None else Gallery(self._out, name, self._config).file(take)
        if file is None or not file.is_file():
            missing.append(name)
            return None
        pictures.append(self._digest(file))
        return self._path(file)

    def _faces(self, name: str) -> list[dict[str, Any]]:
        faces = self._board.pictures[name].faces
        return [] if faces is None or faces == "none" else [face.model_dump(mode="json") for face in faces]

    def _digest(self, file: Path) -> str:
        if file not in self._digests:
            self._digests[file] = digest(file)
        return self._digests[file]

    def _path(self, file: Path) -> str:
        """Путь от корня проекта: так файл зовут и отрисовщик, и страница."""
        return file.relative_to(self._root).as_posix()


def told(clock: str) -> str:
    """Время так, как его пишут от руки: «21:30» — «9.30», «22:00» — «10.00»."""
    hours, mins = clock.split(":")
    return f"{(int(hours) - 1) % 12 + 1}.{mins}"


def changes(plan: Plan) -> Iterator[tuple[int, int]]:
    """Кадры черновика: с какого кадра виден и какой рисовать. Событие видно сразу уже законченным, но не позже начала
    следующего, а вспышка — посередине, и после неё кадр возвращается."""
    seen = {0: 0}
    starts = sorted({event.start for event in plan.events})
    for event in plan.events:
        later = [start - 1 for start in starts if start > event.start]
        last = min(event.end, plan.length - 1, *later[:1])
        if event.cue.action[0] in MOMENTARY:
            seen[event.start] = (event.start + last) // 2
            if last > event.start:
                seen[last] = last
        else:
            seen[event.start] = last
    yield from sorted(seen.items())


def between(frames: list[int]) -> Iterator[int]:
    """Контрольные кадры: по одному между соседними сверяемыми, где есть место."""
    for before, after in pairwise(sorted(set(frames))):
        if (frame := before + (after - before) // BETWEEN) > before:
            yield frame


def evidence(view: dict[str, Any]) -> list[str]:
    """Улики, которые план рисует кодом: та, что во весь кадр, или те, что рядом со строками описи."""
    if view["kind"] != "inventory":
        return []
    drawn = [line["evidence"] for line in view["lines"]] if view["full"] is None else [view["full"]]
    return sorted({name for name in drawn if name is not None})


def versions(fonts: Path) -> list[list[str]]:
    """Версии пакетов шрифтов: другая версия рисует надписи иначе."""
    packages = sorted(fonts.glob("*/package.json"))
    return [[file.parent.name, json.loads(file.read_text(encoding="utf-8"))["version"]] for file in packages]


def parts(entry: Path) -> set[Path]:
    """Модуль страницы и всё, что он за собой тянет."""
    found: set[Path] = set()
    ahead = [entry]
    while ahead:
        file = ahead.pop()
        if file in found or not file.is_file():
            continue
        found.add(file)
        if file.suffix == ".js":
            ahead += [(file.parent / match[1]).resolve() for match in LOCAL.finditer(file.read_text(encoding="utf-8"))]
    return found
