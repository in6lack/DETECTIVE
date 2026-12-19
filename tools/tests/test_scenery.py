"""Сцена загадки в объёме (`docs/TZ/shorts.md`, этап 2б): модель scene.yaml, сборка состояния для страницы, проверка
красного, габариты частей и камера, которая не заходит туда, где ей нельзя."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from detective.config import Config, LampConfig, RainConfig, RoomConfig, WeatherConfig, WetConfig, load
from detective.errors import DetectiveError
from detective.graphics.colors import distance, is_red
from detective.graphics.move import Camera, collide, ease, pose
from detective.graphics.scenery import SCENE, Book, House, Opening, _house, _Scene, aim, assemble, boxes, load_scene
from detective.graphics.scenery import parts as shape
from fakes import REPO, write

CONFIG = load(REPO / "tools/config.yaml", Config)
SHORTS = CONFIG.shorts.model_copy(update={"red": CONFIG.shorts.red.model_copy(update={"allowed": ("lazar",)})})
FIGURE = (SHORTS.scene.figure.width, SHORTS.scene.figure.depth)
CLEAR = SHORTS.camera.clear_m
SAMPLE = REPO / "tools/graphics/test"  # сцена-образец и то, что из неё собирается для страницы
SAMPLE_WARM = "#ffd9a0"  # огни образца: stage.json собран с ними, а не с тем, что сейчас в настройках
SAMPLE_WEATHER = WeatherConfig(  # и с этой погодой: stage-wet.json
    wet=WetConfig(darken=0.5, shine=0.6),
    rain=RainConfig(
        density=0.5, length=0.5, width_px=3, speed=8, slant=15, cell=4, reach=12, clear=1.5, height=10, tone=0.95
    ),
)
SAMPLE_ROOM = RoomConfig(  # и с этой комнатой: свет лампы и тон шторы образцов не зависят от настроек
    lamp=LampConfig(power=30, reach=9, decay=2, map=2048, bias=-0.00002, near=0.02, glow=4), blind=0.9
)
SAMPLE_SHORTS = SHORTS.model_copy(
    update={"scene": SHORTS.scene.model_copy(update={"warm": SAMPLE_WARM}), "room": SAMPLE_ROOM}
)
NS = 'xmlns="http://www.w3.org/2000/svg"'
PARTS = f"""<svg {NS}>
  <symbol id="lazar"><rect width="10" height="40" fill="#222"/><path d="M0 0h2v9z" fill="#b3121d"/></symbol>
  <symbol id="kira"><g><rect width="10" height="38" style="fill: #333; stroke:none"/></g></symbol>
