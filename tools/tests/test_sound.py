"""Шумы и музыка: паузы по ремаркам, сведение, звуки кода (US-5, ФТ-10, ФТ-12). Сведение — на настоящем ffmpeg."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from detective.errors import DetectiveError
from detective.sound import synth
from fakes import LAST, PAUSES, RATE, SCRIPT, Project, write
from film import Film

type Pcm = np.ndarray[tuple[int], np.dtype[np.float32]]

CLOCK = "Ten seconds. The clock."
EBUR128 = ["-af", "ebur128", "-f", "null", "-"]
EDGE_S = 0.03  # окно, в котором ищется край звука: обрыв, кодек, округление до кадра


@pytest.fixture
def film(tmp_path: Path) -> Film:
    return Film(tmp_path)


def tone(seconds: float, hz: float, amp: float = 0.3) -> Pcm:
    t = np.arange(round(seconds * RATE)) / RATE
    return (amp * np.sin(2 * np.pi * hz * t)).astype(np.float32)


def library(film: Film, **sounds: tuple[Pcm, bool]) -> None:
    """Файлы фонотеки в sounds/ и их список: имя — звук и музыка ли это."""
    listed = {}
    for name, (pcm, music) in sounds.items():
        file = film.root / "sounds" / f"{name}.flac"
        file.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "f32le", "-ac", "1", "-ar", str(RATE), "-i", "-", "-y", str(file)],
            input=pcm.tobytes(),
            check=True,
        )
        sha = hashlib.sha256(file.read_bytes()).hexdigest()
        listed[name] = {"file": file.name, "music": music, "source": "проба", "license": "своё", "sha256": sha}
    write(film.root / "series/sounds.yaml", yaml.safe_dump(listed, allow_unicode=True))


def score(film: Film, scenes: dict[int, list[dict[str, Any]]], pauses: dict[str, float] | None = None) -> None:
    told = {"pauses": PAUSES if pauses is None else pauses, "scenes": scenes}
    write(film.root / "cases/c/sound.yaml", json.dumps(told))


def read(file: Path) -> Pcm:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(file), "-f", "f32le", "-ac", "1", "-ar", str(RATE), "-"],
        capture_output=True,
        check=True,
    ).stdout
    return np.frombuffer(raw, np.float32)


def lufs(pcm: Pcm) -> float:
    """Громкость по EBU R128, измеренная отдельно от сведения."""
    run = subprocess.run(
        ["ffmpeg", "-nostats", "-f", "f32le", "-ac", "1", "-ar", str(RATE), "-i", "-", *EBUR128],
        input=pcm.astype(np.float32).tobytes(),
        capture_output=True,
        check=True,
    )
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", run.stderr.decode())[-1])


def episode(film: Film) -> Any:
    found: Any = json.loads((film.root / "out/c/timeline.json").read_text(encoding="utf-8"))
    return found


def lines(film: Film, scene: int) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = [e for e in episode(film)["scenes"][scene - 1]["events"] if e["kind"] == "line"]
    return found


def remark(film: Film, text: str) -> dict[str, Any]:
    events: list[dict[str, Any]] = [e for s in episode(film)["scenes"] for e in s["events"]]
    (found,) = [e for e in events if e["kind"] == "remark" and e["text"] == text]
    return found


def added(film: Film, number: int | None = None) -> Pcm:
    """То, что сведение прибавило к голосам: звук черновика без голосов серии."""
    film.graphics.draft(number)
    mixed = read(film.root / "out/c/film" / ("sound.flac" if number is None else f"sound-scene-{number:02d}.flac"))
    start = 0 if number is None else begin(film, number)
    voice = read(film.root / "out/c/episode.flac")[start : start + len(mixed)]
    return mixed[: len(voice)] - voice


def begin(film: Film, number: int) -> int:
    """Отсчёт, с которого начинается сцена в черновике: её первый кадр."""
    fps = film.studio.config.graphics.frame.fps
    start: float = episode(film)["scenes"][number - 1]["start_s"]
    return round(round(start * fps) * RATE / fps)


def loud(pcm: Pcm, window_s: float = 0.01) -> list[int]:
    """Начала окон, где звук слышен."""
    w = round(window_s * RATE)
    peaks = np.abs(pcm[: len(pcm) // w * w]).reshape(-1, w).max(axis=1)
    return [int(i) * w for i in np.flatnonzero(peaks > 1e-3)]


def strength(pcm: Pcm, hz: float) -> float:
    """Сила тона hz в отрезке."""
    t = np.arange(len(pcm)) / RATE
    return float(abs(np.dot(pcm, np.exp(-2j * np.pi * hz * t))) * 2 / max(1, len(pcm)))


def at(seconds: float) -> int:
    return round(seconds * RATE)


# --------------------------------------------------------------------------------------------- паузы (US-5.3, ФТ-12)


def test_longer_pause_of_a_remark_moves_the_lines_and_costs_nothing(tmp_path: Path) -> None:
    """US-5.3: пауза из sound.yaml меняет время реплик, а отрывки — те же, знаки не тратятся."""
    project = Project(tmp_path)
    project.studio.voice(None)
    paid, before = len(project.service.calls), project.seconds("episode.mp3")
    clock = json.loads((tmp_path / "out/c/timeline.json").read_text(encoding="utf-8"))

    write(tmp_path / "cases/c/sound.yaml", json.dumps({"pauses": {CLOCK: 4, "A pause.": 2.5}}))
    project.studio.voice(None)

    assert len(project.service.calls) == paid, "пересборка ничего не купила"
    told = json.loads((tmp_path / "out/c/timeline.json").read_text(encoding="utf-8"))
    remarks = {e["text"]: e for s in told["scenes"] for e in s["events"] if e["kind"] == "remark"}
    assert remarks[CLOCK]["end_s"] - remarks[CLOCK]["start_s"] == pytest.approx(4, abs=0.05)
    assert remarks["A pause."]["end_s"] - remarks["A pause."]["start_s"] == pytest.approx(2.5, abs=0.25)
    first = {e["text"]: e["start_s"] for e in clock["scenes"][1]["events"] if e["kind"] == "line"}
    now = {e["text"]: e["start_s"] for e in told["scenes"][1]["events"] if e["kind"] == "line"}
    shift = now[next(iter(now))] - first[next(iter(first))]
    assert shift == pytest.approx(-6 + 1.8, abs=0.1), "вторая сцена сдвинулась на разницу пауз"
    assert project.seconds("episode.mp3") == pytest.approx(before + shift, abs=0.1)


@pytest.mark.parametrize(
    ("pauses", "lengths"),
    [
        ({"Titles.": 6, "A long table.": 2}, (6, 2)),
        ({"Titles.": 6}, (6, 0)),  # у второй своей паузы нет: её картина начинается с первых слов
        ({"A long table.": 2}, (0, 2)),
        ({}, None),  # делить нечем: тишина у них общая
    ],
)
def test_remarks_in_a_row_share_the_silence_by_their_own_pauses(
    tmp_path: Path, pauses: dict[str, float], lengths: tuple[float, float] | None
) -> None:
    """Заставка и следующая за ней картина — не одно и то же время: план второй начинается, где кончилась первая."""
    project = Project(tmp_path)
    project.script(SCRIPT.replace("*A pause.*", "*Titles.*\n\n*A long table.*"))
    project.score({"pauses": {CLOCK: 10, **pauses}})
    project.studio.voice(None)
    told = json.loads((tmp_path / "out/c/timeline.json").read_text(encoding="utf-8"))
    events = told["scenes"][0]["events"]
    at = next(i for i, event in enumerate(events) if event["text"] == "Titles.")
    before, titles, table, after = events[at - 1 : at + 3]
    assert (titles["start_s"], table["end_s"]) == (before["end_s"], after["start_s"])
    if lengths is None:
        assert (titles["start_s"], titles["end_s"]) == (table["start_s"], table["end_s"])
        return
    assert titles["end_s"] == table["start_s"]
    assert titles["end_s"] - titles["start_s"] == pytest.approx(lengths[0], abs=0.01)
    assert table["end_s"] - table["start_s"] == pytest.approx(lengths[1], abs=0.25)


def test_pause_of_a_remark_the_script_does_not_have_is_refused(tmp_path: Path) -> None:
    project = Project(tmp_path)
    write(tmp_path / "cases/c/sound.yaml", json.dumps({"pauses": {"Ten seconds. The clok.": 10}}))
    with pytest.raises(DetectiveError, match=r"паузы у ремарок, которых нет в сценарии: Ten seconds\. The clok\."):
        project.studio.voice(None)


# ------------------------------------------------------------------------------------------- сведение (US-5.1, 5.2)


def test_music_goes_under_the_speech_and_comes_back_in_the_pause(film: Film) -> None:
    """US-5.1: под речью музыка тише голоса не меньше чем на 15 дБ, в долгой паузе — громче."""
    library(film, gramophone=(tone(30, 440), True))
    score(film, {1: [{"play": "gramophone", "at": "start", "to": {"remark": CLOCK, "edge": "end"}, "level": -6}]})
    music = added(film, 1)
    voice = read(film.root / "out/c/episode.flac")[: len(music)]

    spoken = lines(film, 1)
    speech = np.concatenate([music[at(e["start_s"]) : at(e["end_s"])] for e in spoken])
    said = np.concatenate([voice[at(e["start_s"]) : at(e["end_s"])] for e in spoken])
    assert lufs(said) - lufs(speech) >= 15
    pause = remark(film, CLOCK)
    open_part = music[at(pause["start_s"] + 1) : at(pause["end_s"] - 2)]
    assert lufs(open_part) - lufs(speech) >= 10, "в паузе музыка возвращается"
    assert lufs(open_part) == pytest.approx(lufs(said) - 6, abs=1.5), "громкость к голосу — по level"
    assert any("музыка под речью тише голоса на" in line for line in film.said)


def test_music_of_its_own_under_the_speech_is_quieter_by_its_own_level(film: Film) -> None:
    """У звука своя громкость под речью: under вместо общей; в паузе — та же level."""
    library(film, gramophone=(tone(30, 440), True))
    to = {"remark": CLOCK, "edge": "end"}
    score(film, {1: [{"play": "gramophone", "at": "start", "to": to, "level": -6, "under": -24}]})
    music = added(film, 1)
    voice = read(film.root / "out/c/episode.flac")[: len(music)]
    spoken = lines(film, 1)
    speech = np.concatenate([music[at(e["start_s"]) : at(e["end_s"])] for e in spoken])
    said = np.concatenate([voice[at(e["start_s"]) : at(e["end_s"])] for e in spoken])
    assert lufs(said) - lufs(speech) == pytest.approx(24, abs=2)
    pause = remark(film, CLOCK)
    assert lufs(music[at(pause["start_s"] + 1) : at(pause["end_s"] - 2)]) == pytest.approx(lufs(said) - 6, abs=1.5)


def test_noise_starts_and_breaks_off_in_its_places(film: Film) -> None:
    """US-5.1: шум звучит с ремарки до слов, на словах обрывается."""
    library(film, hum=(tone(20, 1000), False))
    sound = {"play": "hum", "at": {"remark": "A pause."}, "to": LAST[:15], "end": "cut", "level": -10}
    score(film, {1: [sound]})
    heard = loud(added(film, 1))

    (last,) = [e for e in lines(film, 1) if e["text"] == LAST]
    assert heard[0] == pytest.approx(at(remark(film, "A pause.")["start_s"]), abs=at(EDGE_S))
    assert heard[-1] == pytest.approx(at(last["start_s"]), abs=at(EDGE_S))


def test_same_sound_in_two_scenes_is_the_same_and_scene_is_cut_out_of_the_episode(film: Film) -> None:
    """US-5.2: крик в двух сценах один и тот же; звук сцены — тот же, что у неё в серии."""
    scream = tone(0.5, 700) * np.linspace(1, 0, at(0.5), dtype=np.float32)
    library(film, scream=(scream, False))
    score(
        film,
        {
            1: [{"play": "scream", "at": {"remark": "A pause."}, "level": -3}],
            2: [{"play": "scream", "at": "start", "level": -3}],
        },
    )
    whole = added(film)
    first, second = at(remark(film, "A pause.")["start_s"]), at(episode(film)["scenes"][1]["start_s"])
    pencil = next(w for e in lines(film, 2) for w in e["words"] if w["text"] == "scene")
    n = at(pencil["start_s"] - EDGE_S) - second  # дальше в сцене 2 пишет карандаш — с кадра, ближайшего к слову
    assert n > at(0.1)
    assert np.allclose(whole[first : first + n], whole[second : second + n], atol=1e-3)

    scene, start = added(film, 2), begin(film, 2)
    assert np.allclose(scene[: n + second - start], whole[start : second + n], atol=1e-3)


def test_sound_does_not_outlive_its_scene(film: Film) -> None:
    library(film, hum=(tone(30, 1000), False))
    score(film, {1: [{"play": "hum", "at": {"remark": CLOCK}, "level": -10}]})
    mixed, second = added(film), begin(film, 2)
    assert strength(mixed[second - at(2) : second - at(1.6)], 1000) > 0.01, "гул звучит до конца сцены"
    assert strength(mixed[second : second + at(1)], 1000) < 1e-4, "и в следующей не звучит"


def test_event_of_the_storyboard_sounds_on_its_word(film: Film) -> None:
    """Карандаш пишет строку описи там, где её пишет картинка."""
    score(film, {})
    heard = loud(added(film, 2))
    words = [w for e in lines(film, 2) for w in e["words"]]
    (begins,) = [w for w in words if w["text"].startswith("begins")]
    (scene,) = [w for w in words if w["text"] == "scene"]
    fps = film.studio.config.graphics.frame.fps
    assert heard[0] == pytest.approx(at(scene["start_s"]) - begin(film, 2), abs=at(1 / fps + EDGE_S))
    assert begins["start_s"] > scene["start_s"]


def test_draft_goes_without_a_missing_file_and_film_is_refused(film: Film) -> None:
    library(film)
    write(
        film.root / "series/sounds.yaml",
        yaml.safe_dump({"scream": {"file": "scream.wav", "source": "s", "license": "l", "sha256": "0" * 64}}),
    )
    score(film, {1: [{"play": "scream", "at": {"remark": "A pause."}, "level": -3}]})
    film.graphics.draft(1)
    assert any("без звуков, их файлов нет: scream (sounds/scream.wav)" in line for line in film.said)
    with pytest.raises(DetectiveError, match=r"нет файлов звуков: scream \(sounds/scream.wav\)"):
        film.graphics.film(1)


def test_file_that_is_not_the_listed_one_is_refused(film: Film) -> None:
    library(film, hum=(tone(1, 1000), False))
    (film.root / "sounds/hum.flac").write_bytes(b"other")
    score(film, {1: [{"play": "hum", "at": "start", "level": -10}]})
    with pytest.raises(DetectiveError, match="сумма не та"):
        film.graphics.draft(1)


def test_sound_from_beyond_the_end_of_its_file_is_refused(film: Film) -> None:
    """Раньше звука просто не было, и никто об этом не говорил."""
    library(film, hum=(tone(1, 1000), False))
    score(film, {1: [{"play": "hum", "at": "start", "level": -10, "from_s": 2}]})
    with pytest.raises(DetectiveError, match=r"сцена 1: hum играет с 2 с, а файл длится 1\.0 с"):
        film.graphics.draft(1)


def test_film_with_music_too_loud_under_the_speech_is_refused_before_drawing(film: Film) -> None:
    """US-5.1: каждый слой по правилу, а вместе они громче: меряется сведение."""
    library(film, one=(tone(30, 440), True), two=(tone(30, 440), True))
    long = {"at": "start", "to": {"remark": CLOCK, "edge": "end"}, "level": -6, "under": -15}
    score(film, {1: [{"play": "one", **long}, {"play": "two", **long}]})
    film.graphics.draft(1)
    assert any("меньше 15" in line for line in film.said)
    write(film.root / "out/c/pictures/room/1.png", "png")
    film.pictures(room={"about": "x", "take": 1, "faces": "none"})
    film.graphics.draft(1)
    for plan in ("1.ann", "1.room"):
        film.graphics.accept(plan)
    calls = film.renderer.calls
    with pytest.raises(DetectiveError, match=r"музыка под речью тише голоса на \d+\.\d дБ, нужно хотя бы 15"):
        film.graphics.film(1)
    assert film.renderer.calls == calls


@pytest.mark.parametrize(
    ("sound", "problem"),
    [
        ({"play": "harp", "at": "start", "level": -3}, "такого звука нет"),
        ({"play": "hum", "at": "start"}, "нужна громкость level"),
        ({"play": "hum", "at": "nobody said this", "level": -3}, "нет слов «nobody said this»"),
        ({"play": "hum", "at": LAST[:15], "to": {"remark": "A pause."}, "level": -3}, "не позже"),
        ({"play": "hum", "at": "start", "level": -3, "record": True}, "только музыка"),
        ({"play": "hum", "at": "start", "level": -3, "under": -20}, "under — только у музыки"),
        ({"play": "tune", "at": "start", "level": -3, "under": -12}, "хотя бы на 15 дБ, а under — -12"),
    ],
)
def test_sound_that_cannot_be_placed_is_refused_before_drawing(film: Film, sound: dict[str, Any], problem: str) -> None:
    library(film, hum=(tone(1, 1000), False), tune=(tone(1, 440), True))
    score(film, {1: [sound]})
    with pytest.raises(
        DetectiveError, match=f"звук не сходится:\\n  сцена 1, звук 1 \\({sound['play']}\\): .*{problem}"
    ):
        film.graphics.shots(None)
    assert film.renderer.calls == 0


@pytest.mark.parametrize(
    ("sound", "problem"),
    [
        ({"play": "hum", "at": "start", "loop": True, "level": -3}, "повторять файл можно только до места to"),
        ({"play": "pencil", "at": "start"}, "pencil звучит до места to"),
        ({"play": "flash", "at": "start", "to": LAST[:15]}, "flash звучит один раз"),
    ],
)
def test_sound_yaml_out_of_shape_is_refused(film: Film, sound: dict[str, Any], problem: str) -> None:
    score(film, {1: [sound]})
    with pytest.raises(DetectiveError, match=problem):
        film.graphics.shots(None)


def test_shots_tells_where_each_sound_is(film: Film) -> None:
    library(film, hum=(tone(20, 1000), False))
    score(film, {1: [{"play": "hum", "at": {"remark": "A pause."}, "to": LAST[:15], "end": "cut", "level": -10}]})
    film.graphics.shots(None)
    assert any(re.search(r"звук \d:\d\d\.\d–\d:\d\d\.\d  hum  -10 дБ, обрыв", line) for line in film.said)


def test_record_is_narrow_and_crackles(film: Film) -> None:
    """Пластинка: низа нет, а в тишине между нотами слышен треск."""
    notes = np.concatenate([tone(0.5, 80), np.zeros(at(0.5), np.float32)] * 30)
    library(film, gramophone=(notes, True))
    to = {"remark": CLOCK, "edge": "end"}
    score(film, {1: [{"play": "gramophone", "at": "start", "to": to, "level": -6, "record": True}]})
    music = added(film, 1)
    plain = loud(music[at(2.6) : at(2.9)])
    assert plain, "между нотами — треск"


# ------------------------------------------------------------------------------------------------------ звуки кода


def test_code_sounds_are_the_same_every_time_and_as_long_as_asked() -> None:
    assert np.array_equal(synth.pencil(1.5, RATE, 7), synth.pencil(1.5, RATE, 7))
    assert len(synth.pencil(1.5, RATE, 7)) == at(1.5)
    assert len(synth.clock(4.0, RATE, 7, 1.0)) == at(4.0)
    for sound in (synth.flash(RATE, 1), synth.click(RATE, 1), synth.lamp(RATE, 1)):
        assert np.abs(sound).max() > 0.1


def test_telephone_rings_twice_and_is_silent_between_the_rings() -> None:
    ring = synth.telephone(3.0, RATE)
    assert np.abs(ring[at(0.1) : at(0.35)]).max() > 0.1
    assert np.abs(ring[at(1.6) : at(2.9)]).max() < 1e-3, "две секунды молчит"


def test_clock_ticks_once_a_period() -> None:
    heard = loud(synth.clock(3.0, RATE, 1, 1.0), 0.05)
    starts = [t for k, t in enumerate(heard) if not k or t - heard[k - 1] > at(0.05)]
    assert [round(t / RATE, 2) for t in starts] == [0.0, 1.0, 2.0]
