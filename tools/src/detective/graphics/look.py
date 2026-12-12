"""Приметы: `series/look.yaml` — общий вид иллюстраций, Лазар и Кира, `cases/<дело>/look.yaml` — люди и места дела.

Описание иллюстрации зовёт их по имени в скобках — «{hale} stands in {corridor}», — поэтому человек одинаков на всех
картинках, а по описанию видно, кто на ней.
"""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import Field

from detective.config import Strict, load
from detective.errors import DetectiveError

FILE = "look.yaml"
NAMED = re.compile(r"\{([^{}]*)\}")


class SeriesLook(Strict):
    style: str  # с этого начинается описание каждой иллюстрации
    people: dict[str, str] = Field(default_factory=dict)


class CaseLook(Strict):
    people: dict[str, str] = Field(default_factory=dict)
    places: dict[str, str] = Field(default_factory=dict)


class Look(Strict):
    style: str
    people: dict[str, str]
    places: dict[str, str]

    def prompt(self, draw: str) -> str:
        """Описание для генератора целиком."""
        if unknown := self.unknown(draw):
            raise DetectiveError(f"в {FILE} нет примет: {', '.join(unknown)}")
        known = self.people | self.places
        text = NAMED.sub(lambda match: known[match[1]].strip(), draw)
        return " ".join(f"{self.style} {text}".split())

    def people_on(self, draw: str) -> list[str]:
        """Кто на иллюстрации."""
        return [name for name in NAMED.findall(draw) if name in self.people]

    def unknown(self, draw: str) -> list[str]:
        """Имена, у которых примет нет."""
        return [name for name in NAMED.findall(draw) if name not in self.people and name not in self.places]


def load_look(series: Path, case: Path) -> Look:
    common = load(series / FILE, SeriesLook)
    own = load(case / FILE, CaseLook) if (case / FILE).is_file() else CaseLook()
    if both := sorted((common.people.keys() & own.people.keys()) | ((common.people | own.people).keys() & own.places)):
        raise DetectiveError(f"приметы заданы дважды: {', '.join(both)}")
    return Look(style=common.style, people=common.people | own.people, places=own.places)
