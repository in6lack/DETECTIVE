"""Планы во времени: раскадровка и время серии — в кадры (ФТ-1, ФТ-2).

Границы планов округляются до кадра от начала серии, поэтому ошибка не копится; события внутри плана считаются от его
начала, поэтому сдвиг сцены их не меняет.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise

from detective.config import GraphicsConfig, ShortsConfig
from detective.errors import DetectiveError
from detective.graphics.episode import Episode, LineEvent, Place, PlaceError, SceneTime, Span, find, stamp
from detective.graphics.move import Camera, collide
from detective.graphics.scenery import boxes, sight, unseen
from detective.graphics.storyboard import (
    GROUPS,
    LINE,
    WHILE_SOUNDING,
    WINDOW,
    ActionKind,
    Cue,
    Document,
    Hours,
    House,
    Inventory,
    Picture,
    Scene,
    Sheet,
    SheetBook,
    Shot,
    Storyboard,
)
from detective.sound.score import Timer

ALLOWED: dict[str, tuple[ActionKind, ...]] = {
    "picture": ("flash", "fade"),
    "scene": ("timer", "circle", "paper"),
    "inventory": ("write", "circle", "tick"),
    "sheet": ("pin", "write", "note", "thread", "snap", "turn", "circle", "clock"),
    "document": ("circle", "tick", "note", "underline"),
    "house": ("pin", "walk", "circle"),
    "hours": ("circle",),
}
RED: tuple[ActionKind, ...] = ("circle", "thread", "snap", "underline")  # что рисуется красным (ФТ-8)
FRAME_EPSILON = 1e-6  # доля кадра: сбой округления, а не опоздание
HALF_FRAME = 0.5  # расхождение меньше полукадра на экране не видно: кадр тот же


@dataclass(frozen=True)
class Event:
    """Событие плана; start и end — кадры от его начала."""

    cue: Cue
    start: int
    end: int

    @property
    def red(self) -> bool:
        return self.cue.action[0] in RED


@dataclass(frozen=True)
class Plan:
    """План на своём месте в серии; start и length — в кадрах."""

    scene: int
    number: int  # в сцене, с единицы
    shot: Shot
    start: int
    length: int
    events: tuple[Event, ...]
    settle: int = 0  # кадр от начала плана, на котором камера сцены кончает ход
    # сводка: кадры, когда она обводит улики ответа (обводить нечего — пусто, после линий взгляда); None — не сводка
    summary: tuple[int, int] | None = None
    sights: tuple[tuple[int, int], ...] = ()  # разрез сводки: кадры, когда растёт каждая линия взгляда, по очереди

    @property
    def paper(self) -> Event | None:
        """Событие бумаги сводки или None."""
        return next((event for event in self.events if event.cue.paper is not None), None)

    @property
    def label(self) -> str:
        return f"{self.scene}.{self.number}"


@dataclass(frozen=True)
class ScenePlans:
    time: SceneTime
    start: int  # кадры от начала серии
    length: int
    plans: tuple[Plan, ...]


def heard(scene: ScenePlans, plan: Plan, fps: int) -> str:
    """Слова, которые звучат под планом."""
    return " ".join(text for _, text, _ in spoken(scene.time, plan, fps))


def spoken(time: SceneTime, plan: Plan, fps: int) -> list[tuple[str, str, int]]:
    """Реплики под планом по порядку: роль, слова, которые звучат под ним, и кадр первого из них от начала плана."""
    # Граница плана — кадр, ближайший к слову: он бывает и на полкадра позже начала слова.
    begin = (plan.start - 0.5) / fps
    end = begin + plan.length / fps
    out = []
    for event in time.events:
        if isinstance(event, LineEvent) and (words := [w for w in event.words if begin <= w.start_s < end]):
            first = max(0, round(words[0].start_s * fps) - plan.start)
            out.append((event.role, " ".join(word.text for word in words), first))
    return out


def longest_still(scene: ScenePlans) -> tuple[int, int]:
    """Самый долгий кадр без перемен (КУ-3): сколько кадров и с какого. Перемена — начало плана и всё время события:
    пока точка идёт или строка пишется, кадр меняется."""
    changes = sorted(
        [(plan.start, plan.start) for plan in scene.plans]
        + [(plan.start + event.start, plan.start + event.end) for plan in scene.plans for event in plan.events]
        + [(plan.start + plan.summary[0], plan.start + plan.summary[1]) for plan in scene.plans if plan.summary]
        + [(plan.start + begin, plan.start + end) for plan in scene.plans for begin, end in plan.sights]
        + [(scene.start + scene.length, scene.start + scene.length)]
    )
    longest, at, still_from = 0, scene.start, scene.start
    for begin, until in changes:
        if begin - still_from > longest:
            longest, at = begin - still_from, still_from
        still_from = max(still_from, until)
    return longest, at


def summary_circles(board: Storyboard) -> tuple[str, ...]:
    """Что обводит сводка загадки: всё, что обводил ответ во всех её сценах, по порядку и без повторов (US-4.2)."""
    shots = (shot for _, scene in sorted(board.boards.items()) for shot in scene)
    return tuple(dict.fromkeys(cue.circle for shot in shots for cue in shot.cues if cue.circle))


def place(
    episode: Episode,
    board: Storyboard,
    config: GraphicsConfig,
    shorts: ShortsConfig | None = None,
    countdown: Timer | None = None,
) -> list[ScenePlans]:
    """Планы сцен раскадровки. Всё, что в ней не так, — одним отказом. shorts — настройки загадки: по ним
    проверяется камера сцены; countdown — её таймер: на первой ремарке ставят секундомер, ровно одним событием, а
    звук от неё до конца второй длится ровно shorts.timer_s."""
    scenes = {scene.number: scene for scene in episode.scenes}
    timer = None if countdown is None else countdown.start
    problems: list[str] = _counted(episode, countdown, shorts, config.frame.fps)
    out: list[ScenePlans] = []
    for number, shots in sorted(board.boards.items()):
        placing = _Placing(scenes[number], shots, episode.end_of(scenes[number]), board, config, shorts, timer)
        placed = placing.plans()
        out.append(placed)
        problems += placing.problems
        shown = sum(event.cue.timer is not None for plan in placed.plans for event in plan.events)
        here = timer is not None and any(e.kind == "remark" and e.text == timer for e in scenes[number].events)
        if here and shown != 1:
            problems.append(f"сцена {number}: таймер загадки показывают ровно одним событием timer, а их {shown}")
    problems += _summary_last(out, board, max(scenes))
    if problems:
        raise DetectiveError("раскадровка не сходится:\n  " + "\n  ".join(problems))
    return out


def _counted(episode: Episode, countdown: Timer | None, shorts: ShortsConfig | None, fps: int) -> list[str]:
    """Таймер в звуке — от начала первой ремарки до конца второй — длится shorts.timer_s с точностью до кадра: иначе
    секундомер и часы разойдутся с голосом (ФТ-4)."""
    if countdown is None or shorts is None:
        return []
    remarks = {e.text: e for scene in episode.scenes for e in scene.events if e.kind == "remark"}
    first, last = remarks.get(countdown.start), remarks.get(countdown.end)
    if first is None or last is None:
        return []  # ремарки таймера в сценарии проверяет voice; без них звук не собран
    counted = last.end_s - first.start_s
    if abs(counted - shorts.timer_s) * fps > HALF_FRAME:
        return [
            f"таймер в timeline.json длится {counted:.3f} с, а shorts.timer_s — {shorts.timer_s:g} с: сначала voice"
        ]
    return []


class _Placing:
    """Расстановка планов одной сцены."""

    def __init__(
        self,
        scene: SceneTime,
        shots: tuple[Shot, ...],
        end_s: float,
        board: Storyboard,
        config: GraphicsConfig,
        shorts: ShortsConfig | None,
        timer: str | None,
    ) -> None:
        self.problems: list[str] = []
        self._timer = timer
        self._scene = scene
        self._shots = shots
        self._end_s = end_s
        self._board = board
        self._config = config
        self._shorts = shorts

    def plans(self) -> ScenePlans:
        self._check_names()
        starts = [self._start(i, shot) for i, shot in enumerate(self._shots)]
        first, last = self._frame(self._scene.start_s), self._frame(self._end_s)
        plans = []
        for i, (start_s, end_s) in enumerate(pairwise([*starts, self._end_s])):
            shot = self._shots[i]
            for problem in _references(shot, self._board):
                self._problem(i, problem)
            # Место соседа не нашлось — об этом уже сказано, а длины плана не узнать.
            if start_s is None or end_s is None or not self._long_enough(i, start_s, end_s):
                continue
            start = self._frame(start_s)
            length = self._frame(end_s) - start
            events = tuple(self._events(i, shot, start_s, length))
            settle = self._settle(i, shot, start_s, length)
            if settle is None:
                continue
            before = len(self.problems)
            summary, sights = self._summary(i, events, settle, length)
            if len(self.problems) > before:
                continue
            plans.append(Plan(self._scene.number, i + 1, shot, start, length, events, settle, summary, sights))
        return ScenePlans(self._scene, first, last - first, tuple(plans))

    def _check_names(self) -> None:
        seen: set[str] = set()
        for i, shot in enumerate(self._shots):
            if shot.name in seen:
                self._problem(i, "такое имя в сцене уже есть")
            seen.add(shot.name)

    def _start(self, i: int, shot: Shot) -> float | None:
        if shot.at.start != (i == 0):
            self._problem(i, "с начала сцены (start) идёт первый план, и только он")
            return None
        span = self._find(i, shot.at)
        return None if span is None else span.start_s

    def _long_enough(self, i: int, start_s: float, end_s: float) -> bool:
        shortest = self._config.shots.min_s
        if end_s < start_s:
            self._problem(i, f"начинается на {stamp(start_s)} — позже, чем следующий за ним на {stamp(end_s)}")
            return False
        # План длится целое число кадров: ровно min_s — не короче, чем бы ни кончилось вычитание секунд.
        if self._frame(end_s) - self._frame(start_s) < self._frame(shortest):
            self._problem(i, f"длится {end_s - start_s:.1f} с — короче {shortest:g} с зритель не успеет увидеть")
            return False
        return True

    def _events(self, i: int, shot: Shot, start_s: float, length: int) -> Iterator[Event]:
        before = 0
        walking: dict[str, int] = {}  # до какого кадра точка ещё идёт
        for cue in shot.cues:
            if cue.at.start:
                self._problem(i, "событие привязывают к словам или ремарке, а не к началу сцены")
                continue
            if cue.timer is not None and not self._on_timer(cue.at):
                self._problem(i, f"секундомер ставят ровно на начало первой ремарки таймера: {self._timer}")
                continue
            span = self._find(i, cue.at)
            if span is None:
                continue
            start = self._frame(span.start_s - start_s)
            if cue.action[0] in RED and cue.at.plus_s < 0:
                self._problem(i, f"событие {cue.at} раньше своих слов ({cue.at.plus_s:g} с): красное выдаёт разгадку")
                continue
            if cue.circle is not None and isinstance(shot.show, Scene):
                if (first := self._first_red(i, cue, span, start_s)) is None:
                    continue
                start = first
            if not 0 <= start < length:
                self._problem(i, f"событие {cue.at} на {stamp(span.start_s)} — не внутри плана")
                continue
            if start < before:
                self._problem(i, f"событие {cue.at} идёт раньше предыдущего")
                continue
            before = start
            if cue.to is not None:
                if (until := self._find(i, cue.to)) is None:
                    continue
                if until.end_s < span.start_s:
                    self._problem(i, f"событие {cue.at} – {cue.to} кончается раньше, чем начинается")
                    continue
                if self._frame(until.end_s - start_s) > length:
                    self._problem(i, f"событие {cue.at} – {cue.to} кончается за планом, на {stamp(until.end_s)}")
                    continue
                span = Span(span.start_s, until.end_s)
            if cue.timer is not None:
                assert self._shorts is not None  # вид scene бывает только у загадки
                end = start + round(
                    self._shorts.timer_s * self._config.frame.fps
                )  # сходится до кадра: см. ShortsConfig
                if end > length:
                    self._problem(i, f"таймер кончается за планом: на кадре {end}, а в плане {length}")
                    continue
                yield Event(cue, start, end)
                continue
            end = min(max(self._frame(span.start_s - start_s + self._lasting(cue, span)), start + 1), length)
            if (who := self._walker(cue)) is not None:
                if start < walking.get(who, 0):
                    self._problem(i, f"путь {cue.walk} начинается, пока точка {who} ещё идёт по прежнему")
                    continue
                walking[who] = end
            yield Event(cue, start, end)

    def _first_red(self, i: int, cue: Cue, span: Span, start_s: float) -> int | None:
        """Первый красный кадр обводки загадки от начала плана: первый кадр, который начинается не раньше слова
        (ФТ-5), — и не дальше shorts.circle.late_s от него (КУ-4). None — отказ уже назван."""
        assert self._shorts is not None  # вид scene бывает только у загадки
        fps, late = self._config.frame.fps, self._shorts.circle.late_s
        if cue.at.quote is None:
            self._problem(i, f"обводку {cue.circle} ставят на слова, а не на ремарку: ремарка раньше слов об улике")
            return None
        frame = math.ceil(span.start_s * fps - FRAME_EPSILON)
        delay = frame / fps - (span.start_s - cue.at.plus_s)
        if delay > late + FRAME_EPSILON / fps:
            self._problem(i, f"обводка {cue.circle} через {delay:.2f} с после слов — дальше {late:g} с")
            return None
        return frame - self._frame(start_s)

    def _summary(
        self, i: int, events: tuple[Event, ...], settle: int, length: int
    ) -> tuple[tuple[int, int] | None, tuple[tuple[int, int], ...]]:
        """Кадры сводки: линии взгляда разреза — по очереди с конца бумаги, по summary.sight_s каждая, затем обводки на
        effects.circle_s; ход камеры, бумага, линии и обводки кончаются не позже чем за summary.read_s до конца плана —
        готовую схему успевают прочитать (US-4.2). Линии разреза обрываются там, где записано (ФТ-3 ТЗ разреза).
        Не сводка или отказ — (None, ()): отказ назван."""
        nothing: tuple[None, tuple[tuple[int, int], ...]] = (None, ())
        paper = next((event for event in events if event.cue.paper is not None), None)
        if paper is None:
            return nothing
        assert self._shorts is not None  # бумага бывает только у вида scene загадки
        book, summary = self._board.scene, self._shorts.summary
        if book is not None and book.summary is not None and len(book.summary.trails) > len(summary.tones):
            trails, tones = len(book.summary.trails), len(summary.tones)
            self._problem(i, f"цепочек в сводке {trails}, а тонов в summary.tones {tones}")
            return nothing
        if paper.start < settle:
            self._problem(
                i,
                f"бумага ложится с кадра {paper.start}, а камера встаёт на кадре {settle}: подписи сводки "
                "стоят в сцене и во время хода уезжали бы",
            )
            return nothing
        lines = () if book is None or book.summary is None else book.summary.sights
        if lines:
            assert book is not None
            figure = (self._shorts.scene.figure.width, self._shorts.scene.figure.depth)
            wrong = False
            for line in lines:
                try:
                    sight(book, line, figure)
                except DetectiveError as exc:
                    self._problem(i, str(exc))
                    wrong = True
            if wrong:
                return nothing
        fps = self._config.frame.fps
        step = round(summary.sight_s * fps)
        sights = tuple((paper.end + k * step, paper.end + (k + 1) * step) for k in range(len(lines)))
        begin = paper.end + len(lines) * step
        drawn = begin + round(self._config.effects.circle_s * fps) if summary_circles(self._board) else begin
        still = length - round(summary.read_s * fps)
        if (done := max(settle, drawn)) > still:
            read = summary.read_s
            self._problem(i, f"сводка готова на кадре {done}, а схему читают {read:g} с: позже кадра {still} нельзя")
            return nothing
        return (begin, drawn), sights

    def _settle(self, i: int, shot: Shot, start_s: float, length: int) -> int | None:
        """Кадр, на котором камера сцены кончает ход; None, если ход задан не так или камера налетает на сцену."""
        show = shot.show
        if not isinstance(show, Scene):
            return 0
        camera, last = show.camera, length - 1
        if camera.to is None:
            if camera.until is not None:
                self._problem(i, "камера стоит (нет to), а ход кончается (until)")
                return None
            settle = 0
        elif camera.until is None:
            settle = last
        elif isinstance(camera.until, Place):
            if (span := self._find(i, camera.until)) is None:
                return None
            settle = self._frame(span.start_s - start_s)
        else:
            settle = self._frame(camera.until)
        if camera.to is not None and not 0 < settle <= last:
            self._problem(i, f"ход камеры кончается на кадре {settle} — не внутри плана из {length} кадров")
            return None
        return settle if self._clear(i, camera, settle, length, show.picture) else None

    def _clear(self, i: int, camera: Camera, settle: int, length: int, picture: str) -> bool:
        """Камера не налетает на сцену ни на одном кадре плана (ФТ-11)."""
        entry, book, shorts = self._board.pictures.get(picture), self._board.scene, self._shorts
        if entry is None or entry.state is None or book is None or entry.state not in book.states or shorts is None:
            return True  # о картинке без состояния уже сказано в проверке ссылок
        figure = (shorts.scene.figure.width, shorts.scene.figure.depth)
        things = boxes(book, entry.state, figure)
        if (bump := collide(camera, settle, length, things, shorts.camera.clear_m)) is not None:
            fps = self._config.frame.fps
            self._problem(i, f"{bump.what} — кадр {bump.frame}, {bump.frame / fps:.2f} с от начала плана")
            return False
        return True

    def _on_timer(self, at: Place) -> bool:
        return self._timer is not None and at.remark == self._timer and at.edge == "start" and at.plus_s == 0

    def _walker(self, cue: Cue) -> str | None:
        """Чья точка идёт по событию; путь, которого нет, уже назван в проверке ссылок."""
        house = self._board.house
        route = None if cue.walk is None or house is None else house.routes.get(cue.walk)
        return None if route is None else route.who

    def _lasting(self, cue: Cue, span: Span) -> float:
        """Сколько длится событие: строка пишется и точка идёт, пока звучит место, у остальных — своя длина."""
        effects = self._config.effects
        if cue.action[0] in WHILE_SOUNDING:
            return span.end_s - span.start_s
        match cue.action[0]:
            case "circle":
                return effects.circle_s
            case "paper":
                assert self._shorts is not None  # вид scene бывает только у загадки
                return self._shorts.summary.paper_s
            case "tick":
                return effects.tick_s
            case "flash":
                return effects.flash_s
            case "fade":
                return effects.fade_s
            case "pin":
                return effects.pin_s
            case "thread":
                return effects.thread_s
            case "snap":
                return effects.snap_s
            case "turn":
                return effects.turn_s
            case _:
                raise AssertionError(f"у события {cue.action[0]} нет длины")

    def _find(self, i: int, at: Place) -> Span | None:
        try:
            return find(self._scene, at)
        except PlaceError as exc:
            self._problem(i, str(exc))
            return None

    def _frame(self, seconds: float) -> int:
        return round(seconds * self._config.frame.fps)

    def _problem(self, i: int, text: str) -> None:
        self.problems.append(f"план {self._scene.number}.{i + 1} {self._shots[i].name}: {text}")


def _summary_last(scenes: list[ScenePlans], board: Storyboard, last: int) -> Iterator[str]:
    """Сводка — один план на всю загадку, последний в её последней сцене last: после неё ни плана, ни обводки
    (US-4)."""
    papers = [
        f"{number}.{i + 1}"
        for number, shots in sorted(board.boards.items())
        for i, shot in enumerate(shots)
        if any(cue.paper is not None for cue in shot.cues)
    ]
    if len(papers) > 1:
        yield f"сводка у загадки одна, а планов с бумагой {len(papers)}: {', '.join(papers)}"
    if not papers and board.scene is not None and board.scene.summary is not None:
        yield "в scene.yaml сводка, а плана с бумагой у загадки нет: сводка — её концовка"
    for scene in scenes:
        for plan in scene.plans:
            if plan.paper is not None and (scene.time.number != last or plan is not scene.plans[-1]):
                yield f"план {plan.label}: сводка — последний план загадки, в её последней сцене {last}"


def _references(shot: Shot, board: Storyboard) -> Iterator[str]:
    """Ссылки плана, которые никуда не ведут."""
    show = shot.show
    allowed = ALLOWED.get(show.view, ())
    for cue in shot.cues:
        if (kind := cue.action[0]) not in allowed:
            yield f"у вида {show.view} не бывает события {kind}"
    if isinstance(show, Picture):
        if board.short:
            yield "картинки загадки — сцена в объёме: вид scene, а не picture"
        yield from _picture_references(show.picture, board)
    if isinstance(show, Scene):
        if not board.short:
            yield "вид scene — только у загадки: у дела иллюстрации (picture)"
        yield from _picture_references(show.picture, board)
        yield from _scene_circles(show, shot.cues, board)
        if any(cue.paper is not None for cue in shot.cues):
            yield from _summary_references(show, shot.cues, board)
    if isinstance(show, Inventory):
        yield from _inventory_references(show, shot.cues, board)
    if isinstance(show, Sheet):
        yield from _sheet_references(show, shot.cues, board)
    if isinstance(show, Document):
        yield from _document_references(show, shot.cues, board)
    if isinstance(show, House):
        yield from _house_references(show, shot.cues, board)
    if isinstance(show, Hours):
        yield from _hours_references(shot.cues, board)


def _picture_references(name: str, board: Storyboard) -> Iterator[str]:
    if name not in board.pictures:
        yield f"нет картинки {name} в pictures.yaml"
        return
    entry, look = board.pictures[name], board.look
    if board.short:
        if entry.state is None or entry.draw is not None or entry.take is not None or entry.faces is not None:
            yield f"картинку загадки {name} рисует код: у неё state и about, без draw, take и faces"
        elif board.scene is None:
            yield "у загадки нет сцены: scene.yaml"
        elif entry.state not in board.scene.states:
            yield f"у картинки {name} нет состояния {entry.state} в scene.yaml"
        return
    if entry.state is not None:
        yield f"у картинки дела {name} не бывает state: её рисует генератор"
        return
    if entry.draw is not None and (unknown := look.unknown(entry.draw)):
        yield f"у картинки {name} нет примет: {', '.join(unknown)}"
    if isinstance(entry.faces, tuple) and len(entry.faces) > board.limits.faces:
        yield f"на картинке {name} лиц {len(entry.faces)}, а затушевать можно {board.limits.faces}"
    # Кто на картинке без описания, неизвестно, поэтому о лицах говорят и тут.
    if entry.take is not None and entry.faces is None and (entry.draw is None or look.people_on(entry.draw)):
        yield f"на картинке {name} люди, а лица не отмечены: в faces нужны овалы или none"


def _scene_circles(show: Scene, cues: tuple[Cue, ...], board: Storyboard) -> Iterator[str]:
    """Обводка загадки: цель — предмет или место сцены, видное в картинке плана."""
    entry, book = board.pictures.get(show.picture), board.scene
    if entry is None or entry.state is None or book is None or entry.state not in book.states:
        return  # о картинке без состояния уже сказано
    for cue in cues:
        if cue.circle is not None and (why := unseen(book, entry.state, cue.circle)) is not None:
            yield f"обвести нельзя: {why}"


def _summary_references(show: Scene, cues: tuple[Cue, ...], board: Storyboard) -> Iterator[str]:
    """План сводки: бумага одна, картинка — состояние сводки, обводки сводка рисует сама — всё, что обводил ответ, и
    всё это видно в её состоянии."""
    book, entry = board.scene, board.pictures.get(show.picture)
    if book is None or book.summary is None:
        yield "бумага — у сводки, а её нет в scene.yaml: summary"
        return
    summary = book.summary
    if sum(cue.paper is not None for cue in cues) > 1:
        yield "бумага сводки ложится один раз"
    if any(cue.circle is not None for cue in cues):
        yield "обводки сводки рисует она сама — всё, что обводил ответ; событий circle в её плане нет"
    if entry is not None and entry.state is not None and entry.state != summary.state:
        yield f"картинка сводки — состояние {summary.state}, а у {show.picture} — {entry.state}"
    for name in summary_circles(board):
        if (why := unseen(book, summary.state, name)) is not None:
            yield f"сводке не обвести: {why}"
    if summary.section is not None and facing(show.camera) is None:
        yield "разрез виден с той же стороны, что улица до бумаги, а камера сводки смотрит не вдоль улицы (оси x)"


def facing(camera: Camera) -> int | None:
    """Куда вдоль улицы смотрит камера, когда встала: +1 — к +x, −1 — к −x; None — скорее поперёк улицы, чем вдоль.
    С той же стороны страница показывает разрез сводки."""
    pose = camera.to or camera.start
    dx, dz = pose.look[0] - pose.at[0], pose.look[2] - pose.at[2]
    if abs(dx) <= abs(dz):
        return None
    return 1 if dx > 0 else -1


def _inventory_references(show: Inventory, cues: tuple[Cue, ...], board: Storyboard) -> Iterator[str]:
    lines = [*show.written, *(cue.write for cue in cues if cue.write is not None)]
    for number in sorted(set(lines)):
        if number not in board.inventory:
            yield f"нет строки {number} в inventory.yaml"
            continue
        if lines.count(number) > 1:
            yield f"строка {number} пишется не один раз"
        line = board.inventory[number]
        if line.evidence is not None and line.evidence not in board.evidence:
            yield f"улику {line.evidence} у строки {number} рисовать не умеем"
        if line.picture is not None:
            yield from _picture_references(line.picture, board)
    if show.full is None:
        if any(cue.circle or cue.tick for cue in cues):
            yield "обводить и отмечать можно на улике во весь кадр (full)"
        if not lines:
            yield "в описи ни строки, ни улики"
        return
    if any(cue.write is not None for cue in cues):
        yield "на улике во весь кадр строк описи не пишут"
    if show.full not in board.evidence:
        yield f"улику {show.full} рисовать не умеем"
        return
    spots = board.evidence[show.full].spots
    for cue in cues:
        if cue.circle is not None and (cue.circle not in spots or spots[cue.circle].circle is None):
            yield f"на улике {show.full} нечего обвести: {cue.circle}"
        if cue.tick is not None and (cue.tick not in spots or spots[cue.tick].tick is None):
            yield f"на улике {show.full} нечего отметить: {cue.tick}"


def _sheet_references(show: Sheet, cues: tuple[Cue, ...], board: Storyboard) -> Iterator[str]:
    """Лист Киры: всё названное есть в деле, и события идут в осмысленном порядке — карточка ложится раз, нить
    тянется к лежащей карточке, рвётся только натянутая."""
    book = board.sheet
    if book is None:
        yield "у дела нет sheet.yaml: карточек и заметок листа"
        return
    if (around := len(book.cards) - 1) > board.limits.ring:
        yield f"карточек вокруг {book.centre} в sheet.yaml {around}, а на листе помещается {board.limits.ring}"
    state = _SheetState(show, book, board)
    yield from state.problems
    for cue in cues:
        yield from state.apply(cue)
    if show.close is not None and not state.has(show.close):
        yield f"крупно {show.close} — этого на листе нет"


class _SheetState:
    """Что лежит на листе по ходу плана."""

    def __init__(self, show: Sheet, book: SheetBook, board: Storyboard) -> None:
        self.problems: list[str] = []
        self._book, self._board = book, board
        self.cards: set[str] = set()
        self.nicknames: set[str] = set()
        self.lines: set[int] = set()
        self.notes: set[str] = set()
        for name in show.cards:
            self._lay_card(name)
        for name in show.nicknames:
            self._lay_nickname(name)
        for number in show.lines:
            self._lay_line(number)
        for name in show.notes:
            self._lay_note(name)
        self.turned, self.threads = set(show.turned), set(show.threads)
        for name in self.turned:
            self._face(name)
        if book.centre in self.threads:
            self.problems.append(f"нить тянется от середины, а не к ней: {book.centre}")
        elif self.threads and book.centre not in self.cards:
            self.problems.append(f"нитям не от чего тянуться: карточки {book.centre} на листе нет")
        self.snapped: set[str] = set()

    def apply(self, cue: Cue) -> Iterator[str]:
        before = len(self.problems)
        match cue.action:
            case ("pin", str(name)):
                self._pin(name)
            case ("write", int(number)):
                self._again(number in self.lines, f"строка {number}")
                self._lay_line(number)
            case ("note", str(name)):
                self._again(name in self.notes, f"заметка {name}")
                self._lay_note(name)
            case ("thread", str(name)):
                self._thread(name)
            case ("snap", str(name)):
                if name not in self.threads:
                    self.problems.append(f"рвётся нить к {name}, а её нет")
                self.threads.discard(name)
                self.snapped.add(name)
            case ("turn", str(name)):
                if name not in self.nicknames or name in self.turned:
                    self.problems.append(f"перевернуть {name} нельзя: такого прозвища рубашкой вверх на листе нет")
                self.turned.add(name)
                self._face(name)
            case ("circle", str(name)):
                if not self.has(name) or name in GROUPS:
                    self.problems.append(f"обвести {name} нельзя: этого на листе нет")
            case _:
                pass
        yield from self.problems[before:]

    def has(self, name: str) -> bool:
        if name.startswith(LINE):
            number = name.removeprefix(LINE)
            return number.isdigit() and name == f"{LINE}{int(number)}" and int(number) in self.lines
        groups = {"lines": self.lines or self.notes, "cards": self.cards, "nicknames": self.nicknames}
        return bool(groups[name]) if name in groups else name in self.cards | self.nicknames | self.notes

    def _pin(self, name: str) -> None:
        if name in self._book.nicknames:
            self._again(name in self.nicknames, f"прозвище {name}")
            self._lay_nickname(name)
        else:
            self._again(name in self.cards, f"карточка {name}")
            self._lay_card(name)

    def _thread(self, name: str) -> None:
        if name in self.snapped:
            self.problems.append(f"нить к {name} в этом плане уже порвана: новую тянут в следующем")
        elif name not in self.cards or name == self._book.centre:
            self.problems.append(f"нить к {name} не протянуть: такой карточки по кругу на листе нет")
        elif name in self.threads:
            self.problems.append(f"нить к {name} уже натянута")
        elif self._book.centre not in self.cards:
            self.problems.append(f"нить к {name} не от чего тянуть: карточки {self._book.centre} на листе нет")
        self.threads.add(name)

    def _face(self, name: str) -> None:
        """Лицо перевёрнутого прозвища — портрет хозяина."""
        if name in self._book.nicknames:
            self.problems += _picture_references(self._book.cards[self._book.nicknames[name].card].picture, self._board)

    def _again(self, there: bool, what: str) -> None:
        if there:
            self.problems.append(f"{what} уже на листе")

    def _lay_card(self, name: str) -> None:
        if name not in self._book.cards:
            self.problems.append(f"нет карточки {name} в sheet.yaml")
        else:
            self.problems += _picture_references(self._book.cards[name].picture, self._board)
        self.cards.add(name)

    def _lay_nickname(self, name: str) -> None:
        if name not in self._book.nicknames:
            self.problems.append(f"нет прозвища {name} в sheet.yaml")
        self.nicknames.add(name)

    def _lay_line(self, number: int) -> None:
        if number not in self._board.inventory:
            self.problems.append(f"нет строки {number} в inventory.yaml")
        self.lines.add(number)

    def _lay_note(self, name: str) -> None:
        if name not in self._book.notes:
            self.problems.append(f"нет заметки {name} в sheet.yaml")
        self.notes.add(name)


def _document_references(show: Document, cues: tuple[Cue, ...], board: Storyboard) -> Iterator[str]:
    if show.document not in board.documents:
        yield f"нет документа {show.document} в documents.yaml"
        return
    entry = board.documents[show.document]
    rows = [show.close, *(cue.circle or cue.tick or cue.note or cue.underline for cue in cues)]
    if unknown := sorted({name for name in rows if name is not None and entry.row(name) is None}):
        yield f"в документе {show.document} нет строки {', '.join(unknown)}"
        return
    written = {cue.note for cue in cues if cue.note is not None}
    if written and entry.paper != "notebook":
        yield f"в документе {show.document} не пишут: строки дописывают только в блокноте"
        return
    done: set[str] = set()
    for cue in cues:
        if cue.note is not None:
            if cue.note in done:
                yield f"строку {cue.note} пишут не один раз"
            done.add(cue.note)
        for name, act in ((cue.circle, "обвести"), (cue.tick, "отметить"), (cue.underline, "подчеркнуть")):
            if name in written and name not in done:
                yield f"{act} {name} нельзя: её ещё не написали"


def _house_references(show: House, cues: tuple[Cue, ...], board: Storyboard) -> Iterator[str]:
    """План дома: точки и места есть в house.yaml, карточки — в sheet.yaml; точка идёт оттуда, где стоит, карточка
    ложится раз, обводят только вещь или точку, которая на плане."""
    house = board.house
    if house is None:
        yield "у дела нет house.yaml: плана дома"
        return
    standing: dict[str, str] = {}
    for name, spot in show.dots.items():
        if name not in house.people:
            yield f"нет точки {name} в house.yaml"
        if spot not in house.places:
            yield f"нет места {spot} в house.yaml"
        standing[name] = spot
    pins = [cue.pin for cue in cues if cue.pin is not None]
    if show.cards or pins:
        yield from _house_cards(show.cards, pins, board)
    for cue in cues:
        if cue.walk is not None:
            route = house.routes.get(cue.walk)
            if route is None:
                yield f"нет пути {cue.walk} в house.yaml"
                continue
            first = route.through[0]
            if standing.get(route.who, first) != first:
                yield f"путь {cue.walk} начинается в {first}, а точка {route.who} стоит в {standing[route.who]}"
            standing[route.who] = route.through[-1]
        if cue.circle is not None and cue.circle not in {*standing, *house.things}:
            yield f"обвести {cue.circle} нельзя: такой точки или вещи на плане нет"


def _house_cards(laid: tuple[str, ...], pins: list[str], board: Storyboard) -> Iterator[str]:
    """Карточки рядом с планом дома — из sheet.yaml, каждая ложится раз."""
    book = board.sheet
    if book is None:
        yield "у дела нет sheet.yaml: карточек"
        return
    if len(book.cards) > board.limits.grid:
        yield f"карточек в sheet.yaml {len(book.cards)}, а рядом с планом дома помещается {board.limits.grid}"
    seen: set[str] = set()
    for name in [*laid, *pins]:
        if name in seen:
            yield f"карточка {name} уже на плане"
        seen.add(name)
        if name not in book.cards:
            yield f"нет карточки {name} в sheet.yaml"
        else:
            yield from _picture_references(book.cards[name].picture, board)


def _hours_references(cues: tuple[Cue, ...], board: Storyboard) -> Iterator[str]:
    hours = board.hours
    if hours is None:
        yield "у дела нет hours.yaml: хронологии"
        return
    known = {*hours.rows, *([WINDOW] if hours.window else [])}
    for cue in cues:
        if cue.circle is not None and cue.circle not in known:
            yield f"обвести {cue.circle} нельзя: такой полосы в хронологии нет"
        elif cue.circle == WINDOW and not hours.inside_window():
            yield "обвести окно нельзя: в него никто не выходил"
