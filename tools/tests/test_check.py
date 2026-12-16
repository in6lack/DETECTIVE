"""Файл времени и проверка записи на собранной серии (US-3, US-4)."""

from __future__ import annotations

import json
import re
from itertools import pairwise
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from detective.config import RecognitionConfig
from detective.errors import DetectiveError
from detective.voicing.audio import loudness
from detective.voicing.recognition import spoken
from fakes import ANN, BEN, CHAR_S, LAST, NEXT, RATE, SCRIPT, Project
from test_studio import NARRATOR, STORY_SCRIPT

EDGE = 0.04  # кодек и окно поиска тишины
CONFIG = RecognitionConfig(
    model="m", compute="c", threads=1, language="en", beam=1, rate=16000, min_no_speech=0.6, max_words_per_s=12
)


@pytest.fixture
def project(tmp_path: Any) -> Project:
    return Project(tmp_path)


def timeline(project: Project) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((project.root / "out/c/timeline.json").read_text(encoding="utf-8"))
    return found


def events(project: Project) -> list[dict[str, Any]]:
    return [event for scene in timeline(project)["scenes"] for event in scene["events"]]


# ------------------------------------------------------------------------------------------------------ время (US-4)


def test_timeline_has_every_line_and_remark_in_script_order(project: Project) -> None:
    """US-4.1, US-4.2: ремарка стоит между своими репликами и занимает всё время между ними."""
    project.studio.voice(None)

    told = timeline(project)
    assert [(s["number"], s["title"]) for s in told["scenes"]] == [(1, "First"), (2, "Second")]
    assert told["audio"] == "episode.mp3"
    assert told["duration_s"] == pytest.approx(project.seconds("episode.mp3"), abs=0.05)
    found = events(project)
    assert [(e["kind"], e["text"]) for e in found] == [
        ("line", ANN),
        ("line", BEN),
        ("remark", "A pause."),
        ("line", LAST),
        ("remark", "Ten seconds. The clock."),
        ("line", NEXT),
    ]
    assert found[2]["start_s"] == found[1]["end_s"] and found[2]["end_s"] == found[3]["start_s"]
    assert found[4]["end_s"] - found[4]["start_s"] > 10
    assert [w["text"] for w in found[0]["words"]] == ANN.split()


@pytest.mark.parametrize(
    ("script", "voice"),
    [
        (SCRIPT, "{voice: a, name: A}"),
        (SCRIPT, "{voice: a, name: A, tempo: 0.8}"),
        (STORY_SCRIPT, NARRATOR % (0.5, 1.0, 0.7)),
    ],
)
def test_lines_are_where_the_sound_is(project: Project, script: str, voice: str) -> None:
    """US-4.1, КУ-4: реплика звучит от своего начала до конца, между репликами тихо — с темпом и паузами рассказа."""
    project.script(script)
    project.voices(voice)
    project.studio.voice(None)

    pcm = project.sound("episode.mp3")
    lines = [e for e in events(project) if e["kind"] == "line"]
    for line in lines:
        for at in (line["start_s"] + EDGE, line["end_s"] - EDGE):
            assert loudness(pcm[round((at - 0.01) * RATE) : round((at + 0.01) * RATE)]) > -30, line["text"]
    for left, right in pairwise(lines):
        assert right["start_s"] > left["end_s"]
        gap = pcm[round((left["end_s"] + EDGE) * RATE) : round((right["start_s"] - EDGE) * RATE)]
        assert not len(gap) or np.abs(gap).max() < 0.01, (left["text"], right["text"])


def test_words_are_spread_over_their_line_in_order(project: Project) -> None:
    project.voices("{voice: a, name: A, tempo: 0.8}")
    project.studio.voice(None)

    line = events(project)[0]
    for word, place in zip(line["words"], re.finditer(r"\S+", ANN), strict=True):
        assert word["start_s"] == pytest.approx(line["start_s"] + place.start() * CHAR_S / 0.8, abs=EDGE)
        assert word["end_s"] >= word["start_s"]
    assert (line["words"][0]["start_s"], line["words"][-1]["end_s"]) == (line["start_s"], line["end_s"])


def test_one_scene_does_not_touch_the_timeline_of_the_episode(project: Project) -> None:
    """Файл времени описывает серию: сцена собирается отдельно, серия остаётся прежней."""
    project.studio.voice(None)
    before = timeline(project)
    project.studio.voice(1)
    assert timeline(project) == before


def test_dialogue_without_the_time_of_letters_is_refused(project: Project) -> None:
    project.service.aligned = False
    with pytest.raises(DetectiveError, match="не отдал время знаков"):
        project.studio.voice(None)


# --------------------------------------------------------------------------------------------------- проверка (US-3)


def checked(project: Project, number: int | None, *heard: str) -> list[str]:
    project.recognizer.heard = list(heard)
    project.recognizer.durations.clear()
    project.said.clear()
    project.studio.check(number)
    return project.said


def test_matching_lines_are_not_listed(project: Project) -> None:
    """US-3.1."""
    project.studio.voice(None)
    said = checked(project, None, f"{ANN} {BEN} {LAST}", NEXT)
    assert said == ["сцена 1 «First»", "сцена 2 «Second»", "проверено реплик: 4, расхождений: 0"]


