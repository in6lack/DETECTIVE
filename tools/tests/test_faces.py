"""Лист лиц: каждый овал выбранного дубля крупно, до угля и после (ФТ-6)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from detective.errors import DetectiveError
from detective.graphics.studio import GPU_LOCK, Graphics
from detective.lock import exclusive
from fakes import short, write
from film import ABOUT, FakeGenerator, FakeRenderer, Film

LEFT: dict[str, Any] = {"at": [0.3, 0.2], "size": [0.05, 0.08]}
RIGHT: dict[str, Any] = {"at": [0.7, 0.2], "size": [0.05, 0.08]}
ROOM: dict[str, Any] = {"about": ABOUT, "take": 1, "faces": [LEFT, RIGHT]}
FOLDER = "out/c/pictures/room"


@pytest.fixture
def film(tmp_path: Path) -> Film:
    """Картинка room с двумя лицами, street — с одним, sky — без лиц, у hall дубль не выбран."""
    film = Film(tmp_path)
    for name in ("room", "street", "sky"):
        write(film.root / f"out/c/pictures/{name}/1.png", f"png {name}")
    film.pictures(room=ROOM, street={**ROOM, "faces": [LEFT]}, sky={**ROOM, "faces": "none"}, hall={"about": ABOUT})
    return film


def sheets(film: Film, name: str = "room") -> list[Path]:
    return sorted((film.root / f"out/c/pictures/{name}").glob("*.jpg"))


def test_sheet_shows_the_whole_picture_and_every_face_of_it(film: Film, monkeypatch: pytest.MonkeyPatch) -> None:
    jobs: list[dict[str, Any]] = []
    draw = film.renderer.draw

    def kept(files: list[Path]) -> None:
        jobs.extend(json.loads(file.read_text(encoding="utf-8")) for file in files)
        draw(files)

    monkeypatch.setattr(film.renderer, "draw", kept)
    (sheet,) = film.graphics.faces(["room"])

    ((shot,),) = [job["shots"] for job in jobs]
    view = shot["view"]
    assert (view["kind"], view["image"]) == ("faces", f"{FOLDER}/1.png")
    assert [face["at"] for face in view["faces"]] == [LEFT["at"], RIGHT["at"]]
    assert [still["frame"] for still in shot["stills"]] == [0, 1, 2]
    assert sheets(film) == [sheet]
    assert [file.name for file in (film.root / FOLDER).iterdir() if file.name.startswith(".")] == []
    assert film.said[-1] == f"room — лиц 2: {sheet}"


def test_without_names_every_picture_with_faces_is_shown_and_only_the_changed_is_drawn(film: Film) -> None:
    film.graphics.faces([])
    assert film.renderer.drawn == ["лица room", "лица street"]
    assert sheets(film, "sky") == []
    before = sheets(film)

    film.renderer.drawn.clear()
    film.graphics.faces([])
    assert film.renderer.drawn == []

    film.pictures(room={**ROOM, "faces": [LEFT, {**RIGHT, "at": [0.71, 0.2]}]}, street={**ROOM, "faces": [LEFT]})
    film.graphics.faces([])
    assert film.renderer.drawn == ["лица room"]
    assert len(sheets(film)) == 1 and sheets(film) != before, "прежний лист убран"


@pytest.mark.parametrize(
    ("name", "why"),
    [
        ("hall", "у картинки hall не выбран дубль"),
        ("sky", "у картинки sky не отмечены лица"),
        ("attic", "нет картинки attic, есть: hall, room, sky, street"),
    ],
)
def test_picture_without_faces_to_show_is_refused(film: Film, name: str, why: str) -> None:
    with pytest.raises(DetectiveError, match=why):
        film.graphics.faces([name])


def test_take_that_is_gone_is_refused(film: Film) -> None:
    film.pictures(room={**ROOM, "take": 7})
    with pytest.raises(DetectiveError, match=r"у картинки room нет дубля 7: .*7\.png"):
        film.graphics.faces(["room"])
    with pytest.raises(DetectiveError, match="ни у одной картинки нет выбранного дубля с овалами лиц"):
        film.graphics.faces([])


def test_busy_videocard_is_refused(film: Film) -> None:
    with exclusive(film.root / GPU_LOCK, "занята"), pytest.raises(DetectiveError, match="видеокарта занята"):
        film.graphics.faces([])


def test_short_has_no_faces_to_show(tmp_path: Path) -> None:
    project = short(tmp_path)
    graphics = Graphics(
        project.studio, lambda _: FakeRenderer(tmp_path), lambda _: FakeGenerator(), project.said.append
    )
    with pytest.raises(DetectiveError, match="picture и faces — только для дела"):
        graphics.faces([])
