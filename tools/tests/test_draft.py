"""Черновик целиком: подставной отрисовщик, настоящие файлы и ffmpeg (US-4)."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from detective.config import ChromeConfig, GraphicsConfig
from detective.errors import DetectiveError
from detective.graphics.jobs import parts
from detective.graphics.renderer import Chrome
from detective.graphics.studio import GPU_LOCK, Graphics
from detective.lock import exclusive
from fakes import NEXT, REPO, SCRIPT, Project, write

ABOUT = "Тёмная комната"
LONG = "Second scene begins right now, and it goes on for quite a while, longer than anybody here expected."
TEXT = SCRIPT.replace(NEXT, LONG)
BOARDS: dict[int, list[dict[str, Any]]] = {
    1: [
        {"name": "ann", "at": "start", "show": {"view": "title", "title": "One"}},
        {"name": "room", "at": {"remark": "A pause."}, "show": {"view": "picture", "picture": "room"}},
    ],
    2: [
        {
            "name": "list",
            "at": "start",
            "show": {"view": "inventory"},
            "cues": [{"at": "scene begins", "write": 1}],
            "must": ["стекло"],
        }
    ],
}


class FakeRenderer:
    """Каждый кадр — ровного серого цвета, своего у каждого файла."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.drawn: list[str] = []  # подписи планов, чьи кадры нарисованы
        self.shades: dict[str, int] = {}
        self.calls = 0
        self.fail = False

    def draw(self, jobs: list[Path]) -> None:
        self.calls += 1
        if self.fail:
            raise DetectiveError("отрисовщик: видеокарта отказала")
        for job in (json.loads(file.read_text(encoding="utf-8")) for file in jobs):
            for shot in job["shots"]:
                for still in shot["stills"]:
                    file = self.root / still["file"]
                    if file.is_file():
                        continue
                    self.drawn.append(shot["label"])
                    self.shades[still["file"]] = shade = 30 + 35 * (len(self.shades) % 6)
                    file.parent.mkdir(parents=True, exist_ok=True)
                    size = f"{job['frame']['width']}x{job['frame']['height']}"
                    color = f"color=c=0x{shade:02x}{shade:02x}{shade:02x}:s={size}"
                    ffmpeg("-f", "lavfi", "-i", color, "-frames:v", "1", "-y", str(file))


