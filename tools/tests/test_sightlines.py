"""Сводка загадки боковым разрезом с линиями взгляда (`docs/ARCHIVE/TZ-sightlines.md`): разрез и линии в scene.yaml,
обрыв линии по предметам сцены, чертёж для страницы, сроки линий и обводок на плане сводки, отпечаток сверки."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from detective.config import Config, load
from detective.errors import DetectiveError
from detective.graphics.scenery import Block, Book, Sight, _Scene, load_scene, parts, section, sight
from fakes import REPO, write
from test_short_scene import CIRCLED, CONFIG, FPS, PAPER_CUE, Puzzle, summarised

FIGURE = (CONFIG.shorts.scene.figure.width, CONFIG.shorts.scene.figure.depth)
SIGHT_S = 0.2  # линия взгляда тестовой загадки: подставная реплика коротка
# Козырёк над дверью дома из сцены-образца (дом x 0…6, проём двери x 1…2 до 2,4 м, ниша 0,2 м), взломщик в нише,
# свидетель высоко напротив — на подоконнике — и свидетель внизу.
CANOPY = {"id": "canopy", "kind": "box", "box": [[0.5, 2.5, 0], [2.5, 2.6, 1.5]], "tone": 0.2}
THIEF = {"id": "thief", "kind": "figure", "silhouette": "kira", "at": [1.5, -0.1], "height": 1.7, "hidden": True}
HIGH = {"id": "high", "kind": "figure", "silhouette": "kira", "at": [1.5, 6], "base": 6, "height": 1, "turn": 180}
LOW = {"id": "low", "kind": "figure", "silhouette": "kira", "at": [1.5, 5], "height": 1.6, "turn": 180}
HIGH_LINE = {"who": "high", "eye": [1.5, 6.8, 6], "whom": "thief", "at": [1.5, 1.5, -0.1], "stops": "canopy"}
LOW_LINE = {"who": "low", "eye": [1.5, 1.4, 5], "whom": "thief", "at": [1.5, 1.5, -0.1]}
CUT = {"x": 1.5, "z": [-1, 7], "y": [-0.5, 7.5], "beyond": ["lamp"]}
SECTION = {"state": "night", "section": CUT, "sights": [HIGH_LINE, LOW_LINE]}
NIGHT = CIRCLED["states"]["night"]["show"]
SECTIONED: dict[str, Any] = CIRCLED | {
    "objects": [*CIRCLED["objects"], CANOPY, THIEF, HIGH | {"hidden": True}, LOW | {"hidden": True}],
    "states": CIRCLED["states"] | {"night": CIRCLED["states"]["night"] | {"show": [*NIGHT, "thief", "high", "low"]}},
    "summary": SECTION,
}
ALONG = {"from": {"at": [-6, 2, 3], "look": [3, 1.5, 3], "fov": 50}}  # камера вдоль улицы, к +x


def book(scene: dict[str, Any] = SECTIONED) -> Book:
    return _Scene.model_validate(scene).root


def with_summary(**summary: Any) -> dict[str, Any]:
    return SECTIONED | {"summary": SECTION | summary}


@pytest.mark.parametrize(
    ("summary", "why"),
    [
        ({"trails": {"steps": {"at": 1.0, "label": [2, 0, 4]}}}, "разрез и схема на земле"),
        ({"sights": []}, "разрез без линий взгляда"),
        ({"section": None}, r"линии взгляда — только у разреза"),
        ({"sights": [HIGH_LINE | {"who": "house"}]}, "линия house → thief — house не фигурка"),
        ({"sights": [HIGH_LINE | {"whom": "ghost"}]}, "линия high → ghost — нет предмета ghost"),
        ({"sights": [HIGH_LINE | {"stops": "roof"}]}, "линия high → thief, преграда — нет предмета roof"),
        ({"section": CUT | {"beyond": ["nothing"]}}, "предмет за разрезом — нет предмета nothing"),
        ({"section": CUT | {"z": [7, -1]}}, "окно разреза по z — 7 не меньше -1"),
        ({"state": "dawn"}, "линия high → thief — high в состоянии dawn не видно"),
    ],
    ids=[
        *("with-ground", "no-lines", "lines-without-cut", "not-figure", "no-whom"),
        *("no-stop", "beyond", "window", "unseen"),
    ],
)
def test_section_of_a_summary_is_checked(summary: dict[str, Any], why: str) -> None:
    """ФТ-1, граничные случаи: разрез — без схемы на земле и с линиями; всё, на что он ссылается, есть и видно."""
    with pytest.raises(ValueError, match=why):
        book(with_summary(**summary))


def test_sight_stops_at_the_first_thing_on_its_way_and_as_written() -> None:
    """ФТ-3, US-1.2: из окна линия входит в козырёк сверху и обрывается там; снизу проходит под ним до головы."""
    scene = book()
    high, low = (Sight.model_validate(line) for line in (HIGH_LINE, LOW_LINE))
    seen = sight(scene, high, FIGURE)
    assert seen.stop == "canopy"
    t = (6.8 - 2.6) / (6.8 - 1.5)  # линия входит в верх козырька, y = 2,6
    assert seen.end == pytest.approx((1.5, 2.6, 6 + (-0.1 - 6) * t))
    assert sight(scene, low, FIGURE) == type(seen)((1.5, 1.5, -0.1), None)


@pytest.mark.parametrize(
    ("line", "why"),
    [
        (HIGH_LINE | {"stops": None}, r"обрывается у canopy в \(1\.50, 2\.60, 1\.17\), а в scene\.yaml — проходит"),
        (LOW_LINE | {"stops": "canopy"}, "по предметам сцены проходит, а в scene.yaml — обрывается у canopy"),
        (HIGH_LINE | {"stops": "house"}, "обрывается у canopy .*, а в scene.yaml — обрывается у house"),
        (HIGH_LINE | {"eye": [1.5, 8, 6]}, r"точка \(1\.50, 8\.00, 6\.00\) не на фигурке high"),
        (LOW_LINE | {"at": [1.5, 1.9, -0.1]}, r"точка \(1\.50, 1\.90, -0\.10\) не на фигурке thief"),
    ],
    ids=["stops-unwritten", "passes-but-written", "other-stop", "eye-in-the-air", "aim-in-the-air"],
)
def test_sight_that_differs_from_the_scene_is_refused(line: dict[str, Any], why: str) -> None:
    """US-1.3: сводка не может разойтись с делом — где линия обрывается, решают предметы сцены, а не запись."""
    with pytest.raises(DetectiveError, match=why):
        sight(book(), Sight.model_validate(line), FIGURE)


def test_section_is_cut_from_the_things_of_the_scene() -> None:
    """ФТ-2: сечения — части, которые плоскость рассекает, кроме фигурок; за разрезом — части предмета целиком;
    фигурки — где стоят и какого роста; линии — от глаз до конца."""
    made = section(book(), FIGURE, -1)
    assert made["frame"] == {"z": [-1, 7], "y": [-0.5, 7.5]} and made["facing"] == -1
    cuts = made["cuts"]
    assert [0, 2.5, 1.5, 2.6] in cuts  # козырёк
    assert [-4, 0, -0.2, 5] in cuts  # тело дома за нишей; стена над дверью — от верха проёма
    assert [-0.2, 2.4, 0, 5] in cuts
    assert not any(cut[1] == 0 and cut[0] == -0.2 and cut[3] == 2.4 for cut in cuts), "проём двери не рассечён"
    (lamp,) = (thing for thing in book().objects if thing.id == "lamp")
    assert made["beyond"] == [[box[2], box[1], box[5], box[4]] for box in parts(lamp, FIGURE).values()]
    assert {figure["id"]: (figure["z"], figure["base"], figure["height"]) for figure in made["figures"]} == {
        "kira": (2, 0, 1.7),
        "thief": (-0.1, 0, 1.7),
        "high": (6, 6, 1),
        "low": (5, 0, 1.6),
    }
    assert [(line["who"], line["stop"]) for line in made["sights"]] == [("high", "canopy"), ("low", None)]
    assert made["sights"][1]["to"] == [1.5, 1.5, -0.1]


def test_canopy_of_the_second_puzzle_hides_the_head_from_the_window_only() -> None:
    """КУ-2: по самой сцене «Кто видел лицо» линия миссис Холлис упирается в козырёк, а линия Алфи проходит под его
    кромкой ниже её низа не меньше чем на полметра."""
    scene = load_scene(REPO / "shorts/02-canopy")
    assert scene is not None and scene.summary is not None
    hollis, alfie = scene.summary.sights
    assert sight(scene, hollis, FIGURE).stop == "canopy"
    assert sight(scene, alfie, FIGURE).stop is None
    things = {thing.id: thing for thing in scene.objects}
    edge, canopy = things["canopy-edge"], things["canopy"]
    assert isinstance(edge, Block) and isinstance(canopy, Block)
    front, bottom = edge.box[1][2], canopy.box[0][1]
    (_, ay, az), (_, by, bz) = alfie.eye, alfie.at
    under = ay + (by - ay) * (front - az) / (bz - az)  # высота линии Алфи над тротуаром у кромки козырька
    assert bottom - under >= 0.5


@pytest.fixture
def puzzle(tmp_path: Path) -> Puzzle:
    return Puzzle(tmp_path)


def plan_of(puzzle: Puzzle) -> dict[str, Any]:
    puzzle.graphics.draft(3)
    shot: dict[str, Any] = puzzle.job(3)["shots"][0]
    return shot


def sectioned(puzzle: Puzzle, camera: dict[str, Any] = ALONG, scene: dict[str, Any] = SECTIONED) -> None:
    summarised(puzzle, scene, PAPER_CUE)
    puzzle.change_settings("summary", sight_s=SIGHT_S)
    puzzle.board(3, {"show": {"view": "scene", "picture": "photo", "camera": camera}, "cues": [PAPER_CUE]})


def test_section_summary_draws_lines_one_after_another_then_circles(puzzle: Puzzle) -> None:
    """US-1.1, US-1.2, ФТ-4: в задании разрез из сцены с той стороны, куда смотрит камера; линии растут по очереди с
    конца бумаги, обводки — после них; черновик показывает начало и конец каждой линии; shots их печатает."""
    sectioned(puzzle)
    shot = plan_of(puzzle)
    view, summary = shot["view"], shot["view"]["summary"]
    (paper,) = [event for event in view["events"] if event["kind"] == "paper"]
    step = round(SIGHT_S * FPS)
    cut = summary["section"]
    assert cut["facing"] == 1 and cut["frame"] == {"z": [-1, 7], "y": [-0.5, 7.5]}
    assert [(line["start"], line["end"]) for line in cut["sights"]] == [
        (paper["end"], paper["end"] + step),
        (paper["end"] + step, paper["end"] + 2 * step),
    ]
    circles = summary["circles"]
    assert {circle["start"] for circle in circles} == {paper["end"] + 2 * step}
    look, grey = CONFIG.shorts.summary, CONFIG.shorts.comic.grey
    assert (summary["sight_px"], summary["stop_px"], summary["grey"]) == (look.sight_px, look.stop_px, grey)
    stills = {still["frame"] for still in shot["stills"]}
    assert {paper["end"], paper["end"] + step, paper["end"] + 2 * step} <= stills
    puzzle.said.clear()
    puzzle.graphics.shots(3)
    assert any("линия взгляда high — обрывается у canopy" in line for line in puzzle.said)
    assert any("линия взгляда low — проходит" in line for line in puzzle.said)


def test_section_is_seen_from_where_the_camera_looks(puzzle: Puzzle) -> None:
    """ФТ-9: разрез — с той же стороны, что улица до бумаги: камера к −x — z на чертеже идёт влево; камера поперёк
    улицы — отказ."""
    sectioned(puzzle, {"from": {"at": [9, 2, 3], "look": [0, 1.5, 3], "fov": 50}})
    assert plan_of(puzzle)["view"]["summary"]["section"]["facing"] == -1
    sectioned(puzzle, {"from": {"at": [3, 3, 9], "look": [3, 1, 0], "fov": 50}})
    with pytest.raises(DetectiveError, match="камера сводки смотрит не вдоль улицы"):
        puzzle.graphics.shots(3)


@pytest.mark.parametrize(
    ("scene", "settings", "why"),
    [
        (with_summary(sights=[HIGH_LINE | {"stops": None}, LOW_LINE]), {}, "обрывается у canopy .*— проходит"),
        (SECTIONED, {"read_s": 60}, "схему читают 60 с"),
    ],
    ids=["stop-differs", "no-time-to-read"],
)
def test_section_summary_that_breaks_its_rules_is_refused(
    puzzle: Puzzle, scene: dict[str, Any], settings: dict[str, Any], why: str
) -> None:
    """US-1.3, ФТ-4: обрыв не там, где записан, и линии, которым не хватает времени до чтения, — отказ shots."""
    sectioned(puzzle, scene=scene)
    if settings:
        puzzle.change_settings("summary", **settings)
    with pytest.raises(DetectiveError, match=why):
        puzzle.graphics.shots(3)


def test_ground_summary_keeps_its_task(puzzle: Puzzle) -> None:
    """ФТ-7: у сводки схемой на земле в задании нет ни разреза, ни вида линий — её отпечаток и кадры прежние."""
    ground = {"state": "night", "trails": {"steps": {"at": 1.0, "label": [2, 0, 4]}}}
    summarised(puzzle, CIRCLED | {"summary": ground}, PAPER_CUE)
    summary = plan_of(puzzle)["view"]["summary"]
    assert not {"section", "sight_px", "stop_px", "grey"} & set(summary)


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p.scene(with_summary(section=CUT | {"beyond": []})),
        lambda p: p.scene(with_summary(sights=[HIGH_LINE])),
        lambda p: p.change_settings("summary", sight_px=7),
    ],
    ids=["section", "lines", "look"],
)
def test_marks_of_the_summary_drop_when_its_section_changes(puzzle: Puzzle, change: Any) -> None:
    """ФТ-8: правка разреза, линий или их вида снимает отметку сверки плана сводки."""
    sectioned(puzzle)
    puzzle.graphics.draft(None)
    puzzle.graphics.accept("3.1")
    assert "3.1" not in puzzle.unaccepted()
    change(puzzle)
    assert "3.1" in puzzle.unaccepted()


def test_sight_settings_are_checked(tmp_path: Path) -> None:
    settings = yaml.safe_load((REPO / "tools/config.yaml").read_text(encoding="utf-8"))
    settings["shorts"]["summary"]["sight_s"] = 0
    write(tmp_path / "config.yaml", yaml.safe_dump(settings, allow_unicode=True))
    with pytest.raises(DetectiveError, match="sight_s"):
        load(tmp_path / "config.yaml", Config)
