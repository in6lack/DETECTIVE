"""Какие планы сверены со сценарием: `cases/<дело>/accepted.yaml` (ФТ-11).

Отметка хранит два отпечатка того, с чем план сверяли, — оба со словами под ним, `must` и `never`:

- `task` — из чего план нарисован: задание, картинки, код его вида и его улик. Времени в нём нет: переозвученную
  реплику сверять заново незачем;
- `frames` — сами кадры: те, по которым сверяли, — начало, события и конец — и контрольные между ними.

Отметка цела, пока цел хоть один. Поправили общий код страницы — `task` уже другой, но черновик рисует планы заново, и
где кадры вышли точка в точку прежними, отметка остаётся, а где другими — пропадает.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import RootModel

from detective.config import Strict, load
from detective.files import digest, fingerprint, write
from detective.graphics.jobs import Drawing

ACCEPTED = "accepted.yaml"
HEAD = "# Планы, сверенные со сценарием. Пишет detective accept; руками не править.\n"
KEY_CHARS = 16


class Mark(Strict):
    """С чем план сверяли."""

    task: str
    frames: str


class Marks(RootModel[dict[int, dict[str, Mark]]]):
    """Отметки по сцене и имени плана."""


class Acceptance:
    def __init__(self, case: Path) -> None:
        self._file = case / ACCEPTED
        self._marks = self._read()

    def has(self, drawing: Drawing, words: str) -> bool:
        mark = self._of(drawing)
        return mark is not None and (mark.task == _task(drawing, words) or mark.frames == _frames(drawing, words))

    def mark(self, drawing: Drawing, words: str) -> None:
        """Отметить план; его кадры уже нарисованы."""
        self._write(drawing, _seen(drawing, words))

    def renew(self, drawing: Drawing, words: str) -> bool:
        """План нарисован заново, и отметка цела — оба отпечатка берутся с нынешнего: после правки кода без новых кадров
        она переживёт и переозвучку, а после переозвучки — и такую правку. True — сменилось задание, а кадры те же."""
        mark = self._of(drawing)
        if mark is None or not self.has(drawing, words):
            return False
        if (now := _seen(drawing, words)) != mark:
            self._write(drawing, now)
        return now.task != mark.task

    def _write(self, drawing: Drawing, mark: Mark) -> None:
        self._marks = self._read()  # пока эта команда ждала своей очереди, другая могла отметить свой план
        self._marks.setdefault(drawing.plan.scene, {})[drawing.plan.shot.name] = mark
        write(self._file, (HEAD + yaml.safe_dump(Marks(self._marks).model_dump(), allow_unicode=True)).encode())

    def _of(self, drawing: Drawing) -> Mark | None:
        return self._marks.get(drawing.plan.scene, {}).get(drawing.plan.shot.name)

    def _read(self) -> dict[int, dict[str, Mark]]:
        return load(self._file, Marks).root if self._file.is_file() else {}


def _seen(drawing: Drawing, words: str) -> Mark:
    """Отметка с нарисованного плана."""
    frames = _frames(drawing, words)
    assert frames is not None, "план без кадров не сверяют"
    return Mark(task=_task(drawing, words), frames=frames)


def _task(drawing: Drawing, words: str) -> str:
    return _key(drawing, words, drawing.sight)


def _frames(drawing: Drawing, words: str) -> str | None:
    """Отпечаток кадров плана; None — они ещё не нарисованы. Время событий — тоже: кадр показывает событие уже
    законченным, а началось оно, может быть, на других словах."""
    if not all(file.is_file() for file in drawing.files):
        return None
    plan = drawing.plan
    time = [plan.length, [[event.start, event.end] for event in plan.events]]
    drawn = sorted([frame, digest(file)] for file, frame in drawing.files.items())
    return _key(drawing, words, [time, drawn])


def _key(drawing: Drawing, words: str, seen: object) -> str:
    shot = drawing.plan.shot
    return fingerprint([seen, words, shot.must, shot.never])[:KEY_CHARS]
