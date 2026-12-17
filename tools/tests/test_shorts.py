"""Голос короткой загадки (`docs/TZ/shorts.md`, этап 1): работа `shorts/…`, её папки, цена, дубль отрывка и таймер."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from detective.config import Config, load
from detective.errors import DetectiveError
from detective.graphics.studio import Graphics
from detective.sound.score import load_score
from detective.voicing.montage import Countdown, _rest
from detective.voicing.script import parse
from detective.voicing.studio import check_timer
from detective.work import find_work
from fakes import ANN, CLOCK, LAST, NUDGE, QUESTION, REPO, SHORT, TIMER, TIMER_END, Project, short, write
from film import FakeGenerator, FakeRenderer

REAL = REPO / "shorts/01-broken-window"
ROUNDING = 0.002  # время в timeline.json — до тысячных


def refused(project: Project, match: str) -> None:
    with pytest.raises(DetectiveError, match=match):
        _ = project.studio


# ------------------------------------------------------------------------------------------------------- работа


def test_case_is_named_with_or_without_its_folder_and_short_with_it(tmp_path: Path) -> None:
    for folder in ("cases/x", "shorts/x"):
        (tmp_path / folder).mkdir(parents=True)

    case, same, puzzle = (find_work(tmp_path, text) for text in ("x", "cases/x", "shorts\\x"))

    assert case == same
    assert (case.short, case.folder, case.out) == (False, tmp_path / "cases/x", tmp_path / "out/x")
    assert (puzzle.short, puzzle.folder, puzzle.out) == (True, tmp_path / "shorts/x", tmp_path / "out/shorts/x")
    assert (case.label, puzzle.label) == ("cases/x", "shorts/x")


@pytest.mark.parametrize(
    "text", ["../x", "shorts/../x", "shorts/..", "cases/a/b", "series/x", "shorts/.x", "cases/shorts.", "shorts/x."]
)
def test_name_outside_cases_and_shorts_is_refused(tmp_path: Path, text: str) -> None:
    with pytest.raises(DetectiveError, match="не понял работу"):
        find_work(tmp_path, text)


@pytest.mark.parametrize("name", ["shorts", "Shorts", "SHORTS"])
def test_case_named_shorts_is_refused_its_sound_would_lie_among_the_shorts(tmp_path: Path, name: str) -> None:
    """В любом регистре: на NTFS out/Shorts — та же папка, что out/shorts (ревью 13.12.2026)."""
    (tmp_path / "cases" / name).mkdir(parents=True)
    with pytest.raises(DetectiveError, match="не может называться shorts"):
        find_work(tmp_path, name)


@pytest.mark.parametrize("text", ["x/", "cases/x/", "shorts/x/", "shorts\\x\\"])
def test_trailing_separator_from_tab_completion_is_ignored(tmp_path: Path, text: str) -> None:
    for folder in ("cases/x", "shorts/x"):
        (tmp_path / folder).mkdir(parents=True)
    assert find_work(tmp_path, text).name == "x"


def test_unknown_short_is_refused(tmp_path: Path) -> None:
    with pytest.raises(DetectiveError, match="нет загадки"):
        find_work(tmp_path, "shorts/none")


def test_case_and_short_of_one_name_keep_their_own_sound(tmp_path: Path) -> None:
    case, puzzle = Project(tmp_path), short(tmp_path)

    case.studio.voice(None)
    puzzle.studio.voice(None)

    assert case.out == tmp_path / "out/c"
    assert puzzle.out == tmp_path / "out/shorts/c"
    titles = {
        project.out: [s["title"] for s in json.loads((project.out / "timeline.json").read_text("utf-8"))["scenes"]]
        for project in (case, puzzle)
    }
    assert titles == {case.out: ["First", "Second"], puzzle.out: ["The Question", "The Answer"]}


# ------------------------------------------------------------------------------------------------------- US-1


def test_price_of_a_short_spends_nothing(tmp_path: Path) -> None:
    """US-1.1."""
    project = short(tmp_path)

    found = project.studio.estimate(None)

    assert (found.fragments, found.chars) == (3, len(ANN) + len(QUESTION) + len(NUDGE) + len(LAST))
    assert project.service.calls == []


def test_ten_seconds_of_the_timer_hold_only_the_nudge_four_seconds_before_their_end(tmp_path: Path) -> None:
    """US-1.2: звук загадки, время каждого слова; от начала первой ремарки таймера до конца второй — ровно таймер, в
    нём голос только раз — подгонялка за четыре секунды до конца; потом ответ."""
    project = short(tmp_path)

    project.studio.voice(None)

    told = json.loads((project.out / "timeline.json").read_text(encoding="utf-8"))
    events = [event for scene in told["scenes"] for event in scene["events"]]
    lines = [event for event in events if event["kind"] == "line"]
    question, nudge, answer = (next(e for e in lines if e["text"] == text) for text in (QUESTION, NUDGE, LAST))
    start, end = (next(e for e in events if e["kind"] == "remark" and e["text"] == text) for text in (TIMER, TIMER_END))
    margin = project.studio.config.voicing.pauses.margin_s
    assert all(line["words"] for line in lines)
    assert (
        start["start_s"] == question["end_s"]
        and start["end_s"] == nudge["start_s"]
        and end["start_s"] == nudge["end_s"]
    )
    assert abs(end["end_s"] - start["start_s"] - 10) <= ROUNDING, "отсчёт — ровно таймер"
    assert 6 - ROUNDING <= nudge["start_s"] - start["start_s"] <= 6 + 2 * margin + ROUNDING, (
        "подгонялка — за 4 с до конца"
    )
    assert answer["start_s"] > end["end_s"], "ответ — после нуля"
    assert (project.out / "episode.mp3").is_file()
    assert any("загадка — " in said for said in project.said)


def test_nudge_too_long_for_the_timer_is_refused(tmp_path: Path) -> None:
    """Подгонялка не помещается в оставшиеся секунды — отказ сборки: retake."""
    project = short(tmp_path, SHORT.replace(NUDGE, "Tick-tock, tick-tock. " * 12))
    with pytest.raises(DetectiveError, match="подгонялка не помещается в таймер"):
        project.studio.voice(None)


def test_retake_of_a_short_revoices_only_its_fragment_and_keeps_the_old_take(tmp_path: Path) -> None:
    """US-1.3."""
    project = short(tmp_path)
    project.studio.voice(None)
    project.service.calls.clear()

    project.studio.retake(2, 1)

    assert project.sent == [[LAST]]
    studio = project.studio
    turns = project.service.calls[0][0]
    assert studio.takes.numbers(turns) == [1, 2]
    assert studio.takes.chosen_number(turns) == 2


def test_picture_of_a_short_is_refused_its_pictures_are_drawn_by_code(tmp_path: Path) -> None:
    project = short(tmp_path)
    renderer, generator = FakeRenderer(project.root), FakeGenerator()
    graphics = Graphics(project.studio, lambda _: renderer, lambda _: generator, project.said.append)
    with pytest.raises(DetectiveError, match="рисует код"):
        graphics.picture(["window"], None)


# ------------------------------------------------------------------------------------------------------ таймер


def test_short_without_a_timer_is_refused(tmp_path: Path) -> None:
    refused(short(tmp_path, pauses={TIMER: 6}), "нет таймера")


@pytest.mark.parametrize("which", ["start", "end"])
def test_timer_remark_missing_from_the_script_is_refused(tmp_path: Path, which: str) -> None:
    refused(short(tmp_path, timer=CLOCK | {which: "A clock."}, pauses={TIMER: 6}), "нет в сценарии: A clock.")


def test_first_timer_remark_without_a_pause_is_refused(tmp_path: Path) -> None:
    refused(short(tmp_path, timer=CLOCK), "нет паузы, а нужна 6 с")


@pytest.mark.parametrize("seconds", [0, 4, 10])
def test_first_pause_other_than_the_timer_without_the_nudge_is_refused(tmp_path: Path, seconds: float) -> None:
    refused(short(tmp_path, timer=CLOCK, pauses={TIMER: seconds}), "а нужна 6 с: таймер 10 с, подгонялка — за 4 с")


def test_pause_of_the_second_timer_remark_is_refused_voice_counts_it(tmp_path: Path) -> None:
    refused(short(tmp_path, timer=CLOCK, pauses={TIMER: 6, TIMER_END: 4}), "её досчитывает voice")


def test_timer_not_after_the_question_is_refused(tmp_path: Path) -> None:
    script = SHORT.replace(f"**BEN.** {QUESTION}", "**BEN.** Somebody broke the window.")
    refused(short(tmp_path, script), "не после вопроса")


def test_line_between_the_question_and_the_timer_is_allowed(tmp_path: Path) -> None:
    script = SHORT.replace(f"*{TIMER}*", f"**ANN.** Think.\n\n*{TIMER}*")
    _ = short(tmp_path, script).studio


def test_question_of_an_earlier_scene_does_not_count_for_the_timer(tmp_path: Path) -> None:
    """Вопрос из прежней сцены, за которым идут реплики, — уже не вопрос перед таймером."""
    timer = f"*{TIMER}*\n\n**BEN.** {NUDGE}\n\n*{TIMER_END}*\n\n"
    script = SHORT.replace(timer, "").replace("## 2. The Answer\n", f"## 2. The Answer\n\n**ANN.** {ANN}\n\n{timer}")
    refused(short(tmp_path, script), "не после вопроса")


def test_timer_before_any_line_is_refused(tmp_path: Path) -> None:
    timer = f"*{TIMER}*\n\n**BEN.** {NUDGE}\n\n*{TIMER_END}*\n\n"
    script = SHORT.replace(timer, "").replace("## 1. The Question\n", f"## 1. The Question\n\n{timer}")
    refused(short(tmp_path, script), "ни одной реплики")


@pytest.mark.parametrize("question", ["“Who broke the window?”", '"Who broke the window?"', "Who broke it (and when)?"])
def test_question_in_quotes_is_still_a_question(tmp_path: Path, question: str) -> None:
    _ = short(tmp_path, SHORT.replace(QUESTION, question)).studio


@pytest.mark.parametrize(
    "script",
    [
        SHORT.replace(
            f"*{TIMER}*\n\n**BEN.** {NUDGE}\n\n*{TIMER_END}*", f"*{TIMER_END}*\n\n**BEN.** {NUDGE}\n\n*{TIMER}*"
        ),
        SHORT.replace(f"**BEN.** {NUDGE}\n\n", ""),
        SHORT.replace(f"*{TIMER_END}*\n\n## 2. The Answer\n", f"## 2. The Answer\n\n*{TIMER_END}*\n"),
    ],
    ids=["swapped", "no-nudge", "next-scene"],
)
def test_second_timer_remark_not_after_the_nudge_in_the_same_scene_is_refused(tmp_path: Path, script: str) -> None:
    refused(short(tmp_path, script), "не после подгонялки в той же сцене")


def test_another_remark_inside_the_timer_is_refused(tmp_path: Path) -> None:
    script = SHORT.replace(f"*{TIMER_END}*", f"*Silence.*\n\n**BEN.** {NUDGE}\n\n*{TIMER_END}*")
    refused(short(tmp_path, script), "между ремарками таймера — другие ремарки")


def test_two_lines_inside_the_timer_are_refused(tmp_path: Path) -> None:
    """US-1.2: голос внутри таймера звучит один раз — только подгонялка, а не две реплики подряд."""
    script = SHORT.replace(f"**BEN.** {NUDGE}", f"**BEN.** {NUDGE}\n\n**ANN.** Hurry up.")
    refused(short(tmp_path, script), "голос внутри таймера — только подгонялка, а реплик 2")


def test_nudge_that_fills_the_timer_to_its_end_is_refused() -> None:
    """Раздел 3 ТЗ: нулевая пауза второй ремарки — отказ: подгонялка доходит до нуля, ответ встаёт на конец отсчёта."""
    countdown = Countdown(TIMER, TIMER_END, 10.0)
    assert _rest(countdown, 1.0, 10.5) == pytest.approx(0.5)
    with pytest.raises(DetectiveError, match="подгонялка не помещается в таймер"):
        _rest(countdown, 1.0, 11.0)


def test_timer_without_an_answer_after_it_is_refused(tmp_path: Path) -> None:
    script = SHORT[: SHORT.index("## 2.")]
    refused(short(tmp_path, script), "нет ответа")


def test_endless_pause_is_refused_before_anything_is_paid(tmp_path: Path) -> None:
    """Ревью 13.12.2026: бесконечная пауза проходила проверку и роняла сборку после оплаты дублей."""
    project = short(tmp_path)
    write(
        project.folder / "sound.yaml", f'timer: {{start: "{TIMER}", end: "{TIMER_END}"}}\npauses: {{"{TIMER}": .inf}}\n'
    )
    refused(project, "sound.yaml не по форме")


@pytest.mark.parametrize(("old", "new"), [("timer_s: 10", "timer_s: .inf"), ("nudge_s: 4", "nudge_s: 10")])
def test_timer_settings_out_of_shape_are_refused(tmp_path: Path, old: str, new: str) -> None:
    """Бесконечный таймер; подгонялка не внутри таймера."""
    project = short(tmp_path)
    settings = tmp_path / "tools/config.yaml"
    settings.write_text(settings.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    refused(project, "config.yaml не по форме")


def test_pause_of_the_next_scene_after_the_timer_leaves_the_timer_whole(tmp_path: Path) -> None:
    """Паузы разных мест идут друг за другом, а не поглощают таймер, как паузы одного места."""
    script = SHORT.replace("## 2. The Answer\n", "## 2. The Answer\n\n*Silence.*\n")
    project = short(tmp_path, script, timer=CLOCK, pauses={TIMER: 6, "Silence.": 3})

    project.studio.voice(None)

    told = json.loads((project.out / "timeline.json").read_text(encoding="utf-8"))
    events = [e for s in told["scenes"] for e in s["events"] if e["kind"] == "remark"]
    start, end = (next(e for e in events if e["text"] == text) for text in (TIMER, TIMER_END))
    assert abs(end["end_s"] - start["start_s"] - 10) <= ROUNDING


@pytest.mark.parametrize("remark", [TIMER, TIMER_END])
def test_timer_remark_twice_in_the_script_is_refused(tmp_path: Path, remark: str) -> None:
    refused(short(tmp_path, SHORT + f"\n*{remark}*\n"), "не одна")


@pytest.mark.parametrize("next_to", [TIMER, TIMER_END])
def test_another_pause_next_to_the_timer_is_refused(tmp_path: Path, next_to: str) -> None:
    script = SHORT.replace(f"*{next_to}*", f"*{next_to}*\n\n*Silence.*")
    refused(short(tmp_path, script, timer=CLOCK, pauses={TIMER: 6, "Silence.": 12}), "спорит")


def test_timer_at_the_start_of_the_next_scene_is_still_after_the_question(tmp_path: Path) -> None:
    timer = f"*{TIMER}*\n\n**BEN.** {NUDGE}\n\n*{TIMER_END}*\n\n"
    script = SHORT.replace(timer, "").replace("## 2. The Answer\n", f"## 2. The Answer\n\n{timer}")
    project = short(tmp_path, script)
    project.studio.voice(None)
    told = json.loads((project.out / "timeline.json").read_text(encoding="utf-8"))
    events = [e for s in told["scenes"] for e in s["events"] if e["kind"] == "remark"]
    start, end = (next(e for e in events if e["text"] == text) for text in (TIMER, TIMER_END))
    margin = project.studio.config.voicing.pauses.margin_s  # ответ в той же сцене: край его тишины — после нуля
    assert 10 - ROUNDING <= end["end_s"] - start["start_s"] <= 10 + margin + ROUNDING, "отсчёт — от начала сцены"


def test_timer_in_a_case_is_refused(tmp_path: Path) -> None:
    project = Project(tmp_path)
    project.script(SHORT)
    project.score({"pauses": {TIMER: 6}, "timer": CLOCK})
    refused(project, "только у короткой загадки")


def test_timer_of_the_real_short_is_after_its_question_and_lasts_the_timer() -> None:
    """Настоящий сценарий первой загадки и её sound.yaml с настоящими настройками."""
    config = load(REPO / "tools/config.yaml", Config)
    scenes = parse((REAL / "SCRIPT-EN.md").read_text(encoding="utf-8"), "SCRIPT-EN.md")

    check_timer(scenes, load_score(REAL), config.shorts)

    assert [scene.title for scene in scenes] == ["The Hook", "The Case", "The Question", "The Answer", "The End"]
    assert {line.role for scene in scenes for line in scene.lines} == {"LAZAR", "PELL"}
