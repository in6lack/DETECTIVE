"""Чистовик: ролики планов, склейка со звуком без потерь, громкость (US-1, ФТ-3, ФТ-11)."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from detective.errors import DetectiveError
from detective.graphics.studio import GPU_LOCK
from detective.lock import exclusive
from fakes import write
from film import ABOUT, BOARDS, Film, ffmpeg

TOLERANCE_LU = 1.0  # КУ-4: −14 LUFS ±1
CEILING_DB = -1.0  # истинный пик для YouTube


@pytest.fixture
def film(tmp_path: Path) -> Film:
    """Все планы нарисованы и сверены: чистовик можно собирать."""
    film = Film(tmp_path)
    write(film.root / "out/c/pictures/room/1.png", "png")
    film.pictures(room={"about": ABOUT, "take": 1, "faces": "none"})
    accept_all(film)
    return film


def accept_all(film: Film) -> None:
    film.graphics.draft(None)
    for scene, shots in BOARDS.items():
        for shot in shots:
            film.graphics.accept(f"{scene}.{shot['name']}")


def told(film: Film) -> dict[str, object]:
    found: dict[str, object] = json.loads((film.root / "out/c/timeline.json").read_text(encoding="utf-8"))
    return found


def fps(film: Film) -> int:
    return film.studio.config.graphics.frame.fps


def shades(file: Path) -> list[int]:
    """Яркость середины каждого кадра."""
    raw = ffmpeg("-i", str(file), "-vf", "crop=64:64,scale=1:1,format=gray", "-f", "rawvideo", "-")
    return [int(value) for value in np.frombuffer(raw, np.uint8)]


def changes(values: list[int]) -> list[int]:
    return [0] + [i for i in range(1, len(values)) if abs(values[i] - values[i - 1]) > 8]


def sound(file: Path, rate: int = 8000) -> np.ndarray[tuple[int], np.dtype[np.float32]]:
    return np.frombuffer(ffmpeg("-i", str(file), "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"), np.float32)


def silent(pcm: np.ndarray[tuple[int], np.dtype[np.float32]], window: int = 800) -> list[bool]:
    """Тихие окна записи: тише двадцатой доли её пика."""
    peaks = np.abs(pcm[: len(pcm) // window * window]).reshape(-1, window).max(axis=1)
    return [bool(peak < 0.05 * np.abs(pcm).max()) for peak in peaks]


def measured(file: Path) -> tuple[float, float]:
    """Громкость и истинный пик готового файла, измеренные отдельно от сборки."""
    run = subprocess.run(
        ["ffmpeg", "-nostats", "-i", str(file), "-af", "ebur128=peak=true", "-f", "null", "-"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=True,
    )
    told = run.stderr.decode()
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", told)[-1]), float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", told)[-1])


# ------------------------------------------------------------------------------------------------ чистовик


def test_episode_changes_plans_on_their_words_with_the_sound_of_the_episode(film: Film) -> None:
    """US-1.1, US-1.4, КУ-4: смены планов — на своих словах во всех сценах, звук — серии, громкость — для YouTube."""
    out = film.graphics.film(None)

    timeline = told(film)
    scenes = timeline["scenes"]
    assert isinstance(scenes, list)
    (remark, *_) = [e for e in scenes[0]["events"] if e["kind"] == "remark"]
    words = [w for e in scenes[1]["events"] for w in e.get("words", [])]
    starts = [0.0, remark["start_s"], scenes[1]["start_s"]]
    seen = shades(out)
    assert changes(seen) == [round(at * fps(film)) for at in starts], "смены кадра — точно на кадрах планов"
    assert len(seen) == round(float(str(timeline["duration_s"])) * fps(film))
    assert words, "у второй сцены есть слова"

    made, source = sound(out), sound(film.root / "out/c/episode.flac")
    length = min(len(made), len(source))
    assert abs(len(made) - len(source)) < 0.05 * 8000
    quiet = [silent(s[:length]) for s in (made, source)]
    assert np.mean(np.array(quiet[0]) != np.array(quiet[1])) < 0.03, "речь и тишина — там же, где в серии"
    loudness, peak = measured(out)
    assert loudness == pytest.approx(-14, abs=TOLERANCE_LU)
    assert peak <= CEILING_DB
    assert any(f"громкость {loudness:.1f} LUFS, пик" in line for line in film.said)


def test_scene_is_the_same_as_its_part_of_the_episode(film: Film) -> None:
    """Граница сцен одинакова в сцене и в серии."""
    whole = shades(film.graphics.film(None))
    scene = shades(film.graphics.film(2))
    start = round(float(told(film)["scenes"][1]["start_s"]) * fps(film))  # type: ignore[index]
    assert scene == whole[start:]


def test_episode_film_writes_subtitles_by_the_times_of_its_lines(film: Film) -> None:
    """US-1.3, ФТ-4: субтитры — рядом с чистовиком всей серии, по тому же времени реплик; у сцены их нет."""
    film.graphics.film(2)
    assert not (film.root / "out/c/film/episode.en.srt").exists()

    film.graphics.film(None)
    srt = (film.root / "out/c/film/episode.en.srt").read_text(encoding="utf-8")
    lines = [e for s in told(film)["scenes"] for e in s["events"] if e["kind"] == "line"]  # type: ignore[attr-defined]
    shown = " ".join(re.sub(r"^\d+\n.+ --> .+\n", "", block).replace("\n", " ") for block in srt.split("\n\n"))
    assert shown.strip() == " ".join(line["text"] for line in lines), "все реплики, текстом сценария"
    first = re.match(r"1\n(\d\d):(\d\d):(\d\d),(\d{3}) -->", srt)
    assert first is not None
    hours, minutes, seconds, ms = map(int, first.groups())
    assert hours * 3600 + minutes * 60 + seconds + ms / 1000 == lines[0]["words"][0]["start_s"]
    assert any(said.startswith("субтитры — титров ") for said in film.said)


def test_line_that_does_not_fit_the_titles_stops_the_film_before_drawing(film: Film) -> None:
    calls = film.renderer.calls
    found = yaml.safe_load((film.root / "tools/config.yaml").read_text(encoding="utf-8"))
    found["release"]["subtitles"]["line_chars"] = 5
    write(film.root / "tools/config.yaml", yaml.safe_dump(found, allow_unicode=True))
    with pytest.raises(DetectiveError, match="слово не помещается в титр"):
        film.graphics.film(None)
    assert film.renderer.calls == calls
    assert not (film.root / "out/c/film/episode.mp4").exists()


def test_second_film_draws_nothing_and_a_corrected_plan_is_drawn_alone(film: Film) -> None:
    """ФТ-3."""
    film.graphics.film(None)
    film.renderer.drawn.clear()
    film.graphics.film(None)
    assert film.renderer.drawn == []

    film.board(1, [{**BOARDS[1][0], "show": {"view": "title", "title": "Two"}}, BOARDS[1][1]])
    accept_all(film)
    film.renderer.drawn.clear()
    film.graphics.film(None)
    assert film.renderer.drawn == ["1.1"]


def test_broken_off_film_goes_on_from_the_finished_plans(film: Film) -> None:
    film.renderer.fail_after = 1
    with pytest.raises(DetectiveError, match="видеокарта отказала"):
        film.graphics.film(None)
    assert not (film.root / "out/c/film/episode.mp4").exists()

    film.renderer.fail_after = None
    film.renderer.drawn.clear()
    film.graphics.film(None)
    assert film.renderer.drawn == ["1.2", "2.1"]


def test_draft_and_film_keep_each_other_s_files(film: Film) -> None:
    film.graphics.film(None)
    clips = sorted(film.root.glob("out/c/film/scene-*/*/clip-*.mp4"))
    film.renderer.drawn.clear()
    film.graphics.draft(None)
    assert film.renderer.drawn == [] and all(clip.is_file() for clip in clips)


def test_other_compression_redraws_the_clips_and_removes_the_old_ones(film: Film) -> None:
    film.graphics.film(None)
    old = sorted(film.root.glob("out/c/film/scene-*/*/clip-*.mp4"))
    half = old[0].with_name(".clip-x.7.tmp.mp4")
    half.write_bytes(b"half")  # запись оборвалась
    settings = yaml.safe_load((film.root / "tools/config.yaml").read_text(encoding="utf-8"))
    settings["graphics"]["film"]["crf"] = 30
    write(film.root / "tools/config.yaml", yaml.safe_dump(settings, allow_unicode=True))

    film.renderer.drawn.clear()
    film.graphics.film(None)
    assert film.renderer.drawn == ["1.1", "1.2", "2.1"], "сверять заново незачем: на экране то же"
    new = sorted(film.root.glob("out/c/film/scene-*/*/clip-*.mp4"))
    assert len(new) == len(old) and not set(new) & set(old) and not half.exists()


# ------------------------------------------------------------------------------------------------- отказы


def test_plan_without_its_picture_is_refused(film: Film) -> None:
    """Граничный случай: иллюстрации нет — отказ со списком недостающих."""
    film.pictures(room={"about": ABOUT})
    calls = film.renderer.calls
    with pytest.raises(DetectiveError) as refused:
        film.graphics.film(None)
    assert "план 1.2 room: нет картинки room" in str(refused.value)
    assert film.renderer.calls == calls


def test_plan_not_accepted_is_refused(film: Film) -> None:
    """ФТ-11: план без отметки о сверке в чистовик не попадает."""
    film.board(2, [{**BOARDS[2][0], "must": ["стекло", "свет"]}])
    calls = film.renderer.calls
    with pytest.raises(DetectiveError, match=r"план 2\.1 list: не сверен"):
        film.graphics.film(2)
    assert film.renderer.calls == calls
    assert not (film.root / "out/c/film/scene-02.mp4").exists()


def test_busy_videocard_is_refused(film: Film) -> None:
    with exclusive(film.root / GPU_LOCK, "занято"), pytest.raises(DetectiveError, match="видеокарта занята"):
        film.graphics.film(None)


def settings(film: Film, change: Callable[[dict[str, Any]], None]) -> None:
    found = yaml.safe_load((film.root / "tools/config.yaml").read_text(encoding="utf-8"))
    change(found["graphics"])
    write(film.root / "tools/config.yaml", yaml.safe_dump(found, allow_unicode=True))


def test_sound_is_opus(film: Film) -> None:
    """BACKLOG 13: встроенный в ffmpeg кодер AAC щёлкал на голосе."""
    for out in (film.graphics.film(None), film.graphics.draft(None)):
        assert codec_of(out) == "opus"


def test_peak_above_the_allowed_is_refused_and_leaves_nothing(film: Film) -> None:
    """BACKLOG 13: чистовик сцены 2 вышел с пиком +2,7 дБ, и film только напечатал его."""
    settings(film, lambda g: g["film"]["loudness"].update(peak_max_db=-20))
    with pytest.raises(DetectiveError, match=r"пик -\d+\.\d дБ выше допустимого -20"):
        film.graphics.film(None)
    assert not (film.root / "out/c/film/episode.mp4").exists()
    assert list((film.root / "out/c/film").glob(".*.tmp.*")) == []


@pytest.mark.parametrize("command", ["film", "draft"])
def test_sound_the_encoder_spoiled_is_refused_and_leaves_nothing(film: Film, command: str) -> None:
    """BACKLOG 13: щелчки кодера в сцене 2 прошли молча. Допуск меньше обычной ошибки — отказ на любом сжатии."""
    out = film.root / "out/c/film" / {"film": "episode.mp4", "draft": "draft.mp4"}[command]
    out.unlink(missing_ok=True)
    settings(film, lambda g: g["codec"].update(click=1e-6))
    with pytest.raises(DetectiveError, match="кодер исказил звук"):
        getattr(film.graphics, command)(None)
    assert not out.exists()
    assert list((film.root / "out/c/film").glob(".*.tmp.*")) == []


def codec_of(file: Path) -> str:
    run = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "stream=codec_name",
            "-of",
            "csv=p=0",
            str(file),
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    return run.stdout.strip()


def test_sound_of_another_build_is_refused(film: Film) -> None:
    (film.root / "out/c/episode.flac").write_bytes(b"other")
    with pytest.raises(DetectiveError, match="сначала voice"):
        film.graphics.film(None)
