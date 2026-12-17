"""Приметы: `series/look.yaml` — общий вид иллюстраций, Лазар и Кира и их вещи, `cases/<дело>/look.yaml` — люди, места
и вещи дела.

Описание иллюстрации зовёт их по имени в скобках — «{hale} stands in {corridor}», — поэтому человек и вещь одинаковы
на всех картинках, а по описанию видно, кто на ней.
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
    like: str  # что взять с образцов картинке, которую рисуют по ним
    people: dict[str, str] = Field(default_factory=dict)
    things: dict[str, str] = Field(default_factory=dict)  # вещи героев: камера Киры одна на все картинки


class CaseLook(Strict):
    people: dict[str, str] = Field(default_factory=dict)
    places: dict[str, str] = Field(default_factory=dict)
    things: dict[str, str] = Field(default_factory=dict)


class Look(Strict):
    style: str
    like: str
    people: dict[str, str]
    places: dict[str, str]
    things: dict[str, str]

    def prompt(self, draw: str) -> str:
        """Описание для генератора целиком."""
        if unknown := self.unknown(draw):
            raise DetectiveError(f"в {FILE} нет примет: {', '.join(unknown)}")
        known = self.people | self.places | self.things
        text = NAMED.sub(lambda match: known[match[1]].strip(), draw)
        return " ".join(f"{self.style} {text}".split())

    def like_prompt(self, shown: list[str], draw: str) -> str:
        """Описание основы, которую рисуют по образцам; shown — что на каждом из них."""
        pictures = " ".join(f"Picture {number} shows {what}." for number, what in enumerate(shown, start=1))
        return f"{pictures} {' '.join(self.like.split())} {self.prompt(draw)}"

    def people_on(self, draw: str) -> list[str]:
        """Кто на иллюстрации."""
        return [name for name in NAMED.findall(draw) if name in self.people]

    def unknown(self, draw: str) -> list[str]:
        """Имена, у которых примет нет."""
        known = self.people.keys() | self.places.keys() | self.things.keys()
        return [name for name in NAMED.findall(draw) if name not in known]


def load_look(series: Path, case: Path) -> Look:
    common = load(series / FILE, SeriesLook)
    own = load(case / FILE, CaseLook) if (case / FILE).is_file() else CaseLook()
    groups = [common.people, common.things, own.people, own.places, own.things]
    names = [name for group in groups for name in group]
    if twice := sorted({name for name in names if names.count(name) > 1}):
        raise DetectiveError(f"приметы заданы дважды: {', '.join(twice)}")
    return Look(
        style=common.style,
        like=common.like,
        people=common.people | own.people,
        places=own.places,
        things=common.things | own.things,
    )