</svg>"""
HOUSE = {
    "id": "house",
    "kind": "house",
    "x": [0, 6],
    "height": 5,
    "depth": 4,
    "recess": 0.2,
    "tone": 0.4,
    "openings": [{"x": [1, 2], "y": [0, 2.4]}],
}


def book(*extra: dict[str, Any], states: dict[str, Any] | None = None, **more: Any) -> Book:
    objects = [
        HOUSE,
        {"id": "lamp", "kind": "lamp", "at": [-0.5, 2.5], "height": 4},
        {"id": "kira", "kind": "figure", "silhouette": "kira", "at": [3, 2], "height": 1.7, "hidden": True},
        *extra,
    ]
    chosen = states or {"night": {"time": "night", "lit": ["lamp"]}, "day": {"time": "dawn", "show": ["kira"]}}
    return Book.model_validate({"objects": objects, "states": chosen, **more})


def parts(tmp_path: Path, text: str = PARTS) -> Path:
    write(tmp_path / "parts.svg", text)
    return tmp_path / "parts.svg"


def scene(made: bytes) -> dict[str, Any]:
    told: dict[str, Any] = json.loads(made)
    return told


# ------------------------------------------------------------------------------------------------------------ модель


def test_state_shows_its_objects_and_lights(tmp_path: Path) -> None:
    """Скрытое видно только в состоянии, которое его показывает; огонь горит только там, где его зажгли."""
    night = scene(assemble(book(), "night", parts(tmp_path), SHORTS).data)
    day = scene(assemble(book(), "day", parts(tmp_path), SHORTS).data)

    assert [thing["id"] for thing in night["objects"]] == ["house", "lamp"]
    assert [thing["id"] for thing in day["objects"]] == ["house", "lamp", "kira"]
    assert (night["objects"][1]["lit"], day["objects"][1]["lit"]) == (True, False)
    assert "lit" not in night["objects"][0], "дом не огонь"
    assert (night["time"], day["time"]) == ("night", "dawn")
    assert night["warm"] == SHORTS.scene.warm


def test_figure_gets_its_silhouette_and_depth(tmp_path: Path) -> None:
    made = assemble(book(), "day", parts(tmp_path), SHORTS)
    kira = scene(made.data)["objects"][2]
    assert kira["svg"].startswith("<svg") and 'height="38"' in kira["svg"]
    assert kira["depth"] == SHORTS.scene.figure.depth
    assert kira["red"] == [], "у Киры красного нет"
    assert made.kinds == ("figure", "house", "lamp")


def test_same_state_assembles_to_the_same_bytes(tmp_path: Path) -> None:
    first = assemble(book(), "day", parts(tmp_path), SHORTS)
    assert assemble(book(), "day", parts(tmp_path), SHORTS) == first
    assert assemble(book(), "night", parts(tmp_path), SHORTS).digest != first.digest


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"objects": [HOUSE, HOUSE]}, "id повторяется: house"),
        ({"objects": [{"id": "x", "kind": "tree"}]}, "tree"),
        ({"states": {"s": {"time": "night", "show": ["lamp"]}}}, "lamp — не скрытые предметы"),
        ({"states": {"s": {"time": "night", "hide": ["ghost"]}}}, "ghost — не видимые предметы"),
        ({"states": {"s": {"time": "night", "lit": ["house"]}}}, "house — не огни"),
        ({"states": {"s": {"time": "night", "lit": ["moon"]}}}, "нет предметов moon"),
        ({"states": {"s": {"time": "noon"}}}, "time"),
        ({"marks": {"m": {"prints": "kira", "along": [0, 1]}}}, "нет цепочки следов kira"),
        ({"marks": {"m": {"prints": "steps", "along": [1, 9]}}}, r"не на пути длиной 3\.00 м"),
        ({"marks": {"m": {"box": [[1, 0, 0], [0, 1, 1]]}}}, "x задом наперёд"),
        ({"openings": [{"x": [5, 7], "y": [0, 2]}]}, "проём"),
    ],
)
def test_scene_that_cannot_be_drawn_is_refused(change: dict[str, Any], why: str) -> None:
    change = dict(change)
    house = HOUSE | {"openings": change.pop("openings", HOUSE["openings"])}
    ghost = {"id": "ghost", "kind": "box", "box": [[0, 0, 1], [1, 1, 2]], "tone": 0.5, "hidden": True}
    steps = {"id": "steps", "kind": "prints", "path": [[0, 1], [3, 1]], "step": 0.6, "side": 0.1}
    steps |= {"size": [0.28, 0.1], "who": "Pell", "time": "dawn"}
    data: dict[str, Any] = {
        "objects": [house, steps, ghost, {"id": "lamp", "kind": "lamp", "at": [0, 2], "height": 4}],
        "states": {"s": {"time": "night"}},
    }
    data |= {"objects": [*change["objects"], steps]} if "objects" in change else {}
    data |= {key: value for key, value in change.items() if key != "objects"}
    with pytest.raises(ValidationError, match=why):
        Book.model_validate(data)


def test_scene_is_read_from_the_folder_of_the_short(tmp_path: Path) -> None:
    assert load_scene(tmp_path) is None
    write(tmp_path / SCENE, yaml.safe_dump({"objects": [HOUSE], "states": {"s": {"time": "dawn"}}}))
    loaded = load_scene(tmp_path)
    assert loaded is not None and [thing.id for thing in loaded.objects] == ["house"]


def test_unknown_state_and_silhouette_are_refused(tmp_path: Path) -> None:
    with pytest.raises(DetectiveError, match=r"нет состояния noon в scene\.yaml, есть: night, day"):
        assemble(book(), "noon", parts(tmp_path), SHORTS)
    stranger = {"id": "pell", "kind": "figure", "silhouette": "pell", "at": [1, 1], "height": 1.7}
    with pytest.raises(DetectiveError, match=r"нет силуэта pell в parts\.svg, есть: kira, lazar"):
        assemble(book(stranger), "night", parts(tmp_path), SHORTS)
    with pytest.raises(DetectiveError, match="нет файла"):
        assemble(book(), "night", tmp_path / "none.svg", SHORTS)


def test_pins_of_a_state_go_into_the_scene_and_its_digest(tmp_path: Path) -> None:
    """docs/ARCHIVE/TZ-pins.md, ФТ-1, ФТ-5, ФТ-7: метки состояния — в собранной сцене и её отпечатке; без меток
    сцена та же."""
    pin = {"text": "The door", "at": [1.5, 1, 0], "label": [1.5, 3, 1]}
    night = {"time": "night", "lit": ["lamp"]}
    plain = assemble(book(states={"night": night}), "night", parts(tmp_path), SHORTS)
    pinned = assemble(book(states={"night": night | {"pins": [pin]}}), "night", parts(tmp_path), SHORTS)
    assert "pins" not in scene(plain.data)
    assert scene(pinned.data)["pins"] == [pin]
    assert pinned.digest != plain.digest
    moved = assemble(
        book(states={"night": night | {"pins": [pin | {"text": "A door"}]}}), "night", parts(tmp_path), SHORTS
    )
    assert moved.digest != pinned.digest
    with pytest.raises(ValidationError, match="text"):
        book(states={"night": night | {"pins": [pin | {"text": ""}]}})


def test_sample_assembles_to_what_the_page_builds() -> None:
    """Договор Python и страницы: из сцены-образца собирается ровно stage.json, из него строит test/scenery.test.js."""
    sample = load(SAMPLE / "scene.yaml", _Scene).root
    shorts = SAMPLE_SHORTS
    made = assemble(sample, "night", REPO / CONFIG.shorts.parts, shorts)
    assert scene(made.data) == json.loads((SAMPLE / "stage.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------------------------------------ красное


def test_red_light_is_refused(tmp_path: Path) -> None:
    red = SHORTS.model_copy(update={"scene": SHORTS.scene.model_copy(update={"warm": "#c01020"})})
    with pytest.raises(DetectiveError, match="цвет огней #c01020 — красное до слов"):
        assemble(book(), "night", parts(tmp_path), red)


@pytest.mark.parametrize(
    ("paint", "why"),
    [
        ('fill="#c01020"', r"parts\.svg#kira: <rect> fill=#c01020 — красное"),
        ('style="stroke: rgb(190, 20, 30)"', r"parts\.svg#kira: <rect> stroke= rgb\(190, 20, 30\) — красное"),
        ('fill="url(#tie)"', "краска силуэта — цвет числом"),
        ('fill="crimson"', "пишите числом"),
    ],
)
def test_red_in_a_figure_of_its_own_is_refused(tmp_path: Path, paint: str, why: str) -> None:
    painted = PARTS.replace('style="fill: #333; stroke:none"', paint)
    with pytest.raises(DetectiveError, match=why):
        assemble(book(), "day", parts(tmp_path, painted), SHORTS)


def test_style_sheet_inside_a_silhouette_is_refused(tmp_path: Path) -> None:
    styled = PARTS.replace("<g>", "<style>rect { fill: #c01020 }</style><g>")
    with pytest.raises(DetectiveError, match="<style> — краску силуэта пишут в его элементах"):
        assemble(book(), "day", parts(tmp_path, styled), SHORTS)


def test_only_the_tie_of_lazar_may_be_red(tmp_path: Path) -> None:
    lazar = {"id": "lazar", "kind": "figure", "silhouette": "lazar", "at": [2, 2], "height": 1.8}
    made = assemble(book(lazar), "night", parts(tmp_path), SHORTS)
    tie = scene(made.data)["objects"][2]
    assert "#b3121d" in tie["svg"] and tie["red"] == ["#b3121d"], "комикс знает, что оставить красным"
    nobody = SHORTS.model_copy(update={"red": SHORTS.red.model_copy(update={"allowed": ()})})
    with pytest.raises(DetectiveError, match="lazar: <path> fill=#b3121d — красное"):
        assemble(book(lazar), "night", parts(tmp_path), nobody)


@pytest.mark.parametrize(
    ("color", "red"),
    [
        ("#b3121d", True),
        ("#ff0000", True),
        ("#800000", True),
        ("#f00", True),
        ("rgba(179, 18, 29, 0.5)", True),
        ("rgb(999, 0, 0)", True),  # канал больше 255 рисуется как 255
        ("#e0a0a0", False),  # розовый — уже не красный
        ("#808080", False),
        ("#ffd9a0", False),  # огни сцены
        ("none", False),
    ],
)
def test_red_is_told_by_how_the_eye_sees_the_colour(color: str, red: bool) -> None:
    assert is_red(color, SHORTS.red.delta_e, "x") is red


def test_greys_of_the_channel_banner_are_far_from_its_red() -> None:
    for grey in range(0, 256, 15):
        assert distance((grey, grey, grey), (0xB3, 0x12, 0x1D)) > SHORTS.red.delta_e


def test_real_scenes_assemble_from_the_real_parts() -> None:
    for folder in sorted((REPO / "shorts").glob("*/")):
        found = load_scene(folder)
        if found is None:
            continue
        for state in found.states:
            assemble(found, state, REPO / CONFIG.shorts.parts, CONFIG.shorts)


# ------------------------------------------------------------------------------------------------------------ камера


def test_house_wall_is_cut_by_its_openings() -> None:
    house = House.model_validate(HOUSE | {"openings": [{"x": [1, 2], "y": [0, 2.4]}, {"x": [3, 5], "y": [1, 3]}]})
    walls = _house(house)
    assert walls["body"] == (0, 0, -4, 6, 5, -0.2)
    assert walls["wall-0-0"] == (0, 0, -0.2, 1, 5, 0), "столбец до двери — сплошной"
    assert walls["wall-1-1"] == (1, 2.4, -0.2, 2, 5, 0), "над дверью"
    assert "wall-1-0" not in walls, "под дверью стены нет"
    assert (walls["wall-3-0"], walls["wall-3-1"]) == ((3, 0, -0.2, 5, 1, 0), (3, 3, -0.2, 5, 5, 0))
    assert Opening(x=(1, 2), y=(0, 2.4)) in house.openings


def camera(start: list[float], to: list[float] | None = None, look: list[float] | None = None) -> Camera:
    aim = look or [3, 1, 0]
    data: dict[str, Any] = {"from": {"at": start, "look": aim, "fov": 50}}
    if to is not None:
        data["to"] = {"at": to, "look": aim, "fov": 50}
    return Camera.model_validate(data)


@pytest.mark.parametrize(
    ("moving", "bump"),
    [
        (camera([3, 2, 8]), None),
        (camera([3, 2, 8], [3, -0.5, 8]), "камера под землёй"),
        (camera([3, 2, 8], [3, 2, 0.1]), "камера ближе 0.3 м к house"),
        (camera([3, 2, -1]), "камера внутри house"),
        (camera([3, 1, 0.5], look=[3, 1, 0.6]), "камера ближе 0.3 м к точке, куда смотрит"),
    ],
)
def test_camera_does_not_go_where_it_must_not(moving: Camera, bump: str | None) -> None:
    found = collide(moving, 30, 60, boxes(book(), "night", FIGURE), CLEAR)
    assert (found.what.split(":")[0] if found else None) == bump


@pytest.mark.parametrize(("x", "bump"), [(1.5, None), (0.7, "камера ближе 0.3 м к deep")])
def test_camera_may_go_into_an_opening_but_not_through_the_wall(x: float, bump: str | None) -> None:
    deep = HOUSE | {"id": "deep", "recess": 1.0}
    book = Book.model_validate({"objects": [deep], "states": {"s": {"time": "night"}}})
    things = boxes(book, "s", FIGURE)
    found = collide(camera([x, 1.2, 4], [x, 1.2, -0.5], look=[x, 1.2, -3]), 30, 60, things, CLEAR)
    assert (found.what.split(":")[0] if found else None) == bump


def test_open_door_has_its_lit_back_where_the_page_draws_it() -> None:
    """Глубина открытого проёма — часть двери: страница рисует там свет, и Python видит её там же — камера в неё не
    заходит, а обводке двери есть что обвести (общее ревью ТЗ, 14.12.2026)."""
    deep = HOUSE | {"id": "deep", "recess": 1.0}
    door = {"id": "door", "kind": "door", "x": [1, 2], "height": 2.4, "front": 0, "back": -0.8, "open": True}
    states = {"night": {"time": "night", "lit": ["door"]}}
    shop = Book.model_validate({"objects": [deep, door], "states": states})
    things = boxes(shop, "night", FIGURE)
    (back,) = [box for name, box in things if name == "door"]
    assert (back[0], back[2], back[3], back[4]) == (1, -0.8, 2, 2.4)
    into = camera([1.5, 1.2, 4], [1.5, 1.2, -0.55], look=[1.5, 1.2, -3])
    assert collide(into, 30, 60, [thing for thing in things if thing[0] != "door"], CLEAR) is None, "в проём — можно"
    found = collide(into, 30, 60, things, CLEAR)
    assert found is not None and found.what.startswith("камера ближе 0.3 м к door")
    assert aim(shop, "door", FIGURE, CONFIG.shorts.circle).points, "у открытой двери есть что обвести"


def test_camera_is_checked_until_it_stops_and_says_on_which_frame() -> None:
    into = camera([3, 2, 8], [3, 2, 0.2])
    found = collide(into, 30, 60, boxes(book(), "night", FIGURE), CLEAR)
    assert found is not None and 0 < found.frame <= 30
    assert collide(into, 30, 60, [], CLEAR) is None


def test_camera_follows_the_table_shared_with_the_page() -> None:
    table = json.loads((SAMPLE / "move.json").read_text(encoding="utf-8"))["cases"]
    assert len(table) > 5
    for case in table:
        told = dict(case["camera"])
        settle = told.pop("settle")
        got = pose(Camera.model_validate(told), settle, case["frame"])
        want = case["pose"]
        assert list(got.at) == pytest.approx(want["at"]) and list(got.look) == pytest.approx(want["look"])
        assert got.fov == pytest.approx(want["fov"])
    assert (ease(-1), ease(0.5), ease(2)) == (0, 0.5, 1)


def test_figure_parts_follow_its_turn() -> None:
    turned = book({"id": "pell", "kind": "figure", "silhouette": "kira", "at": [3, 2], "height": 2, "turn": 90})
    ((_, body),) = [(name, box) for name, box in boxes(turned, "night", FIGURE) if name == "pell"]
    half = 2 * FIGURE[0] / 2
    assert body == pytest.approx((3 - half, 0, 2 - half, 3 + half, 2, 2 + half))


def test_facade_across_the_street_is_mirrored_in_its_front(tmp_path: Path) -> None:
    """Дом той стороны улицы смотрит на −z: Python видит его там, где страница его рисует, отразив построенное по z в
    плоскости front, а страница получает предмет фасадом к +z и флаг across."""
    across = HOUSE | {"id": "far", "front": 8, "across": True}
    pane = {"id": "far-pane", "kind": "window", "at": [1, 3], "size": [0.8, 1.2], "front": 8, "across": True}
    far = Book.model_validate({"objects": [across, pane], "states": {"s": {"time": "night", "lit": ["far-pane"]}}})
    things = dict(boxes(far, "s", FIGURE)[:1])
    assert things["far"] == (0, 0, 8.2, 6, 5, 12), "тело дома — за фасадом, дальше от ломбарда"
    walls = {box for name, box in boxes(far, "s", FIGURE) if name == "far"}
    assert (0, 0, 8, 1, 5, 8.2) in walls, "стена — от фасада вглубь"
    sill = max((box for name, box in boxes(far, "s", FIGURE) if name == "far-pane"), key=lambda box: box[5] - box[2])
    assert sill[2] == pytest.approx(7.84) and sill[5] == 8, "подоконник выступает на улицу, к −z"
    entry = {thing["id"]: thing for thing in scene(assemble(far, "s", parts(tmp_path), SHORTS).data)["objects"]}
    assert entry["far"]["across"] is True and entry["far"]["parts"]["body"] == [0, 0, 4, 6, 5, 7.8]


def test_door_across_the_street_has_its_depth_behind_its_leaf() -> None:
    door = {"id": "far-door", "kind": "door", "x": [1, 2], "height": 2.4, "front": 8.35, "back": 8.4, "across": True}
    far = Book.model_validate({"objects": [door], "states": {"s": {"time": "night"}}})
    (back,) = [box for _, box in boxes(far, "s", FIGURE) if box[5] - box[2] < 0.01]
    assert back[5] == pytest.approx(8.4), "глубина проёма — дальше полотна от улицы"
    with pytest.raises(ValidationError, match="глубина проёма"):
        Book.model_validate({"objects": [door | {"back": 8.3}], "states": {"s": {"time": "night"}}})


def test_figure_stands_on_its_base() -> None:
    raised = book({"id": "pell", "kind": "figure", "silhouette": "kira", "at": [3, 7.8], "height": 1, "base": 5.2})
    ((_, body),) = [(name, box) for name, box in boxes(raised, "night", FIGURE) if name == "pell"]
    assert (body[1], body[4]) == pytest.approx((5.2, 6.2))


def test_lantern_hangs_from_its_point_and_burns_when_lit(tmp_path: Path) -> None:
    lantern = {"id": "porch", "kind": "lantern", "at": [1.3, 1.8], "hang": 2.3, "drop": 0.12}
    hung = book(lantern, states={"night": {"time": "night", "lit": ["porch"]}})
    rod, head, roof = (box for name, box in boxes(hung, "night", FIGURE) if name == "porch")
    assert (rod[1], rod[4]) == pytest.approx((2.18, 2.3)) and head[4] == pytest.approx(2.18)
    assert roof[0] < head[0] and roof[3] > head[3], "шапка углами шире фонаря"
    entry = {thing["id"]: thing for thing in scene(assemble(hung, "night", parts(tmp_path), SHORTS).data)["objects"]}
    assert entry["porch"]["lit"] is True
    with pytest.raises(ValidationError, match="ниже земли"):
        book(lantern | {"hang": 0.4, "drop": 0.2})


# ------------------------------------------------------------------------------------- мокрая земля и сухое место


YARD = {"id": "yard", "kind": "pavement", "x": [0, 8], "z": [0, 6], "depth": 0.15, "tone": 0.7}
STREET = {"id": "street", "kind": "road", "x": [0, 8], "z": [6, 12], "top": -0.12, "depth": 0.1, "tone": 0.5}
PATCH = {"id": "patch", "kind": "dry", "outline": [[1, 1], [3, 1], [3, 4], [1, 4]], "top": 0, "ragged": 0.2}
WET = {"time": "dawn", "wet": True, "snow": {"lying": False}}


def yard(*extra: dict[str, Any], states: dict[str, Any] | None = None) -> Book:
    chosen = states or {"photo": WET}
    return Book.model_validate({"objects": [YARD, STREET, *extra], "states": chosen})


def test_wet_ground_goes_into_the_scene_only_when_set(tmp_path: Path) -> None:
    """US-1.1, US-1.3: мокрая картинка несёт тон и блеск мокрой земли из настроек; сухая собирается как до ТЗ — без
    ключа wet, и отпечатки прежних картинок не меняются."""
    states = {"photo": WET, "dry": WET | {"wet": False}}
    wet = scene(assemble(yard(states=states), "photo", parts(tmp_path), SHORTS).data)
    dry = scene(assemble(yard(states=states), "dry", parts(tmp_path), SHORTS).data)
    assert wet["wet"] == SHORTS.weather.wet.model_dump(mode="json")
    assert "wet" not in dry
    assert {key: value for key, value in wet.items() if key != "wet"} == dry


def test_dry_patch_lies_on_its_ground_and_takes_its_tone(tmp_path: Path) -> None:
    """US-1.2: сухое место — тонкий пласт на земле под ним, шире контура на неровность края, тона самой земли: сухой
    камень, а вокруг тот же камень мокрый."""
    made = yard(PATCH)
    ((_, body),) = [(name, box) for name, box in boxes(made, "photo", FIGURE) if name == "patch"]
    assert body[:3] == pytest.approx((0.8, 0, 0.8)) and body[3] == pytest.approx(3.2) and body[5] == pytest.approx(4.2)
    assert 0 < body[4] < 0.01, "пласт над землёй, но тоньше следа"
    patch = {thing["id"]: thing for thing in scene(assemble(made, "photo", parts(tmp_path), SHORTS).data)["objects"]}
    assert patch["patch"]["tone"] == YARD["tone"]
    road = yard(PATCH | {"outline": [[1, 7], [2, 7], [2, 8]], "top": -0.12})
    patch = {thing["id"]: thing for thing in scene(assemble(road, "photo", parts(tmp_path), SHORTS).data)["objects"]}
    assert patch["patch"]["tone"] == STREET["tone"], "на мостовой — тон мостовой"


@pytest.mark.parametrize(
    ("patch", "states", "why"),
    [
        (PATCH | {"outline": [[1, 1], [3, 1], [3, 7]]}, None, "patch: не на одной земле"),
        (PATCH | {"outline": [[0.1, 1], [3, 1], [3, 4]]}, None, "patch: не на одной земле"),  # край выходит за плиты
        (PATCH | {"top": -0.12}, None, "patch: не на одной земле"),  # мостовая ниже, а контур над плитами
        (PATCH | {"outline": [[1, 1], [3, 1]]}, None, "outline"),
        (PATCH | {"ragged": -0.1}, None, "ragged"),
        (PATCH, {"photo": WET | {"wet": False}}, "состояние photo: сухое место patch видно на сухой земле"),
        (PATCH, {"photo": WET | {"hide": ["yard"]}}, "состояние photo: сухое место patch видно без земли yard"),
        (PATCH, {"photo": {"time": "dawn", "wet": True}}, "состояние photo: мокрая земля под снегом"),
    ],
)
def test_dry_patch_that_cannot_be_is_refused(patch: dict[str, Any], states: dict[str, Any] | None, why: str) -> None:
    """Граничные случаи ТЗ: сухое место вне земли или на сухой картинке и мокрая земля под лежащим снегом — отказ при
    чтении сцены."""
    with pytest.raises(ValidationError, match=why):
        yard(patch, states=states)


def test_hidden_dry_patch_is_checked_only_where_it_is_seen() -> None:
    """Сухое место скрыто, пока стоит машина (US-1.2): в сухой картинке, где его не видно, отказа нет."""
    hidden = PATCH | {"hidden": True}
    made = yard(hidden, states={"night": WET | {"wet": False}, "photo": WET | {"show": ["patch"]}})
    assert [thing.id for thing in made.visible("night")] == ["yard", "street"]


def test_wet_sample_assembles_to_what_the_page_builds() -> None:
    """Договор Python и страницы для мокрой картинки: из сцены-образца собирается ровно stage-wet.json."""
    sample = load(SAMPLE / "scene.yaml", _Scene).root
    shorts = SAMPLE_SHORTS
    shorts = shorts.model_copy(update={"weather": SAMPLE_WEATHER})
    made = assemble(sample, "wet", REPO / CONFIG.shorts.parts, shorts)
    assert scene(made.data) == json.loads((SAMPLE / "stage-wet.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------------------------- машины и велосипед


MORRIS = {"id": "morris", "kind": "car", "at": [4, 6], "tone": 0.15, "spare": 0.85}
CAB = {"id": "cab", "kind": "car", "at": [4, 10], "style": "cab", "tone": 0.2}
BIKE = {"id": "bike", "kind": "bicycle", "at": [1, 3]}


def spread(boxes: dict[str, Any]) -> tuple[float, float, float, float, float, float]:
    """Охват частей: x0, y0, z0, x1, y1, z1."""
    values = list(boxes.values())
    low = [min(box[axis] for box in values) for axis in range(3)]
    high = [max(box[axis + 3] for box in values) for axis in range(3)]
    return (low[0], low[1], low[2], high[0], high[1], high[2])


def car_parts(thing: dict[str, Any]) -> dict[str, Any]:
    made = yard(thing, states={"photo": WET})
    return parts_of(made, thing["id"])


def parts_of(made: Book, name: str) -> dict[str, Any]:
    (thing,) = [one for one in made.objects if one.id == name]
    return dict(shape(thing, FIGURE))


def test_car_has_body_wheels_lamps_and_a_spare_wheel_at_the_back() -> None:
    """US-3.1: кузов, четыре колеса, две фары спереди, запасное колесо сзади; стоит на земле, перед — по turn."""
    car = car_parts(MORRIS)
    for name in ("body", "bonnet", "cabin", "radiator", "spare", "lamp-left", "lamp-right"):
        assert name in car, name
    assert sorted(name for name in car if name.startswith("wheel-")) == ["wheel-0", "wheel-1", "wheel-2", "wheel-3"]
    x0, y0, z0, x1, y1, z1 = spread(car)
    assert y0 == 0 and 1.5 < y1 < 1.9, "стоит на земле, ростом с машину начала тридцатых"
    assert 3.4 < x1 - x0 < 4.2 and 1.4 < z1 - z0 < 1.8, "вдоль x — длина, поперёк — ширина"
    assert car["spare"][3] <= min(box[0] for name, box in car.items() if name != "spare") + 1e-9, "колесо — сзади"
    assert car["lamp-left"][0] > car["radiator"][0] - 0.2, "фары — спереди"


@pytest.mark.parametrize(("turn", "front"), [(0, (1, 0)), (90, (0, -1)), (180, (-1, 0)), (270, (0, 1))])
def test_car_turns_its_front_by_turn(turn: int, front: tuple[int, int]) -> None:
    """Поворот как у фигурки и страницы (rotation.y): 0 — перед к +x, 90 — к −z, 180 — к −x, 270 — к +z."""
    car = car_parts(MORRIS | {"turn": turn})
    lamp, spare = car["lamp-left"], car["spare"]
    middle = [(lamp[0] + lamp[3]) / 2 - (spare[0] + spare[3]) / 2, (lamp[2] + lamp[5]) / 2 - (spare[2] + spare[5]) / 2]
    assert [round(value / max(map(abs, middle))) for value in middle] == list(front)
    x0, _, z0, x1, _, z1 = spread(car)
    assert ((x0 + x1) / 2, (z0 + z1) / 2) == pytest.approx((4, 6), abs=0.15), "середина — в at"


def test_cab_is_told_from_a_saloon() -> None:
    """US-3.2: у кэба свои части — открытое место шофёра с площадкой для багажа, сложенный верх, счётчик; он выше."""
    saloon, cab = car_parts(MORRIS), car_parts(CAB)
    assert {"hood", "platform", "flag"} <= cab.keys() and not {"hood", "platform", "flag"} & saloon.keys()
    assert spread(cab)[4] > spread(saloon)[4] + 0.1, "кэб выше"


def test_spare_cover_tone_goes_to_the_page(tmp_path: Path) -> None:
    """Чехол запасного колеса — своим тоном; без чехла — колесо как есть."""
    made = yard(MORRIS, CAB | {"at": [4, 2]}, states={"photo": WET})
    entry = {thing["id"]: thing for thing in scene(assemble(made, "photo", parts(tmp_path), SHORTS).data)["objects"]}
    assert (entry["morris"]["spare"], entry["cab"]["spare"]) == (0.85, None)
    assert entry["morris"]["turn"] == 0 and "lit" not in entry["morris"], "фары не горят: машина не огонь"


def test_bicycle_lies_on_the_ground() -> None:
    bike = parts_of(yard(BIKE, states={"photo": WET}), "bike")
    assert {"wheel-front", "wheel-back", "frame", "bars"} <= bike.keys()
    x0, y0, _, x1, y1, _ = spread(bike)
    assert y0 == 0 and y1 < 0.6, "лежит: над землёй только руль"
    assert 1.5 < x1 - x0 < 2.1, "вдоль x — длина велосипеда"
    turned = spread(parts_of(yard(BIKE | {"turn": 90}, states={"photo": WET}), "bike"))
    assert turned[5] - turned[2] == pytest.approx(x1 - x0), "повёрнутый — длиной поперёк"


@pytest.mark.parametrize(
    ("thing", "why"),
    [
        (MORRIS | {"turn": 45}, "turn"),
        (MORRIS | {"style": "lorry"}, "style"),
        (MORRIS | {"spare": 1.2}, "spare"),
        (BIKE | {"turn": 30}, "turn"),
    ],
)
def test_car_or_bicycle_that_cannot_be_is_refused(thing: dict[str, Any], why: str) -> None:
    with pytest.raises(ValidationError, match=why):
        yard(thing)


@pytest.mark.parametrize("thing", [MORRIS, CAB, BIKE])
def test_camera_does_not_go_into_a_car_or_bicycle(thing: dict[str, Any]) -> None:
    """US-3.3: камера в машине или велосипеде — отказ, как с любым предметом сцены."""
    made = yard(thing, states={"photo": WET})
    x, z = thing["at"]
    into = camera([x, 0.4, z + 6], [x, 0.4, z], look=[x, 0.4, z - 3])  # выше земли больше clear_m, ниже руля
    found = collide(into, 30, 60, boxes(made, "photo", FIGURE), CLEAR)
    assert found is not None and thing["id"] in found.what


def test_car_and_bicycle_stand_on_their_base() -> None:
    """Кэб на мостовой стоит на её верхе, а не висит над ней на высоту бордюра."""
    on_road = spread(parts_of(yard(CAB | {"base": -0.12}, states={"photo": WET}), "cab"))
    assert on_road[1] == pytest.approx(-0.12) and on_road[4] == pytest.approx(spread(car_parts(CAB))[4] - 0.12)
    assert spread(parts_of(yard(BIKE | {"base": -0.12}, states={"photo": WET}), "bike"))[1] == pytest.approx(-0.12)


# ------------------------------------------------------------------------------------------------------------- дождь


def test_rain_goes_into_the_scene_only_when_it_rains(tmp_path: Path) -> None:
    """US-2.1, US-2.2: картинка с дождём несёт его настройки; мокрая без дождя (снимок Киры: дождь кончился) — без них,
    и её сцена та же, что до дождя."""
    states = {"night": WET | {"time": "night", "rain": True}, "photo": WET}
    night = scene(assemble(yard(states=states), "night", parts(tmp_path), SHORTS).data)
    photo = scene(assemble(yard(states=states), "photo", parts(tmp_path), SHORTS).data)
    assert night["rain"] == SHORTS.weather.rain.model_dump(mode="json")
    assert "rain" not in photo and photo["wet"] == night["wet"]


@pytest.mark.parametrize(
    ("state", "why"),
    [
        ({"time": "night", "rain": True, "snow": {"lying": False}}, "состояние s: дождь на сухой земле"),
        (WET | {"rain": True, "snow": {"lying": False, "falling": True}}, "состояние s: дождь со снегом"),
    ],
)
def test_rain_that_cannot_be_is_refused(state: dict[str, Any], why: str) -> None:
    """Граничные случаи ТЗ: дождь идёт, а земля сухая, — так не бывает; снег с дождём — за рамками ТЗ."""
    with pytest.raises(ValidationError, match=why):
        yard(states={"s": state})


# ------------------------------------------------------------------------------------- комната, лампа и штора


ROOM: dict[str, Any] = {
    "id": "study",
    "kind": "room",
    "x": [0, 6],
    "depth": 5.6,
    "height": 7,
    "ceiling": 3.1,
    "wall": 0.3,
    "tone": 0.4,
    "inside": 0.6,
    "floor": 0.35,
    "window": {"x": [2.3, 3.7], "y": [0.8, 2.6], "blind": True},
}
READING = {"id": "reading", "kind": "table-lamp", "at": [3, -4.5], "base": 0.5, "bulb": 1.0}
ROOM_STATES = {"night": {"time": "night", "lit": ["reading"], "snow": {"lying": False}}}


def study(*extra: dict[str, Any], room: dict[str, Any] = ROOM) -> Book:
    return Book.model_validate({"objects": [room, READING, *extra], "states": ROOM_STATES})


def test_room_wall_on_the_street_is_cut_by_its_window_and_the_blind_closes_it() -> None:
    """ФТ-1, US-1.4: стена на улицу — кусками вокруг окна; штора — ровно в проёме, у его внутреннего края; над
    потолком дом сплошной."""
    room = parts_of(study(), "study")
    (wx0, wx1), (sill, top) = ROOM["window"]["x"], ROOM["window"]["y"]
    inner = -ROOM["wall"]
    assert room["blind"][:2] == (wx0, sill) and room["blind"][3:5] == (wx1, top), "штора — на весь проём, не больше"
    assert room["blind"][2] == inner, "штора — у внутреннего края проёма"
    assert room["front-left"][3] == wx0 and room["front-right"][0] == wx1
    assert room["front-below"][4] == sill and room["front-above"][1] == top
    assert room["upper"][1] == ROOM["ceiling"] and room["upper"][4] == ROOM["height"]
    assert room["back"][2] == -ROOM["depth"], "задняя стена — на глубине дома"
    assert "blind" not in parts_of(study(room=ROOM | {"window": {"x": [2.3, 3.7], "y": [0.8, 2.6]}}), "study")


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"window": {"x": [0.1, 1.5], "y": [0.8, 2.6]}}, "окно .* не внутри стены"),
        ({"window": {"x": [2.3, 3.7], "y": [0.8, 3.2]}}, "окно .* не внутри стены"),
        ({"window": {"x": [3.7, 2.3], "y": [0.8, 2.6]}}, "окно x"),
        ({"ceiling": 7}, "потолок 7 не ниже дома 7"),
        ({"wall": 3}, "не оставляют комнаты"),
    ],
)
def test_room_that_cannot_be_is_refused(change: dict[str, Any], why: str) -> None:
    with pytest.raises(ValidationError, match=why):
        study(room=ROOM | change)


def test_camera_stands_in_the_empty_room_but_not_in_its_walls() -> None:
    """US-2.2: в пустой комнате камера стоит; в стену заходить ей нельзя."""
    made = study()
    inside = camera([0.8, 1.6, -0.9], [1.0, 1.6, -1.2], look=[3, 1, -4])
    assert collide(inside, 30, 60, boxes(made, "night", FIGURE), CLEAR) is None
    through = camera([3, 1.6, -2], [-1, 1.6, -2], look=[-3, 1.6, -2])
    found = collide(through, 30, 60, boxes(made, "night", FIGURE), CLEAR)
    assert found is not None and "study" in found.what


def test_table_lamp_burns_when_lit_and_carries_its_light(tmp_path: Path) -> None:
    """ФТ-3: лампа — огонь картинки; свет её — из настроек, а штора — тона из настроек; без них сцена прежняя."""
    entry = {thing["id"]: thing for thing in scene(assemble(study(), "night", parts(tmp_path), SHORTS).data)["objects"]}
    assert entry["reading"]["lit"] is True
    assert entry["reading"]["light"] == SHORTS.room.lamp.model_dump(mode="json")
    assert entry["study"]["cloth"] == SHORTS.room.blind
    dark = Book.model_validate({"objects": [ROOM, READING], "states": {"night": ROOM_STATES["night"] | {"lit": []}}})
    entry = {thing["id"]: thing for thing in scene(assemble(dark, "night", parts(tmp_path), SHORTS).data)["objects"]}
    assert entry["reading"]["lit"] is False
    plain = ROOM | {"window": {"x": [2.3, 3.7], "y": [0.8, 2.6]}}
    bare = Book.model_validate({"objects": [plain], "states": ROOM_STATES | {"night": {"time": "night"}}})
    assert "cloth" not in scene(assemble(bare, "night", parts(tmp_path), SHORTS).data)["objects"][0]


def test_table_lamp_has_its_bulb_under_the_shade() -> None:
    """Лампочка — на bulb; колпак над ней узкий: сбоку она открыта."""
    lamp = parts_of(study(), "reading")
    bulb, shade, foot = lamp["bulb"], lamp["shade"], lamp["foot"]
    assert (bulb[1] + bulb[4]) / 2 == pytest.approx(READING["bulb"])
    assert shade[1] > bulb[4], "колпак — над лампочкой, а не вокруг неё"
    assert foot[1] == READING["base"], "стоит на столике"
    with pytest.raises(ValidationError, match="не над подставкой"):
        study(READING | {"id": "low", "bulb": 0.52})
