"""Озвучка и сборка целиком на подставном сервисе: настоящие файлы, настоящий ffmpeg (US-1, US-2)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from detective.errors import DetectiveError
from detective.lock import exclusive
from detective.voicing.audio import Audio, Pcm, loudness
from detective.voicing.service import Failure, ServiceError
from detective.voicing.studio import Studio
from fakes import CHAR_S, GAP_S, RATE, SENTENCE_S, FakeRecognizer, FakeService, write

REPO = Path(__file__).resolve().parents[2]
ANN = "I am Ann and I speak for a while here."
BEN = "I am Ben and I answer her."
LAST = "And that is all there is."
NEXT = "Second scene begins right now."
SCRIPT = f"""## 1. First

**ANN.** {ANN}

**BEN.** {BEN}

*A pause.*

**ANN.** {LAST}

*Ten seconds. The clock.*

## 2. Second

**BEN.** {NEXT}
"""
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


class Project:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.service = FakeService()
        self.recognizer = FakeRecognizer()
        self.said: list[str] = []
        write(root / "tools/config.yaml", (REPO / "tools/config.yaml").read_text(encoding="utf-8"))
        self.voices("{voice: a, name: A}")
        write(root / "cases/c/voices.yaml", "voices: {BEN: {voice: b, name: B}}")
        self.script(SCRIPT)

    def voices(self, ann: str) -> None:
        write(self.root / "series/voices.yaml", f"model: m\nvoices: {{ANN: {ann}}}")

    def script(self, text: str) -> None:
        write(self.root / "cases/c/SCRIPT-EN.md", text)

    @property
    def studio(self) -> Studio:
        return Studio(self.root, "c", lambda _: self.service, lambda _: self.recognizer, self.said.append)

    def sound(self, name: str) -> Pcm:
        return Audio(self.studio.config.voicing.audio).read(self.root / "out/c" / name)

    def seconds(self, name: str) -> float:
        return len(self.sound(name)) / RATE

    @property
    def sent(self) -> list[list[str]]:
        return [[t.text for t in turns] for turns, _ in self.service.calls]


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path)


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


def test_narration_without_the_time_of_letters_is_refused(project: Project) -> None:
    project.script(STORY_SCRIPT)
    project.voices(NARRATOR % (0.5, 1.0, 0.7))
    project.service.aligned = False
    with pytest.raises(DetectiveError, match="не отдал время знаков"):
        project.studio.voice(1)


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
    with exclusive(file), pytest.raises(DetectiveError, match="уже идёт"), exclusive(file):
        pass
    with exclusive(file):  # отпущен — можно снова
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
