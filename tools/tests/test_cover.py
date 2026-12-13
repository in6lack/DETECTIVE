"""Обложка серии (`docs/ARCHIVE/TZ-release.md`, US-2, ФТ-5): задание виду cover, кадр рядом с чистовиком, отказы."""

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

FACE = {"at": [0.3, 0.2], "size": [0.05, 0.08]}
COVER = {"picture": "room", "question": "WHICH ONE IS THE KILLER?", "tag": "CAN YOU SOLVE IT?"}


@pytest.fixture
def film(tmp_path: Path) -> Film:
    """Дело с картинкой room: дубль выбран, лицо отмечено; обложка названа."""
    film = Film(tmp_path)
    write(film.root / "out/c/pictures/room/1.png", "png")
    film.pictures(room={"about": ABOUT, "take": 1, "faces": [FACE]})
    film.case("cover.yaml", COVER)
    return film


def job(film: Film) -> dict[str, Any]:
    told: dict[str, Any] = json.loads((film.root / "out/c/film/cover/cover.json").read_text(encoding="utf-8"))
    return told


def test_cover_draws_the_chosen_take_with_its_faces_question_and_tag(film: Film) -> None:
    """US-2.1, ФТ-5."""
    out = film.graphics.cover()

    assert out == film.root / "out/c/film/cover.jpg"
    (shot,) = job(film)["shots"]
    view = shot["view"]
    assert view["kind"] == "cover"
    assert view["image"] == "out/c/pictures/room/1.png"
    assert [face["at"] for face in view["faces"]] == [FACE["at"]]
    assert (view["question"], view["tag"]) == (COVER["question"], COVER["tag"])
    assert view["smallest"] == film.studio.config.release.cover.min_px
    assert job(film)["frame"]["width"] == film.studio.config.graphics.frame.width
    (still,) = shot["stills"]
    assert out.read_bytes() == (film.root / still["file"]).read_bytes()
    assert any(said.startswith("обложка — room") for said in film.said)


def test_second_cover_draws_nothing_and_another_question_replaces_the_old_frame(film: Film) -> None:
    film.graphics.cover()
    calls = film.renderer.calls
    film.graphics.cover()
    assert film.renderer.calls == calls, "без перемен — ничего не рисует"

    film.case("cover.yaml", COVER | {"question": "WHO DID IT?"})
    film.graphics.cover()
    assert film.renderer.calls == calls + 1
    assert len(list((film.root / "out/c/film/cover").glob("*.jpg"))) == 1, "прежний кадр убран"


def test_picture_without_faces_none_is_drawn_without_smudge(film: Film) -> None:
    film.pictures(room={"about": ABOUT, "take": 1, "faces": "none"})
    film.graphics.cover()
    assert job(film)["shots"][0]["view"]["faces"] == []


@pytest.mark.parametrize(
    ("pictures", "cover", "why"),
    [
        ({"room": {"about": ABOUT}}, COVER, "у картинки room не выбран дубль"),
        ({"room": {"about": ABOUT, "take": 1}}, COVER, "у картинки room не отмечены лица"),
        ({"room": {"about": ABOUT, "take": 2, "faces": "none"}}, COVER, "нет дубля 2 картинки room"),
        ({"room": {"about": ABOUT, "take": 1, "faces": "none"}}, COVER | {"picture": "hall"}, "нет картинки hall"),
        ({"room": {"about": ABOUT, "take": 1, "faces": "none"}}, COVER | {"title": "x"}, "не по форме"),
    ],
)
def test_cover_without_its_picture_take_or_faces_is_refused(
    film: Film, pictures: dict[str, Any], cover: dict[str, Any], why: str
) -> None:
    """US-2.3."""
    film.pictures(**pictures)
    film.case("cover.yaml", cover)
    with pytest.raises(DetectiveError, match=why):
        film.graphics.cover()
    assert film.renderer.calls == 0


def test_case_without_cover_yaml_is_refused(film: Film) -> None:
    (film.root / "cases/c/cover.yaml").unlink()
    with pytest.raises(DetectiveError, match=r"нет файла .*cover\.yaml"):
        film.graphics.cover()


def test_busy_videocard_is_refused(film: Film) -> None:
    with exclusive(film.root / GPU_LOCK, "занято"), pytest.raises(DetectiveError, match="видеокарта занята"):
        film.graphics.cover()
    assert not (film.root / "out/c/film/cover.jpg").exists()


def test_refusal_of_the_page_leaves_no_cover(film: Film) -> None:
    """US-2.2: вопрос, который не помещается, отказывает страница; обложки нет."""
    film.renderer.fail = True
    with pytest.raises(DetectiveError, match="отрисовщик"):
        film.graphics.cover()
    assert not (film.root / "out/c/film/cover.jpg").exists()


def test_short_has_no_cover(tmp_path: Path) -> None:
    project = short(tmp_path)
    graphics = Graphics(project.studio, lambda _: FakeRenderer(tmp_path), lambda _: FakeGenerator(), print)
    with pytest.raises(DetectiveError, match="обложка — только у серии"):
        graphics.cover()
