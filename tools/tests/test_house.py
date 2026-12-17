"""План дома и хронология: ссылки, пути точек, задание отрисовщику (US-2.2, US-2.3; ФТ-2, ФТ-4, ФТ-8)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from detective.errors import DetectiveError
from detective.graphics.jobs import Artist, told
from detective.graphics.plans import Plan, longest_still, place
from detective.graphics.storyboard import HoursBook, HouseBook, Storyboard
from film import Film
from test_sheet import BOOK
from test_shots import CONFIG, FPS, TALK, TICK_S, board, shot
from test_shots import told as spoken

HOUSE = HouseBook.model_validate(
    {
        "floors": {"ground": {"title": "Ground floor"}, "first": {"title": "First floor"}},
        "rooms": [
            {"floor": "ground", "box": [0, 0, 6, 10]},
            {"floor": "ground", "box": [6, 0, 10, 10]},
            {"floor": "first", "box": [0, 0, 16, 10]},
        ],
        "doors": [{"floor": "ground", "line": [[6, 4], [6, 6]]}, {"floor": "ground", "line": [[2, 10], [4, 10]]}],
        "stairs": [{"floor": "ground", "box": [0, 1, 2, 6], "run": "y", "steps": 6}],
        "labels": [{"floor": "ground", "at": [8, 12], "text": "Street"}],
        "things": {"vase": {"floor": "first", "at": [8, 9], "kind": "vase"}},
        "places": {
            "street": {"floor": "ground", "at": [3, 12]},
            "hall": {"floor": "ground", "at": [3, 5]},
            "seat": {"floor": "ground", "at": [10, 5]},
            "up": {"floor": "first", "at": [3, 5]},
            "unused": {"floor": "first", "at": [9, 9]},
        },
        "people": {"vic": "Vic", "ann": "Ann", "ben": "Ben"},
        "routes": {
            "ann-in": {"who": "ann", "through": ["street", "hall", "seat"]},
            "ann-up": {"who": "ann", "through": ["seat", "hall", "up"]},
            "ben-in": {"who": "ben", "through": ["street", "hall"]},
        },
    }
)
HOUSE_PLACES = HOUSE.model_dump()["places"]
HOURS = HoursBook.model_validate(
    {
        "hand": "hale",
        "heading": "Left the parlour",
        "start": "21:00",
        "end": "22:00",
        "tick_min": 30,
        "window": ["21:30", "22:00"],
        "rows": {"ann": {"name": "Mrs Ann", "out": [["21:18", "21:25"], ["21:40", "21:52"]]}, "ben": {"name": "Ben"}},
    }
)
HOUSE_SHOW: dict[str, Any] = {"view": "house", "dots": {"vic": "seat"}}


def house_board(*shots: dict[str, Any]) -> Storyboard:
    return replace(board(*shots), sheet=BOOK, house=HOUSE, hours=HOURS)


def house_plans(*shots: dict[str, Any]) -> tuple[Plan, ...]:
    return place(spoken(TALK), house_board(*shots), CONFIG)[0].plans


def refusal(made: Storyboard) -> str:
    with pytest.raises(DetectiveError) as caught:
        place(spoken(TALK), made, CONFIG)
    return str(caught.value)


# --------------------------------------------------------------------------------------- план дома


def test_dot_walks_while_its_place_sounds_and_card_lies_for_its_own_time() -> None:
    cues = [{"at": "It was a dark night", "walk": "ann-in"}, {"at": "Nobody came", "pin": "ann"}]
    (plan,) = house_plans(shot("a", "start", *cues, show=HOUSE_SHOW))
    walk, pin = plan.events
    assert walk.end - walk.start == round(2.5 * FPS)  # пять слов по полсекунды
    assert pin.end - pin.start == round(CONFIG.effects.pin_s * FPS)


def test_thing_on_the_plan_is_circled_without_any_dot() -> None:
    (plan,) = house_plans(shot("a", "start", {"at": "Nobody came", "circle": "vase"}, show={"view": "house"}))
    assert plan.events[0].red


def test_dot_walks_on_from_where_its_last_route_ended_and_can_be_circled_there() -> None:
    cues = [
        {"at": "It was", "walk": "ann-in"},
        {"at": "night", "walk": "ann-up"},
        {"at": "Nobody came", "circle": "ann"},
    ]
    (plan,) = house_plans(shot("a", "start", *cues, show=HOUSE_SHOW))
    assert [event.red for event in plan.events] == [False, False, True]


@pytest.mark.parametrize(
    ("show", "cue", "why"),
    [
        ({**HOUSE_SHOW, "dots": {"zed": "seat"}}, {}, "нет точки zed в house.yaml"),
        ({**HOUSE_SHOW, "dots": {"vic": "attic"}}, {}, "нет места attic в house.yaml"),
        (HOUSE_SHOW, {"walk": "zed-in"}, "нет пути zed-in в house.yaml"),
        ({**HOUSE_SHOW, "dots": {"ann": "hall"}}, {"walk": "ann-in"}, "начинается в street, а точка ann стоит в hall"),
        (HOUSE_SHOW, {"circle": "ann"}, "обвести ann нельзя: такой точки или вещи на плане нет"),
        ({**HOUSE_SHOW, "cards": ["zed"]}, {}, "нет карточки zed в sheet.yaml"),
        ({**HOUSE_SHOW, "cards": ["ann"]}, {"pin": "ann"}, "карточка ann уже на плане"),
        (HOUSE_SHOW, {"write": 1}, "у вида house не бывает события write"),
        ({"view": "hours"}, {"circle": "zed"}, "обвести zed нельзя: такой полосы в хронологии нет"),
        ({"view": "hours"}, {"pin": "ann"}, "у вида hours не бывает события pin"),
        ({"view": "sheet", "cards": ["vic"]}, {"walk": "ann-in"}, "у вида sheet не бывает события walk"),
    ],
)
def test_reference_to_nothing_or_walk_from_elsewhere_is_refused(
    show: dict[str, Any], cue: dict[str, Any], why: str
) -> None:
    """ФТ-2: всё названное есть в деле, точка не переносится, карточка ложится раз."""
    cues = [{"at": "Nobody came", **cue}] if cue else []
    assert why in refusal(house_board(shot("a", "start", *cues, show=show)))


def test_cards_that_do_not_fit_by_the_plan_are_refused_only_when_they_lie_there() -> None:
    many = BOOK.model_copy(update={"cards": BOOK.cards | {f"x{n}": BOOK.cards["ann"] for n in range(6)}})
    bare = replace(house_board(shot("a", "start", show=HOUSE_SHOW)), sheet=many)
    place(spoken(TALK), bare, CONFIG)
    laid = replace(house_board(shot("a", "start", show={**HOUSE_SHOW, "cards": ["vic"]})), sheet=many)
    assert "карточек в sheet.yaml 9, а рядом с планом дома помещается 8" in refusal(laid)


def test_dot_does_not_start_a_new_route_while_still_walking() -> None:
    cues = [{"at": "It was", "walk": "ann-in"}, {"at": "It was", "walk": "ann-up"}]
    show = {**HOUSE_SHOW, "dots": {"ann": "street"}}
    assert "путь ann-up начинается, пока точка ann ещё идёт по прежнему" in refusal(
        house_board(shot("a", "start", *cues, show=show))
    )


def test_window_nobody_went_out_in_is_not_circled() -> None:
    empty = HOURS.model_copy(update={"window": ("21:00", "21:10")})
    made = replace(
        house_board(shot("a", "start", {"at": "Nobody came", "circle": "window"}, show={"view": "hours"})), hours=empty
    )
    assert "обвести окно нельзя: в него никто не выходил" in refusal(made)


def test_case_without_house_hours_or_sheet_is_refused() -> None:
    made = board(
        shot("a", "start", show={"view": "house"}),
        shot("b", "Nobody came", show={"view": "hours"}),
        shot("c", "Who", {"at": "is there", "pin": "ann"}, show={"view": "house"}),
    )
    why = refusal(made)
    assert "у дела нет house.yaml" in why
    assert "у дела нет hours.yaml" in why
    assert "у дела нет sheet.yaml: карточек" in refusal(replace(made, house=HOUSE, hours=HOURS))


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"rooms": [{"floor": "attic", "box": [0, 0, 1, 1]}]}, "нет этажей attic"),
        ({"doors": [{"floor": "ground", "line": [[3, 3], [3, 4]]}]}, "не на краю комнаты"),
        ({"doors": [{"floor": "ground", "line": [[6, 4], [7, 5]]}]}, "не на краю комнаты"),
        ({"things": {"vase": {"floor": "attic", "at": [1, 1], "kind": "vase"}}}, "нет этажей attic"),
        ({"things": {"ann": {"floor": "first", "at": [1, 1], "kind": "vase"}}}, "и точкой, и вещью: ann"),
        ({"things": {"vase": {"floor": "first", "at": [1, 1], "kind": "owl"}}}, "vase"),
        ({"routes": {"r": {"who": "zed", "through": ["street", "hall"]}}}, "нет точки zed в people"),
        ({"routes": {"r": {"who": "ann", "through": ["street", "attic"]}}}, "нет мест attic"),
        ({"routes": {"r": {"who": "ann", "through": ["hall", "hall"]}}}, "место повторяется подряд"),
        ({"routes": {"r": {"who": "ann", "through": ["hall"]}}}, "at least 2"),
        ({"routes": {"r": {"who": "ann", "through": ["street", "seat"]}}}, "путь r: street — seat идёт сквозь стену"),
        (
            {
                "places": {"hall": {"floor": "ground", "at": [3, 5]}, "wall": {"floor": "ground", "at": [6, 8]}},
                "routes": {"r": {"who": "ann", "through": ["hall", "wall"]}},
            },
            "путь r: hall — wall идёт сквозь стену",
        ),
        (
            {
                "places": {"door": {"floor": "ground", "at": [6, 5]}, "wall": {"floor": "ground", "at": [6, 8]}},
                "routes": {"r": {"who": "ann", "through": ["door", "wall"]}},
            },
            "путь r: door — wall идёт сквозь стену",  # по самой стене, дальше проёма
        ),
        (
            {
                "places": {"hall": {"floor": "ground", "at": [5, 11]}, "seat": {"floor": "ground", "at": [7, 9]}},
                "routes": {"r": {"who": "ann", "through": ["hall", "seat"]}},
            },
            "путь r: hall — seat идёт сквозь стену",  # через угол, где сходятся стены
        ),
        (
            {
                "places": {"hall": {"floor": "ground", "at": [3, 5]}, "step": {"floor": "ground", "at": [1, 5]}},
                "routes": {"r": {"who": "ann", "through": ["hall", "step"]}},
            },
            "путь r: hall — step идёт сквозь стену",  # на лестницу сбоку
        ),
        ({"things": {"vase": {"floor": "first", "at": [100, 5], "kind": "vase"}}}, "за пределами .*: vase"),
        ({"places": HOUSE_PLACES | {"far": {"floor": "first", "at": [3, -9]}}}, "за пределами .*: far"),
        (
            {"floors": {"ground": {"title": "G"}, "first": {"title": "F"}, "attic": {"title": "A"}}},
            "на этажах attic ничего нет",
        ),
    ],
)
def test_house_out_of_form_is_refused(change: dict[str, Any], why: str) -> None:
    with pytest.raises(ValidationError, match=why):
        HouseBook.model_validate(HOUSE.model_dump() | change)


def test_wall_counted_twice_with_a_fraction_apart_is_one_wall_with_one_door() -> None:
    change = {
        "rooms": [
            {"floor": "ground", "box": [0.1, 0, 0.2, 10]},  # правый край — 0.30000000000000004
            {"floor": "ground", "box": [0.3, 0, 10, 10]},
            {"floor": "first", "box": [0, 0, 16, 10]},
        ],
        "doors": [{"floor": "ground", "line": [[0.3, 4], [0.3, 6]]}],
        "stairs": [],
        "places": {"hall": {"floor": "ground", "at": [0.2, 5]}, "seat": {"floor": "ground", "at": [5, 5]}},
        "routes": {"r": {"who": "ann", "through": ["hall", "seat"]}},
    }
    assert HouseBook.model_validate(HOUSE.model_dump() | change).routes


def test_route_may_climb_the_stairs_and_turn_round_their_corner() -> None:
    change = {
        "places": {
            "hall": {"floor": "ground", "at": [3, 6]},
            "foot": {"floor": "ground", "at": [1, 8]},  # ход к ней касается угла пролёта (2, 7)
            "head": {"floor": "ground", "at": [1, 1]},
        },
        "routes": {"r": {"who": "ann", "through": ["hall", "foot", "head"]}},
    }
    assert HouseBook.model_validate(HOUSE.model_dump() | change).routes


def test_route_may_stop_in_the_doorway() -> None:
    change = {
        "things": {"nail": {"floor": "ground", "at": [15, 1], "kind": "nail"}},
        "places": {
            "doorway": {"floor": "ground", "at": [6, 5]},
            "seat": {"floor": "ground", "at": [10, 5]},
            "corner": {"floor": "ground", "at": [10, 9]},
        },
        "routes": {"r": {"who": "ann", "through": ["doorway", "seat", "corner"]}},
    }
    assert HouseBook.model_validate(HOUSE.model_dump() | change).routes["r"].through[0] == "doorway"


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"start": "22:00"}, "начинается и кончается в 22:00"),
        ({"start": "9:00"}, "pattern"),
        ({"window": ["21:50", "21:40"]}, "окно 21:50–21:40"),
        ({"rows": {"ann": {"name": "A", "out": [["21:40", "21:30"]]}}}, "полоса ann"),
        ({"rows": {"ann": {"name": "A", "out": [["21:10", "21:30"], ["21:20", "21:40"]]}}}, "полоса ann"),
        ({"rows": {"ann": {"name": "A", "out": [["20:50", "21:10"]]}}}, "вне шкалы"),
        ({"rows": {"window": {"name": "W"}}}, "занято окном"),
    ],
)
def test_hours_out_of_form_are_refused(change: dict[str, Any], why: str) -> None:
    with pytest.raises(ValidationError, match=why):
        HoursBook.model_validate(HOURS.model_dump() | change)


# ---------------------------------------------------------------------------------- задание отрисовщику


def view_of(show: dict[str, Any], *cues: dict[str, Any], root: Path) -> tuple[dict[str, Any], tuple[str, ...]]:
    made = house_board(shot("a", "start", *cues, show=show))
    scene = place(spoken(TALK), made, CONFIG)[0]
    (drawing,) = Artist(root, root / "out", made, CONFIG, tick_s=TICK_S).drawings(scene)
    return drawing.view, drawing.missing


def test_house_view_carries_the_drawing_the_dots_of_the_plan_and_only_their_places(tmp_path: Path) -> None:
    show = {**HOUSE_SHOW, "cards": ["vic"]}
    view, missing = view_of(show, {"at": "It was", "walk": "ann-in"}, {"at": "Who", "pin": "ben"}, root=tmp_path)
    assert [floor["name"] for floor in view["floors"]] == ["ground", "first"]
    assert len(view["rooms"]) == 3 and view["doors"][0] == {"floor": "ground", "line": [[6, 4], [6, 6]]}
    assert view["labels"] == [{"floor": "ground", "at": [8, 12], "text": "Street"}]
    assert view["things"] == [{"name": "vase", "floor": "first", "at": [8, 9], "kind": "vase"}]
    assert sorted(view["places"]) == ["hall", "seat", "street"]  # лишнее место не трогает сверку плана
    assert view["dots"] == [{"name": "vic", "label": "Vic", "at": "seat"}, {"name": "ann", "label": "Ann", "at": None}]
    assert view["routes"] == {"ann-in": {"who": "ann", "through": ["street", "hall", "seat"]}}
    assert view["slots"] == 3  # место карточки — её номер в sheet.yaml
    assert [(card["name"], card["slot"]) for card in view["cards"]] == [("vic", 0), ("ben", 2)]
    assert missing == ("hall", "hall")  # портретов ещё нет
    assert view["smallest"] == CONFIG.text.min_px


def test_hours_view_counts_minutes_from_the_start_and_writes_time_by_hand(tmp_path: Path) -> None:
    view, missing = view_of({"view": "hours"}, {"at": "Nobody came", "circle": "window"}, root=tmp_path)
    assert (view["hand"], view["heading"], view["minutes"], missing) == ("hale", "Left the parlour", 60, ())
    assert view["ticks"] == [{"at": 0, "text": "9.00"}, {"at": 30, "text": "9.30"}, {"at": 60, "text": "10.00"}]
    assert view["window"] == {"from": 30, "to": 60, "text": "9.30–10.00"}
    ann, ben = view["rows"]
    assert (ann["name"], ann["title"], ben["out"]) == ("ann", "Mrs Ann", [])
    assert ann["out"] == [{"from": 18, "to": 25, "text": "9.18–9.25"}, {"from": 40, "to": 52, "text": "9.40–9.52"}]


NIGHT = HoursBook.model_validate(
    {
        "hand": "hale",
        "start": "23:00",
        "end": "01:00",
        "tick_min": 30,
        "window": ["23:50", "00:20"],
        "rows": {"ann": {"name": "Ann", "out": [["23:10", "23:40"], ["23:55", "00:10"]]}, "ben": {"name": "Ben"}},
    }
)


def test_hours_go_on_past_midnight(tmp_path: Path) -> None:
    """Ночь второй серии: шкала, окно и выходы переходят через полночь."""
    assert NIGHT.inside_window() == [("ann", ("23:55", "00:10"))]
    made = replace(house_board(shot("a", "start", show={"view": "hours"})), hours=NIGHT)
    scene = place(spoken(TALK), made, CONFIG)[0]
    (drawing,) = Artist(tmp_path, tmp_path / "out", made, CONFIG, tick_s=TICK_S).drawings(scene)
    view = drawing.view
    assert view["minutes"] == 120
    assert [(tick["at"], tick["text"]) for tick in view["ticks"]] == [
        (0, "11.00"),
        (30, "11.30"),
        (60, "12.00"),
        (90, "12.30"),
        (120, "1.00"),
    ]
    assert view["window"] == {"from": 50, "to": 80, "text": "11.50–12.20"}
    assert [(out["from"], out["to"]) for out in view["rows"][0]["out"]] == [(10, 40), (55, 70)]


@pytest.mark.parametrize("out", [["22:50", "23:10"], ["00:50", "01:10"], ["00:10", "23:50"]])
def test_hours_outside_a_scale_past_midnight_are_refused(out: list[str]) -> None:
    with pytest.raises(ValidationError, match="вне шкалы"):
        HoursBook.model_validate(NIGHT.model_dump() | {"rows": {"ann": {"name": "A", "out": [out]}}})


@pytest.mark.parametrize(
    ("clock", "text"), [("21:30", "9.30"), ("22:00", "10.00"), ("12:05", "12.05"), ("00:10", "12.10")]
)
def test_time_is_written_the_way_people_write_it(clock: str, text: str) -> None:
    assert told(clock) == text


def test_case_house_and_hours_files_reach_the_draft(tmp_path: Path) -> None:
    film = Film(tmp_path)
    film.case("house.yaml", HOUSE.model_dump(mode="json"))
    film.case("hours.yaml", HOURS.model_dump(mode="json"))
    film.board(
        2,
        [
            {"name": "plan", "at": "start", "show": {"view": "house", "dots": {"vic": "seat"}}},
            {"name": "list", "at": "and it goes on", "show": {"view": "hours"}},
        ],
    )
    film.graphics.draft(2)
    assert [shot["view"]["kind"] for shot in film.job(2)] == ["house", "hours"]


def test_dot_on_its_way_is_not_a_still_frame() -> None:
    """КУ-3: пока точка идёт, кадр меняется; неподвижный кадр — от конца её пути до следующей перемены."""
    show = {**HOUSE_SHOW, "cards": ["vic"]}
    scene = place(
        spoken(TALK),
        house_board(shot("a", "start", {"at": "It was a dark night", "walk": "ann-in"}, show=show)),
        CONFIG,
    )[0]
    frames, at = longest_still(scene)
    (plan,) = scene.plans
    (walk,) = plan.events
    assert at == plan.start + walk.end  # путь кончился на «night», дальше до конца сцены перемен нет
    assert frames == scene.start + scene.length - at
