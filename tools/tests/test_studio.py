"""Озвучка и сборка целиком на подставном сервисе: настоящие файлы, настоящий ffmpeg (US-1, US-2)."""

from __future__ import annotations

import json
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest

from detective.errors import DetectiveError
from detective.lock import exclusive
from detective.voicing.audio import Audio, loudness
from detective.voicing.cast import Cast, Voice
from detective.voicing.script import parse
from detective.voicing.service import Answer, Failure, ServiceError, Turn
from detective.voicing.studio import Studio, cast_of, source_of
from fakes import ANN, BEN, CHAR_S, GAP_S, LAST, NEXT, PAUSES, RATE, SCRIPT, SENTENCE_S, Project, tone, write

SLACK = 0.15  # кодек и окна поиска тишины
NARRATOR = (
    "{voice: a, name: A, narration: {direction: low voice, tempo: 0.8, sentence_s: %s, paragraph_s: %s, turn_s: %s}}"
)
STORY = ["It was a dark night. Nobody came.", "Then somebody knocked at the door.", "It was the wind."]
REPLY, ALOUD = "Who is there?", "Nobody, I think, but let me look."
STORY_SCRIPT = f"""## 1. Story

**ANN.** {STORY[0]}

{STORY[1]}

**BEN.** {REPLY}

**ANN (aloud).** {ALOUD}

**ANN.** {STORY[2]}
"""


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path)


def lines_of(project: Project) -> list[tuple[str, float, float]]:
    """Реплики файла времени: роль, начало и конец."""
    told = json.loads((project.out / "timeline.json").read_text(encoding="utf-8"))
    return [(e["role"], e["start_s"], e["end_s"]) for s in told["scenes"] for e in s["events"] if e["kind"] == "line"]


def spoken(*texts: str) -> float:
    return sum(len(t) for t in texts) * CHAR_S


def test_scene_is_one_file_in_script_order_without_remarks(project: Project) -> None:
    """US-1.1: реплики подряд — один разговор, ремарка — пауза, её текст в сервис не уходит."""
    project.studio.voice(1)

    assert [[(t.voice, t.text) for t in turns] for turns, _ in project.service.calls] == [
        [("a", ANN), ("b", BEN)],
        [("a", LAST)],
    ]
    # разговор с паузой между репликами, пауза ремарки, реплика, десять секунд своей ремарки
    wanted = spoken(ANN, BEN, LAST) + GAP_S + 0.7 + 10
    assert project.seconds("scene-01.mp3") == pytest.approx(wanted, abs=SLACK)
    assert not (project.root / "out/c/episode.mp3").exists()


def test_ten_seconds_of_silence_stay_at_the_end_of_the_scene(project: Project) -> None:
    project.studio.voice(1)
    assert loudness(project.sound("scene-01.mp3")[-round(9.8 * RATE) : -1]) < -60


def test_episode_is_all_scenes_in_order(project: Project) -> None:
    """US-1.2."""
    project.studio.voice(None)

    parts = [project.seconds("scene-01.mp3"), project.seconds("scene-02.mp3")]
    assert project.seconds("episode.mp3") == pytest.approx(sum(parts) + 1.5, abs=SLACK)
    assert any(line.strip() == "0:00  1. First" for line in project.said)


def test_only_the_role_with_a_tempo_is_slowed_and_nothing_is_lost(project: Project) -> None:
    """US-1.3: границы сервиса опаздывают внутрь речи, а разрез — в тишине."""
    project.studio.voice(1)
    before = project.seconds("scene-01.mp3")
    project.voices("{voice: a, name: A, tempo: 0.8}")

    project.studio.voice(1)

    assert len(project.service.calls) == 2, "смена темпа знаков не тратит"
    gained = project.seconds("scene-01.mp3") - before
    assert gained == pytest.approx(spoken(ANN, LAST) * (1 / 0.8 - 1), abs=SLACK)
    assert any("разрезов 1" in line for line in project.said)