class Film(Project):
    """Проект с раскадровкой: озвучен и готов к черновику."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.renderer = FakeRenderer(root)
        settings = yaml.safe_load((root / "tools/config.yaml").read_text(encoding="utf-8"))
        settings["graphics"]["frame"] |= {"width": 320, "height": 180}  # мельче — быстрее
        settings["graphics"]["draft"] |= {"height": 90, "preset": "ultrafast", "label_px": 6}
        settings["graphics"]["shots"]["min_s"] = 0.4  # подставные реплики коротки
        write(root / "tools/config.yaml", yaml.safe_dump(settings, allow_unicode=True))
        for file in ("tools/graphics/page/page.js", "tools/graphics/page/views/inventory.js"):
            write(root / file, f"// {file}")
        write(root / "tools/graphics/page/evidence/catalogue.json", '{"glass": {}}')
        self.pictures(room={"about": ABOUT})
        self.case("inventory.yaml", {1: {"text": "Glass", "evidence": "glass"}})
        for scene, shots in BOARDS.items():
            self.board(scene, shots)
        self.script(TEXT)
        self.studio.voice(None)

    def case(self, name: str, value: Any) -> None:
        write(self.root / "cases/c" / name, yaml.safe_dump(value, allow_unicode=True))

    def pictures(self, **entries: dict[str, Any]) -> None:
        self.case("pictures.yaml", entries)

    def board(self, scene: int, shots: list[dict[str, Any]]) -> None:
        self.case(f"shots/scene-{scene:02d}.yaml", shots)

    @property
    def graphics(self) -> Graphics:
        return Graphics(self.studio, lambda _: self.renderer, self.said.append)

    def job(self, scene: int) -> list[dict[str, Any]]:
        told = json.loads((self.root / f"out/c/film/scene-{scene:02d}.json").read_text(encoding="utf-8"))
        shots: list[dict[str, Any]] = told["shots"]
        return shots

    def redrawn(self) -> list[str]:
        """Планы, нарисованные следующим черновиком."""
        self.renderer.drawn.clear()
        self.graphics.draft(None)
        return self.renderer.drawn


@pytest.fixture
def film(tmp_path: Path) -> Film:
    return Film(tmp_path)


def ffmpeg(*args: str) -> bytes:
    done = subprocess.run(["ffmpeg", "-v", "error", *args], stdin=subprocess.DEVNULL, capture_output=True, check=True)
    return done.stdout


def brightness(file: Path) -> list[int]:
    """Яркость середины каждого кадра."""
    raw = ffmpeg("-i", str(file), "-vf", "crop=64:64,scale=1:1,format=gray", "-f", "rawvideo", "-")
    return [int(value) for value in np.frombuffer(raw, np.uint8)]


def stills(shot: dict[str, Any]) -> list[str]:
    return [still["file"] for still in shot["stills"]]


# ------------------------------------------------------------------------------------------------ черновик


def test_draft_shows_each_plan_as_a_still_in_its_time_under_the_real_sound(film: Film) -> None:
    """US-4.1: смены кадра — на своих кадрах, звук — серии."""
    out = film.graphics.draft(None)

    shades = brightness(out)
    changes = [0] + [i for i in range(1, len(shades)) if abs(shades[i] - shades[i - 1]) > 8]
    told = json.loads((film.root / "out/c/timeline.json").read_text(encoding="utf-8"))
    (remark, *_) = [e for e in told["scenes"][0]["events"] if e["kind"] == "remark"]
    words = [w for e in told["scenes"][1]["events"] for w in e.get("words", [])]
    starts = [0.0, remark["start_s"], told["scenes"][1]["start_s"], words[1]["start_s"]]
    fps = film.studio.config.graphics.frame.fps
    assert changes == [pytest.approx(at * fps, abs=1) for at in starts]
    assert len(shades) == round(told["duration_s"] * fps)

    rate = 8000
    sounds = [
        np.frombuffer(ffmpeg("-i", str(f), "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"), np.float32)
        for f in (out, film.root / "out/c/episode.mp3")
    ]
    length = min(map(len, sounds))
    assert length == pytest.approx(told["duration_s"] * rate, abs=0.1 * rate)
    quiet = [
        np.abs(s[:length]).reshape(-1, 1)[: length // 800 * 800].reshape(-1, 800).max(axis=1) < 0.05 for s in sounds
    ]
    assert np.mean(quiet[0] != quiet[1]) < 0.02, "тишина и речь — в одних и тех же местах"


def test_draft_of_a_scene_is_cut_out_of_the_episode(film: Film) -> None:
    out = film.graphics.draft(2)

    told = json.loads((film.root / "out/c/timeline.json").read_text(encoding="utf-8"))
    fps = film.studio.config.graphics.frame.fps
    length = told["duration_s"] - told["scenes"][1]["start_s"]
    assert out.name == "draft-scene-02.mp4"
    assert len(brightness(out)) == pytest.approx(length * fps, abs=1)
    assert film.renderer.drawn == ["2.1", "2.1"]


def test_number_of_the_plan_is_written_over_its_still(film: Film) -> None:
    film.graphics.draft(1)
    labels = (film.root / "out/c/film/draft.ass").read_text(encoding="utf-8")
    assert re.findall(r"label,(\S+)  (\S+)", labels) == [("1.1", "ann"), ("1.2", "room")]
    starts = re.findall(r"Dialogue: (\S+?),", labels)
    told = json.loads((film.root / "out/c/timeline.json").read_text(encoding="utf-8"))
    (remark, *_) = [e for e in told["scenes"][0]["events"] if e["kind"] == "remark"]
    hours, minutes, seconds = starts[1].split(":")
    fps = film.studio.config.graphics.frame.fps
    shown = (int(hours) * 3600 + int(minutes) * 60 + float(seconds)) * fps
    assert 0 < round(remark["start_s"] * fps) - shown < 1, "подпись не отстаёт от картинки"


def test_plan_without_its_picture_is_a_card_and_the_draft_is_still_made(film: Film) -> None:
    """US-4.2."""
    film.graphics.draft(1)
    view = film.job(1)[1]["view"]
    assert (view["kind"], view["about"]) == ("card", ABOUT)
    assert any("без картинки 1" in line for line in film.said)

    write(film.root / "out/c/pictures/room/2.png", "png")
    film.pictures(room={"about": ABOUT, "take": 2})
    film.renderer.drawn.clear()
    film.graphics.draft(1)
    assert film.job(1)[1]["view"]["image"] == "out/c/pictures/room/2.png"
    assert film.renderer.drawn == ["1.2"]


def test_view_not_written_yet_is_a_card(film: Film) -> None:
    film.board(2, [{"name": "house", "at": "start", "show": {"view": "house", "about": "План дома"}, "never": ["кот"]}])
    film.graphics.draft(2)
    view = film.job(2)[0]["view"]
    assert (view["kind"], view["about"], view["never"]) == ("card", "План дома", ["кот"])


def test_event_is_a_still_of_its_own(film: Film) -> None:
    film.graphics.draft(2)
    (shot,) = film.job(2)
    (event,) = shot["view"]["events"]
    assert [still["frame"] for still in shot["stills"]] == [0, event["end"]]
    assert (event["kind"], event["value"]) == ("write", 1)


# ------------------------------------------------------------------------------------- что рисуется заново


def test_second_draft_draws_nothing(film: Film) -> None:
    film.graphics.draft(None)
    calls = film.renderer.calls
    assert film.redrawn() == [] and film.renderer.calls == calls


def test_corrected_plan_leaves_the_others_as_they_were(film: Film) -> None:
    """US-4.3."""
    film.graphics.draft(None)
    before = [stills(shot) for scene in (1, 2) for shot in film.job(scene)]
    film.board(1, [{**BOARDS[1][0], "show": {"view": "title", "title": "Two"}}, BOARDS[1][1]])

    assert film.redrawn() == ["1.1"]
    after = [stills(shot) for scene in (1, 2) for shot in film.job(scene)]
    assert after[0] != before[0] and after[1:] == before[1:]


def test_new_plan_changes_numbers_but_not_the_stills_of_the_others(film: Film) -> None:
    film.graphics.draft(None)
    extra = {"name": "ben", "at": "I am Ben", "show": {"view": "title", "title": "Ben"}}
    film.board(1, [BOARDS[1][0], extra, BOARDS[1][1]])
    assert film.redrawn() == ["1.1", "1.2"], "первый стал короче, второй — новый; третий не тронут"


def test_longer_line_changes_its_plan_and_only_shifts_the_rest(film: Film) -> None:
    """US-1.2: сдвиг всей сцены готовых кадров не портит."""
    film.graphics.draft(None)
    film.script(TEXT.replace("for a while here", "for a while longer, up to a second more, and here"))
    film.studio.voice(None)
    assert film.redrawn() == ["1.1"]


def test_changed_module_redraws_the_plans_that_use_it(film: Film) -> None:
    film.graphics.draft(None)
    write(film.root / "tools/graphics/page/views/inventory.js", "// почерк крупнее")
    assert set(film.redrawn()) == {"2.1"}


def test_replaced_picture_redraws_its_plan(film: Film) -> None:
    film.pictures(room={"about": ABOUT, "take": 1})
    write(film.root / "out/c/pictures/room/1.png", "one")
    film.graphics.draft(None)
    write(film.root / "out/c/pictures/room/1.png", "another")
    assert film.redrawn() == ["1.2"]


def test_stills_no_plan_needs_are_removed(film: Film) -> None:
    film.graphics.draft(None)
    stale = [film.root / file for file in stills(film.job(1)[0])]
    film.board(1, [{**BOARDS[1][0], "show": {"view": "title", "title": "Two"}}, BOARDS[1][1]])
    film.graphics.draft(None)
    assert not any(file.exists() for file in stale)
    assert all((film.root / file).is_file() for shot in film.job(1) for file in stills(shot))


def test_module_is_followed_to_everything_it_takes(tmp_path: Path) -> None:
    write(tmp_path / "views/a.js", "import { x } from '../kit.js';\nimport {\n  y,\n} from './b.js';")
    write(tmp_path / "views/b.js", "const u = new URL('../paper.jpg', import.meta.url); import(`./views/${k}.js`);")
    write(tmp_path / "kit.js", "import entries from './list.json' with { type: 'json' };")
    write(tmp_path / "list.json", "{}")
    write(tmp_path / "paper.jpg", "jpg")
    write(tmp_path / "other.js", "")
    found = {file.relative_to(tmp_path).as_posix() for file in parts(tmp_path / "views/a.js")}
    assert found == {"views/a.js", "views/b.js", "kit.js", "list.json", "paper.jpg"}


# ------------------------------------------------------------------------------------------------- отказы


def test_board_that_does_not_fit_is_refused_before_anything_is_drawn(film: Film) -> None:
    """US-1.3."""
    film.board(1, [BOARDS[1][0], {**BOARDS[1][1], "at": "Nobody said this"}])
    with pytest.raises(DetectiveError, match=r"план 1\.2 room"):
        film.graphics.draft(None)
    assert film.renderer.calls == 0


@pytest.mark.parametrize("change", ["retake", "choose", "scene", "voices", "sound", "episode"])
def test_sound_and_time_of_different_builds_are_refused(film: Film, change: str) -> None:
    studio = film.studio
    match change:
        case "retake":
            studio.retake(2, 1)
        case "choose":
            studio.retake(2, 1)
            film.studio.voice(None)
            film.graphics.shots(None)
            studio.choose(2, 1, 1)
        case "scene":
            film.script(TEXT.replace("right now", "a bit later"))
            film.studio.voice(2)
        case "voices":
            film.voices("{voice: a, name: A, tempo: 0.8}")
        case "sound":
            (film.root / "out/c/episode.mp3").write_bytes(b"other")
        case "episode":
            (film.root / "out/c/timeline.json").unlink()
    with pytest.raises(DetectiveError, match="сначала voice"):
        film.graphics.draft(None)
    assert film.renderer.calls == 0

    film.studio.voice(None)
    film.graphics.draft(None)


def test_voicing_the_same_again_spoils_nothing(film: Film) -> None:
    film.studio.voice(2)
    film.graphics.shots(None)


def test_refused_renderer_leaves_no_draft(film: Film) -> None:
    film.renderer.fail = True
    with pytest.raises(DetectiveError, match="видеокарта отказала"):
        film.graphics.draft(None)
    assert not (film.root / "out/c/film/draft.mp4").exists()


def test_busy_videocard_is_refused(film: Film) -> None:
    with exclusive(film.root / GPU_LOCK, "занято"), pytest.raises(DetectiveError, match="видеокарта занята"):
        film.graphics.draft(None)
    assert film.renderer.calls == 0


def test_scene_that_does_not_exist_is_refused(film: Film) -> None:
    with pytest.raises(DetectiveError, match="сцены 7 нет"):
        film.graphics.draft(7)


def test_shots_prints_the_plans_and_draws_nothing(film: Film) -> None:
    film.said.clear()
    film.graphics.shots(None)
    said = "\n".join(film.said)
    assert film.renderer.calls == 0
    assert "room: picture room  [нет картинки room]" in said
    assert "write 1 — «scene begins»" in said
    assert "самый долгий кадр без перемен" in said


# -------------------------------------------------------------------------------------------- отрисовщик


CHROME = ChromeConfig(program="chrome.exe", port=1, start_s=1, frame_s=1)


def chrome(root: Path, said: list[str]) -> Chrome:
    return Chrome(root, CHROME, said.append)


def programs(root: Path, monkeypatch: pytest.MonkeyPatch, node: str) -> None:
    """Подставные программы: node делает то, что велено."""
    for name, body in (("node", node), ("wslpath", "echo 'E:\\profile'")):
        write(root / "bin" / name, f"#!/bin/sh\n{body}\n")
        (root / "bin" / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{root / 'bin'}:/usr/bin:/bin")


def test_renderer_not_installed_is_refused(tmp_path: Path) -> None:
    with pytest.raises(DetectiveError, match="npm ci"):
        chrome(tmp_path, []).draw([])


def test_complaint_of_the_renderer_is_the_reason_of_the_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "tools/graphics/node_modules").mkdir(parents=True)
    programs(tmp_path, monkeypatch, "echo 'план 1.1'; echo 'Chrome рисует процессором' >&2; exit 1")
    said: list[str] = []
    with pytest.raises(DetectiveError, match="отрисовщик: Chrome рисует процессором"):
        chrome(tmp_path, said).draw([tmp_path / "job.json"])
    assert said == ["  план 1.1"]


def test_settings_of_the_repository_are_in_form(film: Film) -> None:
    assert isinstance(film.studio.config.graphics, GraphicsConfig)
    assert (REPO / "tools/graphics/src/render.js").is_file()
