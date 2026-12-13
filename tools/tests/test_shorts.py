"""Голос короткой загадки (`docs/TZ/shorts.md`, этап 1): работа `shorts/…`, её папки, цена, дубль отрывка и таймер."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from detective.config import Config, load
from detective.errors import DetectiveError
from detective.graphics.studio import Graphics
from detective.sound.score import load_score
from detective.voicing.script import parse
from detective.voicing.studio import check_timer
from detective.work import find_work
from fakes import ANN, LAST, QUESTION, REPO, SHORT, TIMER, Project, short, write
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

    assert (found.fragments, found.chars) == (2, len(ANN) + len(QUESTION) + len(LAST))
    assert project.service.calls == []


def test_question_is_followed_by_ten_seconds_without_a_voice_and_then_the_answer(tmp_path: Path) -> None:
    """US-1.2: звук загадки, время каждого слова, после вопроса — таймер без голоса."""
    project = short(tmp_path)

    project.studio.voice(None)

    told = json.loads((project.out / "timeline.json").read_text(encoding="utf-8"))
    events = [event for scene in told["scenes"] for event in scene["events"]]
    lines = [event for event in events if event["kind"] == "line"]
    question, answer = next(e for e in lines if e["text"] == QUESTION), lines[-1]
    timer = next(e for e in events if e["kind"] == "remark" and e["text"] == TIMER)
    assert all(line["words"] for line in lines)
    assert timer["start_s"] == question["end_s"]
    margin = project.studio.config.voicing.pauses.margin_s  # край тишины у вопроса ремарка забирает себе
    assert 10 - ROUNDING <= timer["end_s"] - timer["start_s"] <= 10 + margin + ROUNDING
    assert answer["start_s"] - question["end_s"] >= 10
    assert (project.out / "episode.mp3").is_file()
    assert any("загадка — " in said for said in project.said)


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
        graphics.picture("window", None)


# ------------------------------------------------------------------------------------------------------ таймер


def test_short_without_a_timer_is_refused(tmp_path: Path) -> None:
    refused(short(tmp_path, pauses={TIMER: 10}), "нет таймера")


def test_timer_remark_missing_from_the_script_is_refused(tmp_path: Path) -> None:
    refused(short(tmp_path, timer="A clock."), "нет в сценарии")


def test_timer_remark_without_a_pause_is_refused(tmp_path: Path) -> None:
    refused(short(tmp_path, timer=TIMER), "нет паузы")


@pytest.mark.parametrize("seconds", [0, 9, 10.5])
def test_timer_pause_of_another_length_is_refused(tmp_path: Path, seconds: float) -> None:
    refused(short(tmp_path, timer=TIMER, pauses={TIMER: seconds}), "а таймер — 10 с")


def test_timer_not_after_the_question_is_refused(tmp_path: Path) -> None:
    script = SHORT.replace(f"**BEN.** {QUESTION}", "**BEN.** Somebody broke the window.")
    refused(short(tmp_path, script), "не после вопроса")


def test_line_between_the_question_and_the_timer_is_allowed(tmp_path: Path) -> None:
    """«Tick-tock…» сыщика под начало тиканья (владелец, 13.12.2026): вопрос остаётся перед таймером в своей сцене."""
    script = SHORT.replace(f"*{TIMER}*", f"**ANN.** Tick-tock. Your time's running out.\n\n*{TIMER}*")
    _ = short(tmp_path, script).studio


def test_question_of_an_earlier_scene_does_not_count_for_the_timer(tmp_path: Path) -> None:
    """Вопрос из прежней сцены, за которым идут реплики, — уже не вопрос перед таймером."""
    script = SHORT.replace(f"*{TIMER}*\n\n## 2. The Answer\n", f"## 2. The Answer\n\n**ANN.** {LAST}\n\n*{TIMER}*\n")
    refused(short(tmp_path, script), "не после вопроса")


def test_timer_before_any_line_is_refused(tmp_path: Path) -> None:
    script = SHORT.replace(f"*{TIMER}*\n\n## 2", "## 2")
    script = script.replace("## 1. The Question\n", f"## 1. The Question\n\n*{TIMER}*\n")
    refused(short(tmp_path, script), "ни одной реплики")


@pytest.mark.parametrize("question", ["“Who broke the window?”", '"Who broke the window?"', "Who broke it (and when)?"])
def test_question_in_quotes_is_still_a_question(tmp_path: Path, question: str) -> None:
    _ = short(tmp_path, SHORT.replace(QUESTION, question)).studio


def test_timer_without_an_answer_after_it_is_refused(tmp_path: Path) -> None:
    script = SHORT[: SHORT.index("## 2.")]
    refused(short(tmp_path, script), "нет ответа")


def test_endless_pause_is_refused_before_anything_is_paid(tmp_path: Path) -> None:
    """Ревью 13.12.2026: бесконечная пауза проходила проверку и роняла сборку после оплаты дублей."""
    project = short(tmp_path)
    write(project.folder / "sound.yaml", f'timer: "{TIMER}"\npauses: {{"{TIMER}": .inf}}\n')
    refused(project, "sound.yaml не по форме")


def test_endless_timer_in_the_settings_is_refused(tmp_path: Path) -> None:
    project = short(tmp_path)
    settings = tmp_path / "tools/config.yaml"
    settings.write_text(settings.read_text(encoding="utf-8").replace("timer_s: 10", "timer_s: .inf"), encoding="utf-8")
    refused(project, "config.yaml не по форме")


def test_pause_of_the_next_scene_after_the_timer_leaves_the_timer_whole(tmp_path: Path) -> None:
    """Паузы разных мест идут друг за другом, а не поглощают таймер, как паузы одного места."""
    script = SHORT.replace("## 2. The Answer\n", "## 2. The Answer\n\n*Silence.*\n")
    project = short(tmp_path, script, timer=TIMER, pauses={TIMER: 10, "Silence.": 3})

    project.studio.voice(None)

    told = json.loads((project.out / "timeline.json").read_text(encoding="utf-8"))
    timer = next(e for s in told["scenes"] for e in s["events"] if e.get("text") == TIMER)
    margin = project.studio.config.voicing.pauses.margin_s
    assert 10 - ROUNDING <= timer["end_s"] - timer["start_s"] <= 10 + margin + ROUNDING


def test_timer_remark_twice_in_the_script_is_refused(tmp_path: Path) -> None:
    refused(short(tmp_path, SHORT + f"\n*{TIMER}*\n"), "не одна")


def test_another_pause_next_to_the_timer_is_refused(tmp_path: Path) -> None:
    script = SHORT.replace(f"*{TIMER}*", f"*{TIMER}*\n\n*Silence.*")
    refused(short(tmp_path, script, timer=TIMER, pauses={TIMER: 10, "Silence.": 12}), "спорит")


def test_timer_at_the_start_of_the_next_scene_is_still_after_the_question(tmp_path: Path) -> None:
    script = SHORT.replace(f"*{TIMER}*\n\n## 2. The Answer\n", f"## 2. The Answer\n\n*{TIMER}*\n")
    _ = short(tmp_path, script).studio


def test_timer_in_a_case_is_refused(tmp_path: Path) -> None:
    project = Project(tmp_path)
    project.script(SHORT)
    project.score({"pauses": {TIMER: 10}, "timer": TIMER})
    refused(project, "только у короткой загадки")


def test_timer_of_the_real_short_is_after_its_question_and_lasts_the_timer() -> None:
    """Настоящий сценарий первой загадки и её sound.yaml с настоящими настройками."""
    config = load(REPO / "tools/config.yaml", Config)
    scenes = parse((REAL / "SCRIPT-EN.md").read_text(encoding="utf-8"), "SCRIPT-EN.md")

    check_timer(scenes, load_score(REAL), config.shorts.timer_s)

    assert [scene.title for scene in scenes] == ["The Hook", "The Case", "The Question", "The Answer", "The End"]
    assert {line.role for scene in scenes for line in scene.lines} == {"LAZAR", "PELL"}
