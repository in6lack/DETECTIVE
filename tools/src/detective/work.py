"""Работа: дело серии `cases/<дело>` или короткая загадка `shorts/<загадка>`. У каждой — своя папка в `out/`: у дела
`out/<дело>`, у загадки `out/shorts/<загадка>`, поэтому дело и загадка с одним именем друг другу не мешают."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from detective.errors import DetectiveError

CASES, SHORTS = "cases", "shorts"
NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_.-]*[A-Za-z0-9_-])?")  # точку в конце Windows отбросит: shorts. = shorts


@dataclass(frozen=True)
class Work:
    short: bool  # короткая загадка, а не дело серии
    name: str
    folder: Path  # файлы работы: сценарий, голоса, раскадровка
    out: Path  # звук и видео

    @property
    def label(self) -> str:
        """Как работу называют в командах: `cases/01-london`, `shorts/01-broken-window`."""
        return f"{SHORTS if self.short else CASES}/{self.name}"

    @property
    def whole(self) -> str:
        """Как назвать всё собранное: серия или загадка."""
        return "загадка" if self.short else "серия"


def find_work(root: Path, text: str) -> Work:
    """Работа по её имени в команде: `01-london` и `cases/01-london` — дело, `shorts/01-broken-window` — загадка."""
    parts = text.replace("\\", "/").rstrip("/").split("/")  # концевой «/» добавляет дополнение по Tab
    if len(parts) == 1:
        parts = [CASES, *parts]
    if len(parts) != 2 or parts[0] not in (CASES, SHORTS) or not NAME.fullmatch(parts[1]) or ".." in parts[1]:
        raise DetectiveError(f"не понял работу «{text}»: нужно дело (01-london) или загадка (shorts/x)")
    kind, name = parts
    short = kind == SHORTS
    if not short and name.casefold() == SHORTS:  # его out/shorts совпал бы с папкой загадок: на NTFS и в любом регистре
        raise DetectiveError(f"дело не может называться {SHORTS}: это имя папки загадок в out/")
    folder = root / kind / name
    if not folder.is_dir():
        raise DetectiveError(f"нет {'загадки' if short else 'дела'} {folder}")
    out = root / "out" / SHORTS / name if short else root / "out" / name
    return Work(short, name, folder, out)