def test_only_the_role_with_a_gain_is_louder_and_nothing_is_bought(project: Project) -> None:
    """Голос тихо записан в библиотеке: громкость роли — в voices.yaml, рядом с темпом."""
    project.studio.voice(None)
    before, spans = project.sound("episode.flac"), lines_of(project)
    project.voices("{voice: a, name: A, gain_db: 6}")
    with pytest.raises(DetectiveError, match="сначала voice"):  # готовая серия — ещё с прежней громкостью
        project.studio.episode()

    project.studio.voice(None)

    after = project.sound("episode.flac")
    assert len(project.service.calls) == 3 and len(after) == len(before)
    assert lines_of(project) == spans, "время реплик то же"
    for role, start, end in spans:
        part = slice(round((start + 0.1) * RATE), round((end - 0.1) * RATE))
        raised = loudness(after[part]) - loudness(before[part])
        assert raised == pytest.approx(6 if role == "ANN" else 0, abs=0.1), role


def test_quiet_end_of_a_quiet_voice_is_still_its_word(project: Project) -> None:
    """Края реплики ищутся в звуке уже нужной громкости: тихий хвост слова — не тишина."""
    project.studio.voice(2)
    audio = project.studio.takes.chosen(project.service.calls[0][0])
    assert audio is not None
    pcm = project.studio._audio.read(audio.audio).copy()
    pcm[-round(0.3 * RATE) :] *= 10 ** (-42 / 20)  # около −55 дБ, тише порога тишины
    project.studio._audio.write(audio.audio, pcm)
    project.studio.voice(None)
    quiet = lines_of(project)[-1]
    write(project.folder / "voices.yaml", "voices: {BEN: {voice: b, name: B, gain_db: 10}}")

    project.studio.voice(None)

    raised = lines_of(project)[-1]
    assert raised[2] - quiet[2] == pytest.approx(0.3, abs=0.06)


def test_quiet_last_word_is_not_given_to_the_next_role(project: Project) -> None:
    """Ревью Codex 16.12.2026: тихое слово после паузы тише порога, и пауза перед ним — самое тихое место у границы;
    разрез там отдал бы слово громкости следующей роли."""
    project.studio.voice(1)
    take = project.studio.takes.chosen(project.service.calls[0][0])
    assert take is not None
    pcm = project.studio._audio.read(take.audio).copy()
    end = round(spoken(ANN) * RATE)
    word, pause, gap = round(0.25 * RATE), round(0.06 * RATE), round(GAP_S * RATE)
    pcm[end - word : end] *= 10 ** (-42 / 20)  # около −55 дБ
    pcm[end - word - pause : end - word] = 0
    pcm[end : end + gap] = np.random.default_rng(1).normal(0, 10 ** (-70 / 20), gap)  # шум записи
    project.studio._audio.write(take.audio, pcm)
    project.voices("{voice: a, name: A, gain_db: 8}")

    project.studio.voice(None)

    [(role, start, stop), *_] = lines_of(project)
    assert role == "ANN" and stop - start == pytest.approx(spoken(ANN), abs=0.06)


def test_every_narrator_of_a_fragment_keeps_its_gain(project: Project) -> None:
    """Ревью Codex 16.12.2026: после паузы между фразами второй рассказчик получал громкость первого."""
    project.script(f"## 1. Story\n\n**ANN.** {STORY[0]}\n\n**BEN.** {STORY[0]}\n")
    project.voices(NARRATOR % (0.5, 1.0, 0.7))
    ben = (NARRATOR % (0.5, 1.0, 0.7)).replace("voice: a, name: A", "voice: b, name: B, gain_db: 6")
    write(project.folder / "voices.yaml", f"voices: {{BEN: {ben}}}")

    project.studio.voice(None)

    pcm, (_, (_, start, end)) = project.sound("episode.flac"), lines_of(project)
    first, last = (pcm[round(a * RATE) : round((a + 0.2) * RATE)] for a in (start + 0.05, end - 0.25))
    assert loudness(first) == pytest.approx(loudness(last), abs=0.5)


def test_gain_that_breaks_the_sound_is_refused(project: Project) -> None:
    project.voices("{voice: a, name: A, gain_db: 18}")
    with pytest.raises(DetectiveError, match=r"1\.1.*ANN.*gain_db"):
        project.studio.voice(1)


