"""Один запуск за раз: два сразу купили бы один отрывок дважды, а видеокарта двух работ разом не выносит."""

from __future__ import annotations

import fcntl
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from detective.errors import DetectiveError


@contextmanager
def exclusive(path: Path, busy: str) -> Iterator[None]:
    """Держать файл path, пока идёт работа; система отпустит его и после обрыва. busy — что сказать, если он занят."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise DetectiveError(f"{busy} ({path})") from exc
        yield
