"""Раскадровка: места в сценарии и планы во времени (US-1.2, US-1.3; ФТ-1, ФТ-2)."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from detective.config import Config, GraphicsConfig, load
from detective.errors import DetectiveError
from detective.graphics.episode import Episode, Place, PlaceError, Span, find, read_episode
from detective.graphics.look import Look
from detective.graphics.plans import Plan, place
from detective.graphics.storyboard import (
    LIMITS,
    Board,
    Cue,
    EvidenceEntry,
    EvidenceSpot,
    InventoryLine,
    Limits,
    PictureEntry,
    Storyboard,
    load_storyboard,
)
from detective.sound.score import load_score
from detective.voicing.script import parse
from detective.voicing.timing import WORD
from fakes import REPO

SETTINGS = load(REPO / "tools/config.yaml", Config)
CONFIG: GraphicsConfig = SETTINGS.graphics
TICK_S = SETTINGS.sound.clock_period_s  # шаг часов
FPS = CONFIG.frame.fps
WORD_S = 0.5  # столько звучит слово
GAP_S = 0.5  # столько молчат между репликами
SCENE_S = 1.5  # и между сценами
PICTURE = {"view": "picture", "picture": "hall"}
TALK = [("ANN", "It was a dark night. Nobody came."), ("*", "A knock."), ("BEN", "Who is there?"), ("ANN", "Nobody.")]


def told(*scenes: list[tuple[str, str]], word_s: float = WORD_S, pauses: Mapping[str, float] | None = None) -> Episode:
    """Время серии: каждое слово звучит word_s; роль «*» — ремарка, она длится свою паузу из pauses или GAP_S."""
    out: list[dict[str, Any]] = []
    at = 0.0
    for number, lines in enumerate(scenes, start=1):
        start, events = at, []
        for who, text in lines:
            if who == "*":
                pause = (pauses or {}).get(text, GAP_S)
                events.append({"kind": "remark", "text": text, "start_s": at, "end_s": at + pause})
                at += pause
                continue
            words = []
            for match in WORD.finditer(text):
                words.append({"text": match[0], "start_s": at, "end_s": at + word_s})
                at += word_s
            events.append(
                {"kind": "line", "role": who, "text": text, "words": words, "end_s": at, "start_s": words[0]["start_s"]}
            )
            at += GAP_S
        out.append({"number": number, "title": f"Scene {number}", "start_s": start, "end_s": at, "events": events})
        at += SCENE_S
    return read_episode({"duration_s": at, "scenes": out})


def board(*shots: dict[str, Any], scene: int = 1, hall: dict[str, Any] | None = None) -> Storyboard:
    """hall — что ещё известно о единственной картинке."""
    return Storyboard(
        boards={scene: Board.model_validate(list(shots)).root},
        pictures={"hall": PictureEntry.model_validate({"about": "Прихожая", **(hall or {})})},
        inventory={1: InventoryLine(text="The body"), 2: InventoryLine(text="Glass", evidence="glass")},
        evidence={
            "glass": EvidenceEntry(),
            "table": EvidenceEntry(
                spots={"book": EvidenceSpot(circle=(1, 1, 1, 1)), "money": EvidenceSpot(tick=(1, 1))}
            ),
        },
        look=Look(style="Ink.", like="", people={"lazar": "a detective"}, places={"attic": "an attic"}, things={}),
        limits=load(REPO / LIMITS, Limits),
    )


def shot(name: str, at: Any, *cues: dict[str, Any], show: dict[str, Any] = PICTURE) -> dict[str, Any]:
    return {"name": name, "at": at, "show": show, "cues": list(cues)}


def plans(episode: Episode, *shots: dict[str, Any]) -> tuple[Plan, ...]:
    return place(episode, board(*shots), CONFIG)[0].plans


def refusal(*shots: dict[str, Any], episode: Episode | None = None) -> str:
    with pytest.raises(DetectiveError) as caught:
        plans(episode or told(TALK), *shots)
    return str(caught.value)


# --------------------------------------------------------------------------------------------- места


def test_quote_is_found_by_its_words_whatever_the_signs_and_letters() -> None:
    scene = told([("ANN", "I ducked. “He’s alive,” she said.")]).scenes[0]
    assert find(scene, Place(quote="i ducked")) == Span(0.0, 1.0)
    assert find(scene, Place(quote="he's alive")) == Span(1.0, 2.0)


def test_quote_is_whole_words() -> None:
    with pytest.raises(PlaceError, match="нет слов «duck»"):
        find(told([("ANN", "I ducked.")]).scenes[0], Place(quote="duck"))


def test_quote_does_not_run_over_to_the_next_paragraph() -> None:
    with pytest.raises(PlaceError, match="нет слов"):
        find(told(TALK).scenes[0], Place(quote="there nobody"))


def test_remark_is_its_silence_and_its_end_can_be_asked() -> None:
    scene = told(TALK).scenes[0]
    start = find(scene, Place(remark="A knock.")).start_s
    assert find(scene, Place(remark="A knock.")) == Span(start, start + GAP_S)
    assert find(scene, Place(remark="A knock.", edge="end", plus_s=-0.1)).start_s == pytest.approx(start + GAP_S - 0.1)


def test_quote_met_twice_is_refused_with_the_list_and_told_apart_by_role_or_number() -> None:
    scene = told([("ANN", "He was alive."), ("BEN", "He was alive."), ("ANN", "He was alive.")]).scenes[0]
    with pytest.raises(PlaceError, match=r"таких мест 3: ANN на 0:00\.0; BEN на 0:02\.0; ANN на 0:04\.0"):
        find(scene, Place(quote="He was alive"))
    assert find(scene, Place(quote="He was alive", role="BEN")).start_s == 2.0
    assert find(scene, Place(quote="He was alive", nth=3)).start_s == 4.0
    assert find(scene, Place(quote="He was alive", role="ANN", nth=2)).start_s == 4.0
    with pytest.raises(PlaceError, match="таких мест 1, а нужно 2-е"):
        find(scene, Place(quote="He was alive", role="BEN", nth=2))


def test_place_in_another_scene_is_not_found() -> None:
    episode = told(TALK, [("BEN", "Morning came.")])
    with pytest.raises(PlaceError, match="в сцене 1 нет слов"):
        find(episode.scenes[0], Place(quote="Morning came"))


@pytest.mark.parametrize(
    "place",
    [{}, {"quote": "a", "remark": "b"}, {"remark": "b", "role": "ANN"}, {"start": True, "plus_s": 1}, {"quote": "…"}],
)
def test_place_that_makes_no_sense_is_refused(place: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Place.model_validate(place)


# --------------------------------------------------------------------------------------------- планы


def test_plans_follow_one_another_without_gaps_to_the_next_scene() -> None:
    episode = told([("ANN", "One two three four.")], TALK, [("BEN", "Morning came.")])
    made = place(episode, board(shot("a", "start"), shot("b", "Nobody came"), scene=2), CONFIG)[0]

    start, end = (round(scene.start_s * FPS) for scene in episode.scenes[1:])
    assert (made.start, made.start + made.length) == (start, end)
    first, second = made.plans
    assert (first.start, first.start + first.length, second.start + second.length) == (start, second.start, end)
    assert second.start == start + round(5 * WORD_S * FPS)


def test_last_plan_of_the_last_scene_lasts_to_the_end_of_the_episode() -> None:
    episode = told(TALK)
    (only,) = plans(episode, shot("a", "start"))
    assert only.length == round(episode.duration_s * FPS)


def test_plans_move_with_the_words_they_are_tied_to() -> None:
    """US-1.2: реплику переозвучили, и она стала длиннее; раскадровку править не пришлось."""
    shots = shot("a", "start"), shot("b", "Who is there", {"at": "there", "flash": [0.5, 0.5]})
    before, after = plans(told(TALK), *shots), plans(told(TALK, word_s=1.0), *shots)

    assert [p.start for p in before] == [0, round(4.5 * FPS)]
    assert [p.start for p in after] == [0, round(8 * FPS)]
    assert (before[1].events[0].start, after[1].events[0].start) == (round(1.0 * FPS), round(2.0 * FPS))


def test_frames_do_not_drift_over_the_episode() -> None:
    """Границы округляются от начала серии: ошибка не копится."""
    words = " ".join(f"w{i}" for i in range(60))
    episode = told([("ANN", words)], word_s=1.0123)
    made = plans(episode, shot("s0", "start"), *(shot(f"s{i}", f"w{i}") for i in range(1, 60)))
    assert all(p.start == round(1.0123 * i * FPS) for i, p in enumerate(made))


def test_event_stays_inside_its_plan_and_a_line_is_written_while_it_is_said() -> None:
    show = {"view": "inventory"}
    (first, _) = plans(
        told(TALK),
        shot("a", "start", {"at": "It was a dark", "write": 1}, {"at": "Nobody came", "write": 2}, show=show),
        shot("b", {"remark": "A knock."}),
    )
    spans = [(e.start, e.end) for e in first.events]
    assert spans == [(0, 2 * FPS), (round(2.5 * FPS), round(3.5 * FPS))]

    late = {"at": {"quote": "came", "edge": "end", "plus_s": 0.4}, "flash": [0.5, 0.5]}  # гаснет дольше, чем идёт план
    (first, _) = plans(told(TALK), shot("a", "start", late), shot("b", {"remark": "A knock.", "edge": "end"}))
    assert first.events[0].end == first.length


def test_picture_fades_for_as_long_as_the_config_says() -> None:
    (first,) = plans(told(TALK), shot("a", "start", {"at": "Nobody came", "fade": "out"}))
    (fade,) = first.events
    assert fade.cue.action == ("fade", "out")
    assert fade.end - fade.start == round(CONFIG.effects.fade_s * FPS)


# -------------------------------------------------------------------------------------------- отказы


def test_board_that_does_not_open_the_scene_is_refused() -> None:
    assert "план 1.1 a: с начала сцены (start) идёт первый план" in refusal(shot("a", "Nobody came"))
    assert "план 1.2 b: с начала сцены (start)" in refusal(shot("a", "start"), shot("b", "start"))


def test_every_plan_whose_words_are_gone_is_named() -> None:
    """Сценарий поправили — отказ называет все планы, чьи слова исчезли."""
    text = refusal(shot("a", "start"), shot("b", "Somebody came"), shot("c", {"remark": "A bang."}))
    assert "план 1.2 b: в сцене 1 нет слов «Somebody came»" in text
    assert "план 1.3 c: в сцене 1 нет ремарки «A bang.»" in text


def test_ambiguous_place_is_refused() -> None:
    assert "таких мест 2" in refusal(shot("a", "start"), shot("b", "Nobody"))


def test_plans_out_of_order_repeated_or_too_short_are_refused() -> None:
    later = refusal(shot("a", "start"), shot("b", "Who is"), shot("c", "dark night"))
    assert "план 1.2 b: начинается на 0:04.5 — позже, чем следующий за ним на 0:01.5" in later
    assert "короче 1 с" in refusal(shot("a", "start"), shot("b", "dark"), shot("c", "dark"))
    assert "такое имя" in refusal(shot("a", "start"), shot("a", "Nobody came"))


def test_plan_exactly_as_long_as_the_shortest_allowed_is_taken() -> None:
    """План ровно в секунду выходил «короче 1 с»: 4,1 − 3,1 в двоичных дробях — 0,9999999999999996."""
    assert 4.1 - 3.1 < 1 == CONFIG.shots.min_s
    middle = shot("b", {"quote": "Nobody came", "plus_s": 0.6})  # 3,1 с
    last = shot("c", {"quote": "Who is there", "plus_s": -0.4})  # 4,1 с
    assert plans(told(TALK), shot("a", "start"), middle, last)[1].length == FPS


@pytest.mark.parametrize("cue", [{"circle": "book"}, {"tick": "money"}])
def test_red_does_not_come_before_its_words(cue: dict[str, Any]) -> None:
    """Обводка раньше слов выдаёт разгадку; галочка тушью — не красная, ей раньше можно."""
    show = {"view": "inventory", "full": "table"}
    early = shot("a", "start", {"at": {"quote": "Nobody came", "plus_s": -0.2}, **cue}, show=show)
    if "circle" in cue:
        assert "раньше своих слов (-0.2 с): красное выдаёт разгадку" in refusal(early)
    else:
        assert len(plans(told(TALK), early)[0].events) == 1


def test_more_faces_than_the_page_can_smudge_are_refused() -> None:
    made = board(shot("a", "start"), hall={"take": 1, "faces": [{"at": [0.5, 0.5], "size": [0.1, 0.1]}] * 13})
    with pytest.raises(DetectiveError, match="на картинке hall лиц 13, а затушевать можно 12"):
        place(told(TALK), made, CONFIG)


def test_event_is_settled_by_what_is_set() -> None:
    """Отпечаток плана берёт событие так, как его задали: новое поле событий не снимает отметки сверенных планов."""
    cue = Cue.model_validate({"at": "It was", "circle": "door"})
    assert cue.settled == {"at": {"quote": "It was"}, "circle": "door"}
    nth = Cue.model_validate({"at": {"quote": "It was", "nth": 2}, "circle": "door"})
    assert nth.settled == {"at": {"quote": "It was", "nth": 2}, "circle": "door"}


def test_event_outside_its_plan_or_out_of_order_is_refused() -> None:
    flash = [0.5, 0.5]
    assert "не внутри плана" in refusal(shot("a", "start", {"at": "Who", "flash": flash}), shot("b", "Nobody came"))
    out_of_order = {"at": "night", "flash": flash}, {"at": "dark", "flash": flash}
    assert "раньше предыдущего" in refusal(shot("a", "start", *out_of_order))
    assert "а не к началу сцены" in refusal(shot("a", "start", {"at": "start", "flash": flash}))


@pytest.mark.parametrize(
    ("show", "cue", "why"),
    [
        ({"view": "picture", "picture": "attic"}, {}, "нет картинки attic"),
        ({"view": "inventory", "written": [9]}, {}, "нет строки 9"),
        ({"view": "inventory", "written": [1]}, {"write": 1}, "строка 1 пишется не один раз"),
        ({"view": "inventory"}, {}, "ни строки, ни улики"),
        ({"view": "inventory", "full": "knife"}, {}, "улику knife рисовать не умеем"),
        ({"view": "inventory", "full": "table"}, {"circle": "cat"}, "нечего обвести: cat"),
        ({"view": "inventory", "full": "table"}, {"circle": "money"}, "нечего обвести: money"),
        ({"view": "inventory", "full": "table"}, {"tick": "book"}, "нечего отметить: book"),
        ({"view": "inventory", "full": "table"}, {"write": 1}, "строк описи не пишут"),
        ({"view": "inventory", "written": [1]}, {"circle": "book"}, "на улике во весь кадр"),
        (PICTURE, {"write": 1}, "у вида picture не бывает события write"),
        ({"view": "title", "title": "End"}, {"flash": [0, 0]}, "у вида title не бывает события flash"),
        ({"view": "title", "title": "End"}, {"fade": "out"}, "у вида title не бывает события fade"),
    ],
)
def test_reference_to_nothing_is_refused(show: dict[str, Any], cue: dict[str, Any], why: str) -> None:
    """ФТ-2: все ссылки на картинки, строки и улики верны."""
    cues = [{"at": "Nobody came", **cue}] if cue else []
    assert why in refusal(shot("a", "start", *cues, show=show))


FACES = [{"at": [0.5, 0.2], "size": [0.05, 0.1]}]


@pytest.mark.parametrize(
    ("hall", "fits"),
    [
        ({"draw": "{lazar} in {attic}"}, True),  # дубль ещё не выбран
        ({"draw": "{lazar} in {attic}", "take": 1}, False),
        ({"draw": "{lazar} in {attic}", "take": 1, "faces": FACES}, True),
        ({"draw": "{lazar} in {attic}", "take": 1, "faces": "none"}, True),
        ({"draw": "{attic}, empty", "take": 1}, True),
        ({"take": 1}, False),  # кто на картинке, неизвестно
    ],
)
@pytest.mark.parametrize("show", [PICTURE, {"view": "inventory", "written": [3]}])
def test_people_on_the_picture_need_their_faces_marked(show: dict[str, Any], hall: dict[str, Any], fits: bool) -> None:
    """ФТ-6: неотмеченное лицо осталось бы узнаваемым."""
    made = board(shot("a", "start", show=show), hall=hall)
    made.inventory[3] = InventoryLine(text="The hall", picture="hall", crop=(0, 0, 1, 1))
    if fits:
        place(told(TALK), made, CONFIG)
        return
    with pytest.raises(DetectiveError, match="на картинке hall люди, а лица не отмечены"):
        place(told(TALK), made, CONFIG)


def test_unknown_name_in_the_description_is_refused() -> None:
    made = board(shot("a", "start"), hall={"draw": "{watson} in {attic}"})
    with pytest.raises(DetectiveError, match="у картинки hall нет примет: watson"):
        place(told(TALK), made, CONFIG)


@pytest.mark.parametrize(
    "broken",
    [
        {"name": "Not A Name", "at": "start", "show": PICTURE},
        {"name": "a", "at": "start", "show": {"view": "dance"}},
        {"name": "a", "at": "start", "show": {**PICTURE, "zoom": [0.9, 1.1]}},
        {"name": "a", "at": "start", "show": PICTURE, "cues": [{"at": "x"}]},
        {"name": "a", "at": "start", "show": PICTURE, "cues": [{"at": "x", "write": 1, "tick": "y"}]},
        {"name": "a", "at": "start", "show": {"view": "inventory", "written": [1], "full": "table"}},
    ],
)
def test_board_out_of_form_is_refused(broken: dict[str, Any], tmp_path: Path) -> None:
    file = tmp_path / "cases/c/shots/scene-01.yaml"
    file.parent.mkdir(parents=True)
    file.write_text(yaml.safe_dump([broken]), encoding="utf-8")
    with pytest.raises(DetectiveError, match=r"scene-01\.yaml не по форме"):
        load_storyboard(REPO, tmp_path / "cases/c", [1])


def test_scene_without_a_board_is_refused(tmp_path: Path) -> None:
    with pytest.raises(DetectiveError, match="нет раскадровки сцен 1, 2"):
        load_storyboard(REPO, tmp_path, [1, 2])


# ---------------------------------------------------------------------------------- настоящие дела


@pytest.mark.parametrize("folder", sorted((REPO / "cases").glob("*/shots")), ids=lambda folder: folder.parent.name)
def test_boards_of_the_real_cases_fit_their_scripts(folder: Path) -> None:
    """Слова и ссылки раскадровок, лежащих в проекте, есть в их сценариях. Паузы по ремаркам — из sound.yaml дела,
    как в настоящей сборке звука: без них план на ремарке выходит короче, чем в серии."""
    case = folder.parent
    scenes = []
    for scene in parse((case / "SCRIPT-EN.md").read_text(encoding="utf-8"), "SCRIPT-EN.md"):
        lines: list[tuple[str, str]] = []
        for line in scene.lines:
            lines += [("*", remark) for remark in line.remarks] + [(line.role, line.text)]
        scenes.append(lines + [("*", remark) for remark in scene.tail])
    numbers = sorted(int(file.stem.removeprefix("scene-")) for file in folder.glob("scene-*.yaml"))

    place(told(*scenes, pauses=load_score(case).pauses), load_storyboard(REPO, case, numbers), CONFIG)
