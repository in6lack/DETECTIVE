"""Сверка планов со сценарием: отметка, её потеря и что её не трогает (US-3.3, ФТ-11)."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from detective.errors import DetectiveError
from fakes import write
from film import ABOUT, BOARDS, TEXT, Film

FACE = {"at": [0.5, 0.2], "size": [0.05, 0.1]}
ROOM: dict[str, Any] = {"about": ABOUT, "take": 1, "faces": [FACE]}
PLAN = re.compile(r"^  (\d+\.\d+) .*? (\S+): ")


@pytest.fixture
def film(tmp_path: Path) -> Film:
    """Черновик готов; сверены план с картинкой (1.2) и план с описью (2.1)."""
    film = Film(tmp_path)
    for take in (1, 2):
        write(tmp_path / f"out/c/pictures/room/{take}.png", f"png {take}")
    film.pictures(room=ROOM)
    film.graphics.faces([])
    film.graphics.draft(None)
    film.graphics.accept("1.2")
    film.graphics.accept("2.list")
    return film


def unaccepted(film: Film) -> list[str]:
    """Нарисованные планы без отметки — так, как их показывает shots."""
    film.said.clear()
    film.graphics.shots(None)
    return [found[2] for line in film.said if "[не сверен]" in line and (found := PLAN.match(line))]


def test_accepted_plans_are_no_longer_shown_as_unchecked(film: Film) -> None:
    assert unaccepted(film) == ["ann"]
    film.graphics.accept("1.ann")
    assert unaccepted(film) == []
    assert "1:\n  ann:" in (film.root / "cases/c/accepted.yaml").read_text(encoding="utf-8")


def test_accept_shows_what_to_check_against(film: Film) -> None:
    film.said.clear()
    film.graphics.accept("2.1")
    said = "\n".join(film.said)
    assert "сверен план 2.1 list" in said
    assert "звучит: Second scene begins right now" in said
    assert "обязано быть: стекло" in said and "быть не может: —" in said
    assert len(re.findall(r"out/c/film/scene-02/\w+/\d+\.jpg", said)) == 3, "начало, событие и конец"


def _zoom(film: Film) -> None:
    film.board(1, [BOARDS[1][0], {**BOARDS[1][1], "show": {**BOARDS[1][1]["show"], "zoom": [1, 2]}}])


def _words(film: Film) -> None:
    film.script(TEXT.replace("that is all there", "that is everything"))
    film.studio.voice(None)


CHANGES: dict[str, Callable[[Film], None]] = {
    "другой дубль": lambda film: film.pictures(room={**ROOM, "take": 2}),
    "картинку перерисовали": lambda film: write(film.root / "out/c/pictures/room/1.png", "другая"),
    "овал лица": lambda film: film.pictures(room={**ROOM, "faces": [{**FACE, "strength": 0.5}]}),
    "наезд": _zoom,
    "чего быть не может": lambda film: film.board(1, [BOARDS[1][0], {**BOARDS[1][1], "never": ["кот"]}]),
    "слова под планом": _words,
}


@pytest.mark.parametrize("change", CHANGES)
def test_mark_is_lost_when_the_plan_or_its_words_change(film: Film, change: str) -> None:
    CHANGES[change](film)
    assert unaccepted(film) == ["ann", "room"]


@pytest.mark.parametrize(("code", "view"), [("// стекло с наклейкой", "{}"), ("// стекло", '{"lens": 2}')])
def test_mark_is_lost_when_the_evidence_is_drawn_otherwise(film: Film, code: str, view: str) -> None:
    """Улику рисует код, и правка её рисунка или камеры может выдать лишнее."""
    film.evidence("glass", code, view)
    assert unaccepted(film) == ["ann", "list"]
    film.renderer.ink = "карандаш"
    assert film.redrawn() == ["2.1"]
    assert unaccepted(film) == ["ann", "list"], "кадры другие — отметка не вернулась"


def test_new_evidence_leaves_other_plans_alone(film: Film) -> None:
    """Новая улика не снимает отметок с планов, где её нет, и не заставляет их рисовать."""
    film.evidence("vase", "// ваза")
    film.case("inventory.yaml", {1: {"text": "Glass", "evidence": "glass"}, 2: {"text": "Vase", "evidence": "vase"}})
    assert unaccepted(film) == ["ann"]
    assert film.redrawn() == []


def test_mark_is_lost_when_the_event_moves_to_other_words(film: Film) -> None:
    film.board(2, [{**BOARDS[2][0], "cues": [{"at": "right now", "write": 1}]}])
    assert unaccepted(film) == ["ann", "list"]


def test_mark_survives_new_timing_of_the_same_words(film: Film) -> None:
    """Переозвученную реплику сверять заново незачем: время в отпечаток не входит."""
    before = film.job(1)[1]["view"]["length"]
    film.voices("{voice: a, name: A, tempo: 0.8}")
    film.studio.voice(None)
    assert film.job(1)[1]["view"]["length"] == before, "задание ещё прежнее"
    film.graphics.draft(None)
    assert film.job(1)[1]["view"]["length"] != before
    assert unaccepted(film) == ["ann"]


@pytest.mark.parametrize("file", ["page.js", "index.html"])
def test_mark_comes_back_when_the_changed_page_draws_the_same(film: Film, file: str) -> None:
    """Правка общего кода меняет все планы, но сверять заново нужно только те, чьи кадры вышли другими."""
    write(film.root / "tools/graphics/page" / file, "// быстрее")
    assert unaccepted(film) == ["ann", "room", "list"], "кадров ещё нет — сказать нечего"
    assert film.redrawn() == ["1.1", "1.2", "2.1"]
    assert "  нарисованы другим кодом, а кадры те же — отметка осталась: планов 2" in film.said
    assert unaccepted(film) == ["ann"]

    film.voices("{voice: a, name: A, tempo: 0.8}")  # отметка перешла на новый код: переозвучка её не снимает
    film.studio.voice(None)
    film.graphics.draft(None)
    assert unaccepted(film) == ["ann"]


def test_mark_survives_new_timing_and_then_new_code(film: Film) -> None:
    """Обратный порядок: кадры после переозвучки другие, и правку кода сравнивают уже с ними."""
    film.voices("{voice: a, name: A, tempo: 0.8}")
    film.studio.voice(None)
    film.graphics.draft(None)
    write(film.root / "tools/graphics/page/page.js", "// быстрее")
    film.graphics.draft(None)
    assert unaccepted(film) == ["ann"]


def test_mark_is_lost_when_only_the_movement_between_the_checked_frames_changes(film: Film) -> None:
    """Начало, события и конец те же, а путь между ними другой: это видно по контрольным кадрам."""
    shown = [still["frame"] for still in film.job(1)[1]["stills"]]
    length = film.job(1)[1]["view"]["length"]
    assert shown == [0, length - 1, (length - 1) // 3]
    write(film.root / "tools/graphics/page/page.js", "// наезд с разгоном")
    film.renderer.ink, film.renderer.still = "другой ход", {0, length - 1}
    film.graphics.draft(1)
    assert unaccepted(film) == ["ann", "room", "list"]


def _effect(film: Film, name: str, seconds: float) -> None:
    file = film.root / "tools/config.yaml"
    settings = yaml.safe_load(file.read_text(encoding="utf-8"))
    settings["graphics"]["effects"][name] = seconds
    write(file, yaml.safe_dump(settings, allow_unicode=True))


@pytest.mark.parametrize(
    ("effect", "lost"), [("flash_s", ["ann", "room"]), ("reveal_s", ["ann", "list"]), ("circle_s", ["ann"])]
)
def test_mark_is_lost_when_its_own_effect_lasts_otherwise(film: Film, effect: str, lost: list[str]) -> None:
    """Длина вспышки — из настроек, а не из слов: её меняют, и план уже не тот; чужие эффекты плану безразличны."""
    film.board(1, [BOARDS[1][0], {**BOARDS[1][1], "cues": [{"at": "that is all", "flash": [0.5, 0.5]}]}])
    film.graphics.draft(None)
    film.graphics.accept("1.2")
    assert unaccepted(film) == ["ann"]
    _effect(film, effect, 0.2)
    assert unaccepted(film) == lost


def test_mark_is_lost_when_the_changed_code_draws_another_frame(film: Film) -> None:
    """Правка раскладки листа или книги меняет кадры, а задание прежнее; виды, которых она не касается, целы."""
    write(film.root / "tools/graphics/page/views/inventory.js", "// строки выше")
    assert unaccepted(film) == ["ann", "list"]
    film.renderer.ink = "карандаш"
    assert film.redrawn() == ["2.1"]
    assert unaccepted(film) == ["ann", "list"]


def test_mark_survives_a_plan_told_otherwise_but_drawn_the_same(film: Film) -> None:
    """Лишняя nth у единственной цитаты: задание записано иначе, кадры и время событий те же."""
    film.board(2, [{**BOARDS[2][0], "cues": [{"at": {"quote": "scene begins", "nth": 1}, "write": 1}]}])
    assert unaccepted(film) == ["ann"]


def test_plan_without_fresh_stills_is_not_accepted(film: Film) -> None:
    """Сверяют готовые кадры: кроп и улики кодом тоже могут выдать лишнее."""
    film.pictures(room={**ROOM, "take": 2})
    with pytest.raises(DetectiveError, match=r"у плана 1\.2 room нет свежих кадров: сначала draft"):
        film.graphics.accept("1.2")
    film.graphics.draft(None)
    film.graphics.faces([])
    film.graphics.accept("1.room")
    assert unaccepted(film) == ["ann"]


@pytest.mark.parametrize("change", [{"take": 2}, {"faces": [{**FACE, "at": [0.6, 0.2]}]}])
def test_plan_whose_faces_nobody_saw_close_is_not_accepted(film: Film, change: dict[str, Any]) -> None:
    """Новый дубль с прежними овалами или сдвинутый овал: на плане промах не виден, а лицо осталось бы открытым."""
    film.pictures(room={**ROOM, **change})
    film.graphics.draft(None)
    with pytest.raises(DetectiveError, match=r"у плана 1\.2 room лица не проверены крупно, room: сначала faces"):
        film.graphics.accept("1.2")
    film.graphics.faces(["room"])
    film.graphics.accept("1.2")


def test_two_at_once_keep_both_marks(film: Film) -> None:
    """Вторая команда прочла отметки до того, как первая записала свою."""
    film.pictures(room={**ROOM, "faces": "none"})
    film.graphics.draft(None)
    first, second = film.graphics, film.graphics
    first.accept("1.ann")
    second.accept("1.room")
    assert unaccepted(film) == []


def test_number_of_a_plan_goes_before_a_name_that_looks_like_it(film: Film) -> None:
    film.board(1, [{**BOARDS[1][0], "name": "2"}, BOARDS[1][1]])
    film.graphics.draft(None)
    film.said.clear()
    film.graphics.accept("1.2")
    assert film.said[0] == "сверен план 1.2 room"


def test_card_is_not_accepted(film: Film) -> None:
    film.pictures(room={"about": ABOUT})
    film.graphics.draft(None)
    with pytest.raises(DetectiveError, match=r"план 1\.2 room ещё не нарисован"):
        film.graphics.accept("1.2")


@pytest.mark.parametrize(
    ("plan", "why"),
    [("1.7", r"плана 7 в сцене 1 нет, есть: 1\.1 ann, 1\.2 room"), ("room", "не план"), ("1.", "не план")],
)
def test_unknown_plan_is_refused(film: Film, plan: str, why: str) -> None:
    with pytest.raises(DetectiveError, match=why):
        film.graphics.accept(plan)
