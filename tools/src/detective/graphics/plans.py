"""Планы во времени: раскадровка и время серии — в кадры (ФТ-1, ФТ-2).

Границы планов округляются до кадра от начала серии, поэтому ошибка не копится; события внутри плана считаются от его
начала, поэтому сдвиг сцены их не меняет.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise

from detective.config import GraphicsConfig
from detective.errors import DetectiveError
from detective.graphics.episode import Episode, Place, PlaceError, SceneTime, Span, find, said, stamp
from detective.graphics.storyboard import ActionKind, Cue, Inventory, Picture, Shot, Storyboard

ALLOWED: dict[str, tuple[ActionKind, ...]] = {"picture": ("flash",), "inventory": ("write", "circle", "tick")}
RED: tuple[ActionKind, ...] = ("circle",)  # что рисуется красным (ФТ-8)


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
    # Граница плана — кадр, ближайший к слову: он бывает и на полкадра позже начала слова.
    begin = (plan.start - 0.5) / fps
    return said(scene.time, begin, begin + plan.length / fps)


def place(episode: Episode, board: Storyboard, config: GraphicsConfig) -> list[ScenePlans]:
    """Планы сцен раскадровки. Всё, что в ней не так, — одним отказом."""
    scenes = {scene.number: scene for scene in episode.scenes}
    problems: list[str] = []
    out: list[ScenePlans] = []
    for number, shots in sorted(board.boards.items()):
        placing = _Placing(scenes[number], shots, episode.end_of(scenes[number]), board, config)
        out.append(placing.plans())
        problems += placing.problems
    if problems:
        raise DetectiveError("раскадровка не сходится:\n  " + "\n  ".join(problems))
    return out


class _Placing:
    """Расстановка планов одной сцены."""

    def __init__(
        self, scene: SceneTime, shots: tuple[Shot, ...], end_s: float, board: Storyboard, config: GraphicsConfig
    ) -> None:
        self.problems: list[str] = []
        self._scene = scene
        self._shots = shots
        self._end_s = end_s
        self._board = board
        self._config = config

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
            plans.append(Plan(self._scene.number, i + 1, shot, start, length, events))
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
        if end_s - start_s < shortest:
            self._problem(i, f"длится {end_s - start_s:.1f} с — короче {shortest:g} с зритель не успеет увидеть")
            return False
        return True

    def _events(self, i: int, shot: Shot, start_s: float, length: int) -> Iterator[Event]:
        before = 0
        for cue in shot.cues:
            if cue.at.start:
                self._problem(i, "событие привязывают к словам или ремарке, а не к началу сцены")
                continue
            span = self._find(i, cue.at)
            if span is None:
                continue
            start = self._frame(span.start_s - start_s)
            if not 0 <= start < length:
                self._problem(i, f"событие {cue.at} на {stamp(span.start_s)} — не внутри плана")
                continue
            if start < before:
                self._problem(i, f"событие {cue.at} идёт раньше предыдущего")
                continue
            before = start
            end = self._frame(span.start_s - start_s + self._lasting(cue, span))
            yield Event(cue, start, min(max(end, start + 1), length))

    def _lasting(self, cue: Cue, span: Span) -> float:
        """Сколько длится событие: строка пишется, пока её говорят, у остальных — своя длина."""
        effects = self._config.effects
        match cue.action[0]:
            case "write":
                return span.end_s - span.start_s
            case "circle":
                return effects.circle_s
            case "tick":
                return effects.tick_s
            case "flash":
                return effects.flash_s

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


def _references(shot: Shot, board: Storyboard) -> Iterator[str]:
    """Ссылки плана, которые никуда не ведут."""
    show = shot.show
    allowed = ALLOWED.get(show.view, ())
    for cue in shot.cues:
        if (kind := cue.action[0]) not in allowed:
            yield f"у вида {show.view} не бывает события {kind}"
    if isinstance(show, Picture):
        yield from _picture_references(show.picture, board)
    if isinstance(show, Inventory):
        yield from _inventory_references(show, shot.cues, board)


def _picture_references(name: str, board: Storyboard) -> Iterator[str]:
    if name not in board.pictures:
        yield f"нет картинки {name} в pictures.yaml"
        return
    entry, look = board.pictures[name], board.look
    if entry.draw is not None and (unknown := look.unknown(entry.draw)):
        yield f"у картинки {name} нет примет: {', '.join(unknown)}"
    # Кто на картинке без описания, неизвестно, поэтому о лицах говорят и тут.
    if entry.take is not None and entry.faces is None and (entry.draw is None or look.people_on(entry.draw)):
        yield f"на картинке {name} люди, а лица не отмечены: в faces нужны овалы или none"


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