def test_one_line_has_its_own_loudness_and_the_role_keeps_its_own(project: Project) -> None:
    """Крик лорда во второй серии: с громкостью его тихих реплик он выходит за предел."""
    project.voices("{voice: a, name: A, gain_db: 3}")
    project.studio.voice(None)
    before, spans = project.sound("episode.flac"), lines_of(project)
    project.score({"pauses": PAUSES, "lines": {LAST: {"gain_db": -5}}})
    with pytest.raises(DetectiveError, match="сначала voice"):  # готовая серия — ещё с прежней громкостью
        project.studio.episode()

    project.studio.voice(None)

    after = project.sound("episode.flac")
    assert len(project.service.calls) == 3 and lines_of(project) == spans
    changes = [
        loudness(after[part]) - loudness(before[part])
        for part in (slice(round((a + 0.1) * RATE), round((b - 0.1) * RATE)) for _, a, b in spans)
    ]
    assert changes == pytest.approx([0, 0, -8, 0], abs=0.1)
    told = [line for line in project.said if "громкость ролей" in line][-2]
    assert "ANN -11" in told, "реплика со своей громкостью — не в счёт"  # тон −13,5 дБ и 3 дБ роли


def test_line_behind_a_wall_is_dull_and_rings_after_its_words(project: Project) -> None:
    """Глухо — только сама реплика, даже посреди разговора; отзвук не обрезан, а конец слова стоит, где стоял."""
    project.studio.voice(1)
    project.studio.voice(None)
    before, spans = project.sound("episode.flac"), lines_of(project)
    project.score({"pauses": PAUSES, "lines": {BEN: {"wall": True}}})

    project.studio.voice(None)

    after, moved = project.sound("episode.flac"), lines_of(project)
    assert len(project.service.calls) == 3, "знаков не тратит"
    (_, ann, ann_end), (_, _, ben_end), (_, last, _), _ = moved
    assert moved[:2] == [pytest.approx(span) for span in spans[:2]]
    rung = last - spans[2][1]
    assert 0.05 < rung < 0.5, "отзвук отодвинул следующую реплику"
    assert loudness(after[round(ben_end * RATE) : round((ben_end + rung) * RATE)]) > -50
    same = slice(round(ann * RATE), round(ann_end * RATE))
    assert loudness(after[same] - before[same]) < -60, "соседняя реплика прежняя"


