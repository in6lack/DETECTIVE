"""Обложки серии (`docs/ARCHIVE/TZ-release.md`, US-2, ФТ-5): задание виду cover, кадры рядом с чистовиком, отказы."""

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
COVER: dict[str, Any] = {
    "title": "Five swear he was alive",
    "picture": "room",
    "words": "WHICH ONE IS THE KILLER?",
    "tag": "CAN YOU SOLVE IT?",
}
GENRE: dict[str, Any] = {
    "title": "A murder mystery",
    "picture": "room",
    "words": "A WHODUNIT",
    "zoom": 1.5,
    "focus": [0.2, 0.0],
}
STORY: dict[str, Any] = {"title": "Murder in a room", "picture": "room"}
COVERS = {"challenge": COVER, "genre": GENRE, "story": STORY}
VARIANTS = list(COVERS)


@pytest.fixture
def film(tmp_path: Path) -> Film:
    """Дело с картинкой room: дубль выбран, лицо отмечено; три варианта обложки названы."""
    film = Film(tmp_path)
    write(film.root / "out/c/pictures/room/1.png", "png")
    film.pictures(room={"about": ABOUT, "take": 1, "faces": [FACE]})
    film.case("cover.yaml", COVERS)
    return film


def job(film: Film) -> dict[str, Any]:
    told: dict[str, Any] = json.loads((film.root / "out/c/film/cover/cover.json").read_text(encoding="utf-8"))
    return told


def test_cover_draws_three_variants_of_the_chosen_takes_with_their_words(film: Film) -> None:
    """US-2.1, US-2.4, ФТ-5."""
    outs = film.graphics.cover()

    assert outs == [film.root / f"out/c/film/cover-{variant}.jpg" for variant in VARIANTS]
    assert film.renderer.calls == 1, "все варианты — за один запуск отрисовщика"
    shots = job(film)["shots"]
    assert [shot["label"] for shot in shots] == [f"обложка {variant}" for variant in VARIANTS]
    view = shots[0]["view"]
    assert view["kind"] == "cover"
    assert view["image"] == "out/c/pictures/room/1.png"
    assert [face["at"] for face in view["faces"]] == [FACE["at"]]
    assert (view["words"], view["tag"]) == (COVER["words"], COVER["tag"])
    assert (view["zoom"], view["focus"]) == (1.0, [0.5, 0.5]), "без кадрирования — картинка целиком"
    limits = film.studio.config.release.cover
    assert (view["smallest"], view["badge"]) == (limits.min_px, limits.badge)
    assert job(film)["frame"]["width"] == film.studio.config.graphics.frame.width
    genre, story = shots[1]["view"], shots[2]["view"]
    assert (genre["tag"], genre["zoom"], genre["focus"]) == (None, 1.5, [0.2, 0.0])
    assert (story["words"], story["tag"]) == (None, None), "вариант без слов — одна картинка"
    for out, shot in zip(outs, shots, strict=True):
        (still,) = shot["stills"]
        assert out.read_bytes() == (film.root / still["file"]).read_bytes()
    for variant, cover in COVERS.items():
        assert any(said.startswith(f"обложка {variant} — room; заголовок «{cover['title']}»") for said in film.said)


def test_second_cover_draws_nothing_and_other_words_redraw_only_their_variant(film: Film) -> None:
    film.graphics.cover()
    calls = film.renderer.calls
    film.graphics.cover()
    assert film.renderer.calls == calls, "без перемен — ничего не рисует"

    film.case("cover.yaml", COVERS | {"challenge": COVER | {"words": "WHO DID IT?"}})
    film.graphics.cover()
    assert film.renderer.calls == calls + 1
    assert [shot["label"] for shot in job(film)["shots"]] == ["обложка challenge"]
    assert len(list((film.root / "out/c/film/cover").glob("*.jpg"))) == len(VARIANTS), "прежний кадр убран"


def test_title_alone_draws_nothing(film: Film) -> None:
    """Заголовка на обложке нет: правка его не перерисовывает, а печатается новый."""
    film.graphics.cover()
    calls = film.renderer.calls
    film.case("cover.yaml", COVERS | {"story": STORY | {"title": "Another"}})
    film.graphics.cover()
    assert film.renderer.calls == calls
    assert any("заголовок «Another»" in said for said in film.said)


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
        ({"room": {"about": ABOUT, "take": 1, "faces": "none"}}, COVER | {"caption": "x"}, "не по форме"),
        ({"room": {"about": ABOUT, "take": 1, "faces": "none"}}, COVER | {"title": "x" * 101}, "не по форме"),
        ({"room": {"about": ABOUT, "take": 1, "faces": "none"}}, COVER | {"zoom": 0.9}, "не по форме"),
    ],
)
def test_cover_without_its_picture_take_or_faces_is_refused(
    film: Film, pictures: dict[str, Any], cover: dict[str, Any], why: str
) -> None:
    """US-2.3."""
    film.pictures(**pictures)
    film.case("cover.yaml", COVERS | {"story": cover})
    with pytest.raises(DetectiveError, match=why):
        film.graphics.cover()
    assert film.renderer.calls == 0


@pytest.mark.parametrize("variant", VARIANTS)
def test_series_without_one_of_three_variants_is_refused(film: Film, variant: str) -> None:
    """US-2.4: вариантов ровно три, иначе сравнивать нечего."""
    film.case("cover.yaml", {name: cover for name, cover in COVERS.items() if name != variant})
    with pytest.raises(DetectiveError, match="не по форме"):
        film.graphics.cover()


def test_case_without_cover_yaml_is_refused(film: Film) -> None:
    (film.root / "cases/c/cover.yaml").unlink()
    with pytest.raises(DetectiveError, match=r"нет файла .*cover\.yaml"):
        film.graphics.cover()


def test_busy_videocard_is_refused(film: Film) -> None:
    with exclusive(film.root / GPU_LOCK, "занято"), pytest.raises(DetectiveError, match="видеокарта занята"):
        film.graphics.cover()
    assert not list((film.root / "out/c/film").glob("cover-*.jpg"))


def test_refusal_of_the_page_leaves_no_cover(film: Film) -> None:
    """US-2.2: слова, которые не помещаются, отказывает страница; обложек нет."""
    film.renderer.fail = True
    with pytest.raises(DetectiveError, match="отрисовщик"):
        film.graphics.cover()
    assert not list((film.root / "out/c/film").glob("cover-*.jpg"))


def test_short_has_no_cover(tmp_path: Path) -> None:
    project = short(tmp_path)
    graphics = Graphics(project.studio, lambda _: FakeRenderer(tmp_path), lambda _: FakeGenerator(), print)
    with pytest.raises(DetectiveError, match="обложка — только у серии"):
        graphics.cover()
