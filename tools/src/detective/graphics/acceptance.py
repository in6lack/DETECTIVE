"""Какие планы сверены со сценарием: `cases/<дело>/accepted.yaml` (ФТ-11).

Отметка хранит отпечаток того, с чем план сверяли: что на экране, картинок, слов под ним, `must` и `never`. Изменилось
что-то из этого — отметки больше нет. Время в отпечаток не входит: переозвученную реплику сверять заново незачем.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import RootModel

from detective.config import load
from detective.files import fingerprint, write
from detective.graphics.jobs import Drawing

ACCEPTED = "accepted.yaml"
HEAD = "# Планы, сверенные со сценарием. Пишет detective accept; руками не править.\n"
KEY_CHARS = 16


class Marks(RootModel[dict[int, dict[str, str]]]):
    """Отпечатки по сцене и имени плана."""


class Acceptance:
    def __init__(self, case: Path) -> None:
        self._file = case / ACCEPTED
        self._marks = self._read()

    def has(self, drawing: Drawing, words: str) -> bool:
        plan = drawing.plan
        return self._marks.get(plan.scene, {}).get(plan.shot.name) == _key(drawing, words)

    def mark(self, drawing: Drawing, words: str) -> None:
        plan = drawing.plan
        self._marks = self._read()  # пока эта команда ждала своей очереди, другая могла отметить свой план
        self._marks.setdefault(plan.scene, {})[plan.shot.name] = _key(drawing, words)
        write(self._file, (HEAD + yaml.safe_dump(self._marks, allow_unicode=True)).encode())

    def _read(self) -> dict[int, dict[str, str]]:
        return load(self._file, Marks).root if self._file.is_file() else {}


def _key(drawing: Drawing, words: str) -> str:
    shot = drawing.plan.shot
    return fingerprint([drawing.sight, words, shot.must, shot.never])[:KEY_CHARS]