def test_wall_takes_the_highs_and_leaves_the_body_of_the_voice(project: Project) -> None:
    audio = Audio(project.studio.config.voicing.audio)
    wall = project.studio.config.voicing.wall
    body, hiss = (
        loudness(audio.muffled(tone(1.0, hz), wall)[: RATE // 2]) - loudness(tone(1.0, hz)) for hz in (400, 4000)
    )
    assert body > -8 and hiss < body - 25


def test_loud_line_is_refused_with_the_place_of_its_loudness(project: Project) -> None:
    project.score({"pauses": PAUSES, "lines": {LAST: {"gain_db": 18}}})
    with pytest.raises(DetectiveError, match=r"1\.2.*ANN.*sound\.yaml"):
        project.studio.voice(1)


@pytest.mark.parametrize(("text", "told"), [("No such line.", "нет в сценарии"), (LAST, "не одна")])
def test_sound_of_an_unknown_or_repeated_line_is_refused(project: Project, text: str, told: str) -> None:
    project.script(f"## 1. One\n\n**ANN.** {LAST}\n\n**BEN.** {LAST}\n")
    project.score({"lines": {text: {"wall": True}}})
    with pytest.raises(DetectiveError, match=told):
        _ = project.studio


def test_line_without_any_change_is_refused(project: Project) -> None:
    project.score({"pauses": PAUSES, "lines": {LAST: {}}})
    with pytest.raises(DetectiveError, match="gain_db"):
        _ = project.studio


def test_report_tells_how_loud_every_role_is(project: Project) -> None:
    project.studio.voice(1)
    [told] = [line for line in project.said if "громкость ролей" in line]
    levels = dict(part.rsplit(" ", 1) for part in told.split(": ")[1].split(", "))
    assert set(levels) == {"ANN", "BEN"}
    assert all(float(db) == pytest.approx(-13.5, abs=1) for db in levels.values())  # тон в 0.3 от предела


def test_boundary_without_silence_is_refused_with_its_place(project: Project) -> None:
    project.voices("{voice: a, name: A, tempo: 0.8}")
    project.service.late_s = 0.6

    with pytest.raises(DetectiveError, match=r"1\.1, дубль 1: перед репликой BEN \(строка 5\)"):
        project.studio.voice(1)


def test_narrator_is_recorded_apart_slower_and_with_pauses(project: Project) -> None:
    """US-1.5: рассказ за кадром — свой дубль, медленнее и с паузами; диалог — как обычно; порядок — сценария."""
    project.script(STORY_SCRIPT)
    project.voices(NARRATOR % (0.5, 1.0, 0.7))

    project.studio.voice(1)

    assert project.sent == [[f"[low voice] {t}" for t in STORY], [REPLY, ALOUD]]
    story = (spoken(*STORY) + SENTENCE_S + GAP_S) / 0.8 + 0.5 + 1.0
    talk = spoken(REPLY, ALOUD) + GAP_S
    edges = 2 * 0.15  # тишина рассказа у диалога: от нуля до margin_s с каждой стороны
    assert project.seconds("scene-01.mp3") == pytest.approx(story + talk + 2 * 0.7 + edges, abs=0.15 * 2 + SLACK)
    assert [line.split()[0] for line in project.said if "рассказ" in line or "диалог" in line] == ["1.1", "1.2"]


def test_pauses_and_tempo_of_the_narrator_cost_nothing(project: Project) -> None:
    project.script(STORY_SCRIPT)
    project.voices(NARRATOR % (0.0, 0.0, 0.0))
    project.studio.voice(1)
    calls, before = len(project.service.calls), project.seconds("scene-01.mp3")
    project.voices(NARRATOR % (0.5, 1.0, 0.7))

    project.studio.voice(1)

    assert len(project.service.calls) == calls
    assert project.seconds("scene-01.mp3") - before == pytest.approx(0.5 + 1.0 + 2 * 0.7, abs=SLACK)


def gaps(project: Project) -> list[float]:
    """Тишина между соседними репликами файла времени."""
    spans = lines_of(project)
    return [after[1] - before[2] for before, after in pairwise(spans)]


def test_narrator_rests_between_the_story_and_his_own_words_aloud(project: Project) -> None:
    """Владелец, 16.12.2026: рассказ зрителю и реплика рассказчика вслух — один голос, без паузы они сливаются.
    Чужих реплик и абзацев рассказа пауза не касается."""
    project.script(STORY_SCRIPT)
    project.voices(NARRATOR % (0.5, 1.0, 0.7))
    project.studio.voice(None)
    calls, before = len(project.service.calls), gaps(project)
    project.score({"aloud_s": 1.5})
    with pytest.raises(DetectiveError, match="сначала voice"):
        project.studio.episode()

    project.studio.voice(None)

    assert len(project.service.calls) == calls
    grown = [after - was for after, was in zip(gaps(project), before, strict=True)]
    assert grown == pytest.approx([0, 0, 0, 1.5 - 0.7], abs=0.01)  # последний переход — от слов вслух к рассказу


@pytest.mark.parametrize(("pauses", "wanted"), [({}, 1.5), ({"He sits.": 0.2}, 0.2)])
def test_remark_between_the_story_and_the_words_aloud(
    project: Project, pauses: dict[str, float], wanted: float
) -> None:
    """Ремарка с обычной паузой короче этой — действует эта; у ремарки своя пауза — своя."""
    project.script(f"## 1. Story\n\n**ANN.** {STORY[2]}\n\n*He sits.*\n\n**ANN (aloud).** {ALOUD}\n")
    project.voices(NARRATOR % (0.5, 1.0, 0.7))
    project.score({"aloud_s": 1.5, "pauses": pauses})

    project.studio.voice(None)

    assert gaps(project) == pytest.approx([wanted], abs=0.1)


def test_narration_without_the_time_of_letters_is_refused(project: Project) -> None:
    project.script(STORY_SCRIPT)
    project.voices(NARRATOR % (0.5, 1.0, 0.7))
    project.service.aligned = False
    with pytest.raises(DetectiveError, match="не отдал время знаков"):
        project.studio.voice(1)


def test_direction_is_sent_but_neither_shown_nor_timed(project: Project) -> None:
    """Пометка реплики уходит в сервис; в файл времени, откуда берут субтитры, — только слова."""
    project.script(SCRIPT.replace(f"**BEN.** {BEN}", f"**BEN.** (with a sigh) {BEN}"))

    project.studio.voice(None)

    assert project.sent[0] == [ANN, f"[with a sigh] {BEN}"]
    told = project.studio.episode()
    line = told["scenes"][0]["events"][1]
    assert line["text"] == BEN and " ".join(word["text"] for word in line["words"]) == BEN
    assert "sigh" not in (project.out / "timeline.json").read_text(encoding="utf-8")


def test_boundary_at_the_start_of_a_direction_finds_the_pause_before_the_words(project: Project) -> None:
    """Вторая серия 16.12.2026, сцена 5: сервис растянул пометку, и граница реплики встала раньше паузы."""
    project.voices("{voice: a, name: A, tempo: 0.8}")
    project.script(SCRIPT.replace(f"**BEN.** {BEN}", f"**BEN.** (with a sigh) {BEN}"))
    project.service.late_s = -0.6

    project.studio.voice(None)

    ann, ben, *_ = lines_of(project)
    assert ann[2] - ann[1] == pytest.approx(spoken(ANN) / 0.8, abs=SLACK)
    assert ben[2] - ben[1] == pytest.approx(spoken(BEN), abs=SLACK)


def test_quote_before_the_first_word_does_not_hide_the_pause(project: Project, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ревью Codex 16.12.2026: метка открывающей кавычки бывает в начале пометки, а слово — после паузы."""
    project.voices("{voice: a, name: A, tempo: 0.8}")
    project.script(SCRIPT.replace(f"**BEN.** {BEN}", f'**BEN.** (with a sigh) "{BEN}"'))
    project.service.late_s = -0.6
    answer = project.service.dialogue

    def early_quote(model: str, turns: list[Turn], seed: int) -> Answer:
        told = answer(model, turns, seed)
        marks = told.marks["alignment"]
        if '"' in marks["characters"]:
            marks["character_start_times_seconds"][marks["characters"].index('"')] -= 0.6
        return told

    monkeypatch.setattr(project.service, "dialogue", early_quote)
    project.studio.voice(1)


def test_late_first_letter_without_a_direction_does_not_move_the_search(project: Project) -> None:
    """Ревью Codex 16.12.2026, «I | know.»: без пометки время до первой буквы — неточность метки, и дальняя пауза
    может стоять уже за словом."""
    project.voices("{voice: a, name: A, tempo: 0.8}")
    project.service.late_s = -0.6
    with pytest.raises(DetectiveError, match="перед репликой BEN"):
        project.studio.voice(1)


def test_changed_direction_revoices_only_its_fragment(project: Project) -> None:
    project.studio.voice(None)
    project.service.calls.clear()
    project.script(SCRIPT.replace(f"**ANN.** {LAST}", f"**ANN.** (tired) {LAST}"))
    with pytest.raises(DetectiveError, match="сначала voice"):  # серия — ещё без пометки
        project.studio.episode()

    project.studio.voice(None)

    assert project.sent == [[f"[tired] {LAST}"]]
    assert project.studio.episode()


def test_sentence_inside_a_direction_is_not_a_pause_of_the_story(project: Project) -> None:
    """Ревью Codex 16.12.2026: точка в пометке рассказа — не конец сказанной фразы. Рассказчик сам делает паузу после
    первого слова; паузы между фразами к ней не добавляется."""
    project.voices(NARRATOR % (0.5, 1.0, 0.7))
    cuts = []
    for note in ("Firmly, then softer", "Firmly. Then softer"):
        project.script(STORY_SCRIPT.replace(f"**ANN.** {STORY[0]}", f"**ANN.** ({note}) Oh! we must go now."))
        project.studio.voice(1)
        cuts.append((project.seconds("scene-01.mp3"), [line for line in project.said if "разрезов" in line][-1]))
    assert cuts[0] == cuts[1]


def test_episode_without_notes_keeps_its_old_fingerprint() -> None:
    """Серия, собранная до пометок, остаётся своей: в отпечатке сценария — ровно прежние поля реплики. Пометка
    меняет отпечаток именем папки дубля."""
    [scene] = parse("## 1. One\n\n*Fog.*\n\n**ANN (aloud).** (tired) Yes.\n\n*End.*", "s")
    assert source_of(scene) == {
        "number": 1,
        "title": "One",
        "lines": [{"role": "ANN", "text": "Yes.", "cue": 1, "remarks": ("Fog.",), "at": 5, "aloud": True}],
        "tail": ("End.",),
    }


def test_voice_without_a_gain_keeps_its_old_fingerprint() -> None:
    voices = {"ANN": Voice(voice="a", name="A"), "BEN": Voice(voice="b", name="B", gain_db=3)}
    told = cast_of(Cast(model="m", voices=voices))
    assert told["voices"]["ANN"] == {"voice": "a", "name": "A", "tempo": 1.0, "narration": None}
    assert told["voices"]["BEN"]["gain_db"] == 3


def test_role_without_a_voice_costs_nothing(project: Project) -> None:
    """US-1.4."""
    project.script(SCRIPT.replace(f"**BEN.** {NEXT}", f"**CARL.** {NEXT}"))
    with pytest.raises(DetectiveError, match="CARL"):
        project.studio.voice(None)
    assert project.service.calls == []


def test_second_run_costs_nothing_and_gives_the_same_sound(project: Project) -> None:
    """US-2.1, КУ-2."""
    project.studio.voice(None)
    first, calls = project.sound("episode.mp3"), len(project.service.calls)

    project.service.left = 0  # знаков нет — и они не нужны
    project.studio.voice(None)

    assert len(project.service.calls) == calls
    assert np.array_equal(project.sound("episode.mp3"), first)


def test_edited_cue_revoices_only_its_fragment(project: Project) -> None:
    """US-2.2."""
    project.studio.voice(None)
    project.service.calls.clear()
    project.script(SCRIPT.replace(LAST, "It ends another way."))

    project.studio.voice(None)

    assert project.sent == [["It ends another way."]]


def test_new_take_is_used_and_the_old_one_can_be_returned(project: Project) -> None:
    """US-2.3."""
    project.studio.voice(1)
    turns = project.service.calls[1][0]
    first = project.studio.takes.chosen(turns)

    project.studio.retake(1, 2)

    second = project.studio.takes.chosen(turns)
    assert first is not None and second is not None
    assert (first.number, second.number) == (1, 2) and first.audio.is_file()
    seeds = [seed for sent, seed in project.service.calls if sent == turns]
    assert len(set(seeds)) == 2, "с тем же сидом сервис повторил бы запись"

    calls = len(project.service.calls)
    project.studio.choose(1, 2, 1)
    assert project.studio.takes.chosen(turns) == first and len(project.service.calls) == calls


def test_take_fragment_or_scene_that_does_not_exist_is_refused(project: Project) -> None:
    project.studio.voice(1)
    with pytest.raises(DetectiveError, match="дубля 5 нет"):
        project.studio.choose(1, 1, 5)
    with pytest.raises(DetectiveError, match="отрывка 9 нет"):
        project.studio.retake(1, 9)
    with pytest.raises(DetectiveError, match="сцены 7 нет"):
        project.studio.voice(7)


def test_reserve_is_kept_and_the_refusal_comes_before_the_first_paid_call(project: Project) -> None:
    """US-2.4."""
    price, reserve = project.studio.estimate(None).price, project.studio.config.voicing.service.reserve
    project.service.left = reserve + price - 1

    with pytest.raises(DetectiveError, match=f"нужно до {price}, осталось {reserve + price - 1}"):
        project.studio.voice(None)
    assert project.service.calls == []

    project.service.left = reserve + price
    project.studio.voice(None)
    assert project.service.calls


def test_refused_midway_run_goes_on_from_where_it_stopped(project: Project) -> None:
    """Граничный случай: сделанное до отказа сохранено и второй раз не оплачивается."""
    project.service.fail_at, project.service.error = 1, ServiceError(Failure.TEMPORARY, "сеть")
    with pytest.raises(ServiceError, match="сеть"):
        project.studio.voice(None)
    project.service.error = None

    project.studio.voice(None)

    assert project.sent == [[ANN, BEN], [LAST], [NEXT]]


def test_half_saved_take_is_not_a_take(project: Project) -> None:
    project.studio.voice(2)
    turns = project.service.calls[0][0]
    (project.studio.takes.folder(turns) / "2.json").write_text("{}", encoding="utf-8")  # звука рядом нет

    project.studio.voice(2)

    assert project.studio.takes.numbers(turns) == [1]


def test_sound_of_a_half_saved_take_is_not_overwritten(project: Project) -> None:
    """Ревью Codex 11.12.2026: сохранение оборвалось между звуком и записью о нём; звук оплачен."""
    project.studio.voice(2)
    turns = project.service.calls[0][0]
    folder = project.studio.takes.folder(turns)
    (folder / "1.json").unlink()
    (folder / "1.mp3").write_bytes(b"paid")

    project.studio.voice(2)

    assert (folder / "1.mp3").read_bytes() == b"paid" and project.studio.takes.numbers(turns) == [2]


def test_reserve_is_checked_before_every_paid_call(project: Project) -> None:
    """Ревью Codex 11.12.2026: квота общая, и по ходу озвучки её тратит сосед."""
    studio = project.studio
    reserve = studio.config.voicing.service.reserve
    project.service.left = reserve + studio.estimate(None).price
    project.service.drain = studio.estimate(None).price

    with pytest.raises(DetectiveError, match="не хватает знаков"):
        studio.voice(None)
    assert len(project.service.calls) == 1


def test_choosing_a_take_buys_nothing(project: Project) -> None:
    """Ревью Codex 11.12.2026: в сцене озвучено не всё — выбор дубля не повод доозвучивать остальное."""
    project.studio.voice(1)
    project.script(SCRIPT.replace(LAST, "It ends another way."))
    calls = len(project.service.calls)

    project.studio.choose(1, 1, 1)

    assert len(project.service.calls) == calls
    assert any("озвучена не вся" in line for line in project.said)


def test_retake_buys_only_the_asked_fragment(project: Project) -> None:
    project.studio.voice(1)
    project.script(SCRIPT.replace(LAST, "It ends another way."))
    project.service.calls.clear()

    project.studio.retake(1, 1)

    assert project.sent == [[ANN, BEN]]


def test_second_run_at_the_same_time_is_refused(tmp_path: Path) -> None:
    """Ревью Codex 11.12.2026: два запуска сразу купили бы один отрывок дважды."""
    file = tmp_path / "out" / ".lock"
    with exclusive(file, "занято"), pytest.raises(DetectiveError, match="занято"), exclusive(file, "занято"):
        pass
    with exclusive(file, "занято"):  # отпущен — можно снова
        pass


def test_take_without_boundaries_is_refused(project: Project) -> None:
    project.studio.voice(2)
    folder = project.studio.takes.folder(project.service.calls[0][0])
    (folder / "1.json").write_text('{"marks": {"voice_segments": null}}', encoding="utf-8")
    with pytest.raises(DetectiveError, match="границ"):
        project.studio.voice(2)


def test_same_text_in_two_places_is_paid_once(project: Project) -> None:
    project.script(SCRIPT.replace(f"**BEN.** {NEXT}", f"**ANN.** {LAST}"))
    project.studio.voice(None)
    assert project.sent == [[ANN, BEN], [LAST]]


def test_unknown_case_is_refused(project: Project) -> None:
    with pytest.raises(DetectiveError, match="нет дела"):
        Studio(project.root, "none", lambda _: project.service, lambda _: project.recognizer, project.said.append)