def test_direction_is_not_a_word_of_the_line(project: Project) -> None:
    """Пометку, как сказать, услышать не ждут, а прочитанная вслух она — расхождение."""
    project.script(SCRIPT.replace(f"**BEN.** {NEXT}", f"**BEN.** (with a sigh) {NEXT}"))
    project.studio.voice(None)
    assert checked(project, 2, NEXT)[-1] == "проверено реплик: 1, расхождений: 0"

    (project.out / "heard/scene-02.json").unlink()
    assert checked(project, 2, f"With a sigh. {NEXT}")[-1] == "проверено реплик: 1, расхождений: 1"


def test_lost_words_are_listed_with_their_place(project: Project) -> None:
    """US-3.1, US-3.2: сцена, минута, роль, что написано и что услышано."""
    project.studio.voice(None)
    calls = len(project.service.calls)

    said = checked(project, None, f"{ANN} {BEN} {LAST}", "Second scene begins.")

    start = timeline(project)["scenes"][1]["start_s"]
    assert said[2:] == [
        f"  0:{int(start):02d}  отрывок 2.1  BEN, строка сценария 15",
        f"    написано: {NEXT}",
        "    услышано: Second scene begins.",
        "    не сошлось: right, now",
        "проверено реплик: 4, расхождений: 1",
    ]
    assert len(project.service.calls) == calls, "проверка знаков не тратит"


def test_extra_words_are_listed(project: Project) -> None:
    project.studio.voice(None)
    said = checked(project, 2, f"{NEXT} Thank you", f"{NEXT} Thank you")
    assert "    не сошлось: лишние слова" in said


def test_doubt_is_heard_again_alone_and_dropped_when_the_line_is_fine(project: Project) -> None:
    """Серия 11.12.2026: в длинной записи распознавание глотает слова, которые в ней есть."""
    project.studio.voice(None)

    said = checked(project, 1, f"{ANN} I am Ben and answer her. {LAST}", BEN)

    assert said[-1] == "проверено реплик: 3, расхождений: 0"
    whole, alone = project.recognizer.durations
    assert alone < len(BEN) * CHAR_S + 2 * 0.3 + 0.1 < whole, "отдельно слушается одна реплика"


def test_different_words_lost_each_time_are_the_recognizer(project: Project) -> None:
    project.studio.voice(None)
    said = checked(project, 1, f"{ANN} I am Ben and answer her. {LAST}", "I am Ben I answer her.")
    assert said[-1].endswith("расхождений: 0")


def test_line_heard_alone_does_not_catch_its_neighbours(project: Project) -> None:
    project.studio.voice(None)
    checked(project, 1, f"{ANN} {LAST}", BEN)
    gap = 0.3  # пауза между репликами подставного голоса меньше запаса: дальше соседа запас не идёт
    assert project.recognizer.durations[1] <= len(BEN) * CHAR_S + gap + 0.3 + 0.1


def test_second_check_does_not_listen_again(project: Project) -> None:
    project.studio.voice(None)
    checked(project, None, f"{ANN} {BEN} {LAST}", NEXT)

    said = checked(project, None, "")

    assert project.recognizer.durations == [] and said[-1].endswith("расхождений: 0")


def test_changed_scene_is_listened_to_again(project: Project) -> None:
    project.studio.voice(None)
    checked(project, None, f"{ANN} {BEN} {LAST}", NEXT)
    project.script(SCRIPT.replace(NEXT, "It begins anew."))
    project.studio.voice(None)

    checked(project, None, "It begins anew.")

    assert len(project.recognizer.durations) == 1


def test_spoiled_memory_is_listened_to_again(project: Project) -> None:
    project.studio.voice(None)
    checked(project, 2, NEXT)
    (project.root / "out/c/heard/scene-02.json").write_text("{", encoding="utf-8")
    assert checked(project, 2, NEXT)[-1].endswith("расхождений: 0")
    assert len(project.recognizer.durations) == 1


def test_unvoiced_scene_is_refused_and_nothing_is_bought(project: Project) -> None:
    project.studio.voice(2)
    calls = len(project.service.calls)
    with pytest.raises(DetectiveError, match=r"нет отрывков 1\.1, 1\.2: сначала voice"):
        project.studio.check(None)
    assert len(project.service.calls) == calls


def test_check_of_the_episode_counts_minutes_by_the_fresh_file(project: Project) -> None:
    """После нового дубля файл серии устарел: проверка собирает его заново, иначе минуты врут."""
    project.studio.voice(None)
    (project.root / "out/c/episode.mp3").unlink()
    checked(project, None, f"{ANN} {BEN} {LAST}", NEXT)
    assert (project.root / "out/c/episode.mp3").is_file()


# ------------------------------------------------------------------------------------------- выдуманное распознаванием


def segment(no_speech: float, *words: tuple[str, float, float]) -> SimpleNamespace:
    said = [SimpleNamespace(word=f" {text}", start=start, end=end) for text, start, end in words]
    return SimpleNamespace(no_speech_prob=no_speech, words=said)


def test_words_invented_in_silence_are_dropped() -> None:
    real = segment(0.1, ("He", 0.0, 0.2), ("died.", 0.2, 0.6))
    invented = segment(0.9, *[(w, 5.0, 5.05) for w in ("Thank", "you", "for", "watching.")])
    assert spoken([real, invented, segment(0.9)], CONFIG) == ["He", "died."]


def test_quiet_but_real_words_stay() -> None:
    assert spoken([segment(0.9, ("Oh.", 0.0, 0.4))], CONFIG) == ["Oh."]
