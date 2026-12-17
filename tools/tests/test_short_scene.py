"""Картинка короткой загадки (`docs/TZ/shorts.md`, этапы 2а и 2б): вертикальный кадр, комикс по состоянию сцены,
собранное для страницы, — камера плана, надпись рубрики, черновик загадки и отпечатки сверки её планов (ФТ-16)."""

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

import fakes
from detective import loudness
from detective.config import Config, load, work_graphics
from detective.errors import DetectiveError
from detective.graphics import video
from detective.graphics.episode import Place, find
from detective.graphics.jobs import between
from detective.graphics.plans import longest_still
from detective.graphics.scenery import Book, _Scene, aim
from detective.graphics.storyboard import LIMITS
from detective.graphics.studio import Graphics
from fakes import ANN, LAST, NUDGE, QUESTION, REPO, TIMER, Project, short, write
from film import ABOUT, FakeGenerator, FakeRenderer, Film

CONFIG = load(REPO / "tools/config.yaml", Config)
FPS = CONFIG.shorts.frame.fps
NS = 'xmlns="http://www.w3.org/2000/svg"'
PARTS = f"""<svg {NS}>
  <symbol id="lazar"><rect width="10" height="40" fill="#222"/><path d="M0 0h2v9z" fill="#b3121d"/></symbol>
  <symbol id="kira"><rect width="10" height="38" fill="#333"/></symbol>
</svg>"""
HOUSE = {"id": "house", "kind": "house", "x": [0, 6], "height": 5, "depth": 4, "recess": 0.2, "tone": 0.4}
SCENE: dict[str, Any] = {
    "objects": [
        HOUSE | {"openings": [{"x": [1, 2], "y": [0, 2.4]}]},
        {"id": "lamp", "kind": "lamp", "at": [-0.5, 2.5], "height": 4},
        {"id": "kira", "kind": "figure", "silhouette": "kira", "at": [3, 2], "height": 1.7, "hidden": True}
        | {"role": "BEN"},
    ],
    "states": {"night": {"time": "night", "lit": ["lamp"], "show": ["kira"]}, "dawn": {"time": "dawn"}},
}
PINNED = {"pins": [{"text": "The door", "at": [1.5, 1, 0], "label": [1.5, 3, 1]}]}  # метка места у картинки
FROM = {"at": [3, 3, 9], "look": [3, 1, 0], "fov": 50}
TO = {"at": [3, 2.5, 7], "look": [3, 1, 0], "fov": 45}
MOVE_S = 1.0  # ход камеры первого плана
LOOSE_LU = 10.0  # допуск громкости тестовой загадки
STOPWATCH = {"at": {"remark": TIMER}, "timer": True}  # секундомер таймера загадки
PAGE = "tools/graphics/page"
THREE = "tools/graphics/node_modules/three/package.json"


class Puzzle:
    """Загадка «c»: сцена из дома, фонаря и Киры, картинка photo — её ночь; озвучена и готова к черновику."""

    def __init__(self, root: Path) -> None:
        self.project: Project = short(root)
        self.root = root
        self.renderer = FakeRenderer(root)
        self.said: list[str] = []
        settings = yaml.safe_load((root / "tools/config.yaml").read_text(encoding="utf-8"))
        settings["shorts"]["frame"] |= {"width": 180, "height": 320}  # мельче — быстрее
        settings["shorts"] |= {"draft_height": 160, "text_min_px": 20}
        settings["graphics"]["draft"] |= {"preset": "ultrafast", "label_px": 6}
        settings["graphics"]["shots"]["min_s"] = 0.4  # подставные реплики коротки
        # подставной голос — короткие тоны: ограничитель не даёт дотянуть их до цели; громкость проверяет свой тест
        settings["graphics"]["film"]["loudness"]["tolerance_lu"] = LOOSE_LU
        self.settings(settings)
        kinds = [f"scenery/kinds/{kind}.js" for kind in ("house", "lamp", "figure")]
        for file in ("page.js", "views/scene.js", *kinds):
            write(root / PAGE / file, f"// {file}")
        write(root / PAGE / "scenery/kinds/glass.js", "// стекло: в сцене загадки его нет")
        write(root / LIMITS, (REPO / LIMITS).read_text(encoding="utf-8"))
        write(root / THREE, '{"version": "0.187.0"}')
        write(root / "series/look.yaml", "{style: Ink., like: Same people., people: {lazar: a detective}}")
        write(root / CONFIG.shorts.parts, PARTS)
        self.scene(SCENE)
        self.pictures(photo={"about": ABOUT, "state": "night"})
        camera = {"from": FROM, "to": TO, "until": MOVE_S}
        shown = {"view": "scene", "picture": "photo", "camera": camera, "caption": "Kira's Snapshot"}
        self.board(1, {"show": shown, "cues": [STOPWATCH]})
        self.board(2, {"show": {"view": "scene", "picture": "photo", "camera": {"from": FROM}}})
        self.project.studio.voice(None)

    def settings(self, settings: dict[str, Any]) -> None:
        write(self.root / "tools/config.yaml", yaml.safe_dump(settings, allow_unicode=True))

    def change_settings(self, section: str, **values: Any) -> None:
        settings = yaml.safe_load((self.root / "tools/config.yaml").read_text(encoding="utf-8"))
        settings["shorts"][section] |= values
        self.settings(settings)

    def scene(self, scene: dict[str, Any]) -> None:
        write(self.project.folder / "scene.yaml", yaml.safe_dump(scene, allow_unicode=True))

    def pictures(self, **entries: dict[str, Any]) -> None:
        write(self.project.folder / "pictures.yaml", yaml.safe_dump(entries, allow_unicode=True))

    def board(self, scene: int, shot: dict[str, Any]) -> None:
        shots = [{"name": "p", "at": "start", **shot}]
        write(self.project.folder / f"shots/scene-{scene:02d}.yaml", yaml.safe_dump(shots, allow_unicode=True))

    @property
    def graphics(self) -> Graphics:
        return Graphics(self.project.studio, lambda _: self.renderer, lambda _: FakeGenerator(), self.said.append)

    def job(self, scene: int) -> dict[str, Any]:
        told: dict[str, Any] = json.loads((self.project.out / f"film/scene-{scene:02d}.json").read_text("utf-8"))
        return told

    def unaccepted(self) -> list[str]:
        """Планы без отметки сверки — так, как их показывает shots."""
        self.said.clear()
        self.graphics.shots(None)
        return [line.split()[0] for line in self.said if "[не сверен]" in line]

    def built(self) -> list[Path]:
        """Собранные картинки загадки в out/."""
        return sorted((self.project.out / "scenes").glob("*.json"))

    def redrawn(self) -> list[str]:
        self.renderer.drawn.clear()
        self.graphics.draft(None)
        return self.renderer.drawn


@pytest.fixture
def puzzle(tmp_path: Path) -> Puzzle:
    return Puzzle(tmp_path)


PROBE = ["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height", "-of", "csv=p=0"]


def size(video: Path) -> tuple[int, int]:
    shown = subprocess.run(
        [*PROBE, str(video)],
        capture_output=True,
        text=True,
        check=True,
        stdin=subprocess.DEVNULL,
    ).stdout.strip()
    width, height = shown.split(",")
    return int(width), int(height)


# -------------------------------------------------------------------------------------------- кадр загадки


def test_short_has_its_own_frame_and_draft_and_the_case_keeps_the_series_one() -> None:
    case, puzzle = work_graphics(CONFIG, False), work_graphics(CONFIG, True)
    assert case is CONFIG.graphics
    shorts = CONFIG.shorts
    assert (puzzle.frame, puzzle.draft.height) == (shorts.frame, shorts.draft_height)
    assert puzzle.text.min_px == shorts.text_min_px
    assert puzzle.draft.model_copy(update={"height": case.draft.height}) == case.draft
    assert puzzle.model_copy(update={"frame": case.frame, "draft": case.draft, "text": case.text}) == case


@pytest.mark.parametrize("size", [(1920, 1080), (1080, 1440), (1080, 1922)], ids=["horizontal", "3:4", "almost"])
def test_frame_of_a_short_that_is_not_9_by_16_is_refused(tmp_path: Path, size: tuple[int, int]) -> None:
    """ФТ-2: кадр загадки — вертикальный 9:16; любой другой, даже вертикальный, — отказ настроек."""
    settings = yaml.safe_load((REPO / "tools/config.yaml").read_text(encoding="utf-8"))
    settings["shorts"]["frame"] |= dict(zip(("width", "height"), size, strict=True))
    write(tmp_path / "config.yaml", yaml.safe_dump(settings, allow_unicode=True))
    with pytest.raises(DetectiveError, match="кадр загадки — вертикальный 9:16"):
        load(tmp_path / "config.yaml", Config)


# ------------------------------------------------------------------------------------------- черновик сцены


def test_draft_of_a_short_is_vertical_and_its_picture_is_the_assembled_scene(puzzle: Puzzle) -> None:
    """ФТ-1, ФТ-3: кадр — из задания; картинка — состояние сцены, собранное в out/; камера и надпись — плана."""
    out = puzzle.graphics.draft(None)

    assert out == puzzle.project.out / "film/draft.mp4"
    assert size(out) == (90, 160)
    first, second = puzzle.job(1), puzzle.job(2)
    assert (first["frame"]["width"], first["frame"]["height"]) == (180, 320)
    view = first["shots"][0]["view"]
    (made,) = puzzle.built()
    assert re.fullmatch(r"photo-[0-9a-f]{16}\.json", made.name)
    assert view["kind"] == "scene" and view["scene"] == f"out/shorts/c/scenes/{made.name}"
    scene = json.loads(made.read_bytes())
    assert [thing["id"] for thing in scene["objects"]] == ["house", "lamp", "kira"]
    assert scene["objects"][1]["lit"] is True and scene["objects"][2]["svg"].startswith("<svg")
    assert view["camera"] == {"from": FROM, "to": TO, "settle": round(MOVE_S * FPS)}
    assert view["near"] == CONFIG.shorts.camera.clear_m / 2
    assert (view["caption"], view["smallest"]) == ("Kira's Snapshot", 20)
    assert "caption" not in second["shots"][0]["view"]
    assert second["shots"][0]["view"]["camera"] == {"from": FROM, "to": None, "settle": 0}


def test_draft_shows_the_move_of_the_camera_and_the_last_frame_of_the_plan(puzzle: Puzzle) -> None:
    """ФТ-10: ход камеры — кадром через draft_move_s до его конца, появление слов; последний кадр плана — на последние
    draft_last_s."""
    puzzle.graphics.draft(None)
    moving, standing = puzzle.job(1)["shots"][0], puzzle.job(2)["shots"][0]
    step, settle = max(1, round(CONFIG.shorts.draft_move_s * FPS)), round(MOVE_S * FPS)

    frames = [still["frame"] for still in moving["stills"]]
    length = moving["view"]["length"]
    (timer,) = [event for event in moving["view"]["events"] if event["kind"] == "timer"]
    digits = range(timer["start"], timer["end"], FPS)  # каждая цифра секундомера
    assert timer["end"] < length - 1
    gone = timer["end"]  # и кадр, где секундомера уже нет: «1» не стоит дольше, чем тикают часы
    words = {line["start"] for line in moving["view"]["look"]["lines"]}  # подпись или пузырь появляются
    checked = [*sorted({0, *range(step, settle, step), settle, *digits, gone, *words}), length - 1]
    assert frames == [*checked, *between(checked)]
    said = {line["start"] for line in standing["view"]["look"]["lines"]}
    expected = sorted({0, *said, standing["view"]["length"] - 1})
    assert [still["frame"] for still in standing["stills"]] == [*expected, *between(expected)]


def test_stopwatch_counts_the_timer_exactly_from_its_first_remark(puzzle: Puzzle) -> None:
    """Таймер загадки: событие timer с первой ремарки таймера ровно shorts.timer_s, секундомер — из настроек,
    часы тикают весь отсчёт."""
    puzzle.graphics.draft(None)
    view = puzzle.job(1)["shots"][0]["view"]
    (timer,) = [event for event in view["events"] if event["kind"] == "timer"]
    assert timer["end"] - timer["start"] == round(CONFIG.shorts.timer_s * FPS)
    assert view["stopwatch"] == CONFIG.shorts.stopwatch.model_dump(mode="json")
    assert "stopwatch" not in puzzle.job(2)["shots"][0]["view"]
    graphics = puzzle.graphics
    scenes, _ = graphics._plans(None)
    rate = CONFIG.voicing.audio.rate
    (clock,) = [layer for layer in graphics._layers(scenes) if layer.play == "clock"]
    assert (clock.start, clock.stop) == (timer["start"] * rate // FPS, timer["end"] * rate // FPS)


def test_draft_shows_each_digit_where_the_page_changes_it_even_for_a_fractional_timer(puzzle: Puzzle) -> None:
    """ФТ-10: цифра секундомера — оставшиеся целые секунды, считая от конца; при таймере 10,5 с первая цифра 11 стоит
    полсекунды, и черновик показывает каждую смену там же, где её рисует страница (общее ревью ТЗ, 14.12.2026)."""
    settings = yaml.safe_load((puzzle.root / "tools/config.yaml").read_text(encoding="utf-8"))
    settings["shorts"]["timer_s"] = 10.5
    puzzle.settings(settings)
    puzzle.project.score({"pauses": {TIMER: 6.5}, "timer": fakes.CLOCK})
    puzzle.project.studio.voice(None)
    puzzle.graphics.draft(None)
    shot = puzzle.job(1)["shots"][0]
    (timer,) = [event for event in shot["view"]["events"] if event["kind"] == "timer"]
    start, end = timer["start"], timer["end"]
    assert end - start == round(10.5 * FPS)
    changes = {start, *range(end - FPS, start, -FPS)}  # 11 с первого кадра, 10 — за 10 с до конца, …, 1 — за 1 с
    frames = {still["frame"] for still in shot["stills"]}
    assert changes <= frames and end in frames


@pytest.mark.parametrize(
    ("cues", "why"),
    [
        ([], "таймер загадки показывают ровно одним событием timer, а их 0"),
        ([STOPWATCH, STOPWATCH], "таймер загадки показывают ровно одним событием timer, а их 2"),
        ([STOPWATCH | {"at": {"remark": TIMER, "plus_s": 0.5}}], "секундомер ставят ровно на начало первой ремарки"),
        ([STOPWATCH | {"at": ANN}], "секундомер ставят ровно на начало первой ремарки"),
    ],
    ids=["none", "two", "late", "elsewhere"],
)
def test_stopwatch_stands_once_on_the_start_of_the_timer(puzzle: Puzzle, cues: list[Any], why: str) -> None:
    shown = {"view": "scene", "picture": "photo", "camera": {"from": FROM}}
    puzzle.board(1, {"show": shown, "cues": cues})
    with pytest.raises(DetectiveError, match=re.escape(why)):
        puzzle.graphics.shots(None)


def test_stopwatch_that_outlasts_its_plan_is_refused(puzzle: Puzzle) -> None:
    """Отсчёт не обрезается планом: следующий план на подгонялке — отказ, а не секундомер, оборванный на полпути."""
    shown = {"view": "scene", "picture": "photo", "camera": {"from": FROM}}
    shots = [
        {"name": "p", "at": "start", "show": shown, "cues": [STOPWATCH]},
        {"name": "q", "at": NUDGE, "show": shown},
    ]
    write(puzzle.project.folder / "shots/scene-01.yaml", yaml.safe_dump(shots, allow_unicode=True))
    with pytest.raises(DetectiveError, match="таймер кончается за планом"):
        puzzle.graphics.shots(None)


def test_timer_that_lasts_other_than_timer_s_in_the_timeline_is_refused(puzzle: Puzzle) -> None:
    """Таблица «Тесты» ТЗ: таймер, не сходящийся с timer_s, — отказ и в shots: секундомер стоит timer_s, и разошедшийся
    звук он бы не показал (общее ревью ТЗ, 14.12.2026)."""
    file = puzzle.project.out / "timeline.json"
    told = json.loads(file.read_text(encoding="utf-8"))
    (last,) = [e for s in told["scenes"] for e in s["events"] if e["kind"] == "remark" and e["text"] == fakes.TIMER_END]
    last["end_s"] -= 0.25
    file.write_text(json.dumps(told), encoding="utf-8")
    with pytest.raises(DetectiveError, match=r"таймер в timeline\.json длится 9\.750 с, а shorts\.timer_s — 10 с"):
        puzzle.graphics.shots(None)


def test_timer_that_misses_a_frame_is_refused() -> None:
    """Таймер, не сходящийся до кадра, разошёлся бы со звуком на долю кадра."""
    settings = yaml.safe_load((REPO / "tools/config.yaml").read_text(encoding="utf-8"))
    settings["shorts"] |= {"timer_s": 10.01}
    with pytest.raises(Exception, match=r"таймер 10\.01 с не сходится до кадра при 30 к/с"):
        Config.model_validate(settings)


@pytest.mark.parametrize(
    ("change", "dropped"),
    [
        (lambda p: p.scene(SCENE | {"states": SCENE["states"] | {"night": {"time": "night"}}}), True),
        (lambda p: write(p.root / CONFIG.shorts.parts, PARTS.replace("#333", "#444")), True),
        (lambda p: write(p.root / CONFIG.shorts.parts, PARTS.replace("#222", "#111")), False),  # Лазара в сцене нет
        (lambda p: write(p.root / PAGE / "scenery/kinds/house.js", "// другой дом"), True),
        (lambda p: write(p.root / PAGE / "scenery/kinds/glass.js", "// другое стекло"), False),
        (lambda p: write(p.root / PAGE / "views/scene.js", "// другой вид"), True),
        (lambda p: write(p.root / THREE, '{"version": "0.188.0"}'), True),
        (lambda p: p.change_settings("scene", warm="#ffe0b0"), True),
        (lambda p: p.change_settings("camera", clear_m=0.4), True),
        (lambda p: p.change_settings("comic", grey=0.6), True),
        (lambda p: p.change_settings("frame", width=144, height=256), True),  # другой кадр — другие кадры
        (lambda p: p.scene(SCENE | {"states": SCENE["states"] | {"night": SCENE["states"]["night"] | PINNED}}), True),
        (lambda p: p.change_settings("pins", text_px=40), False),  # меток на картинке нет — их вид кадров не меняет
    ],
    ids=[
        *("scene", "silhouette", "other-silhouette", "kind", "other-kind"),
        *("view", "three", "warm", "near", "grey", "frame", "pins", "pins-look"),
    ],
)
def test_marks_drop_when_what_draws_the_plan_changes(puzzle: Puzzle, change: Any, dropped: bool) -> None:
    """ФТ-16: отметка сверки снимается с плана, чьи кадры меняются, и только с него."""
    puzzle.graphics.draft(None)
    puzzle.graphics.accept("1.1")
    puzzle.graphics.accept("2.1")
    assert puzzle.unaccepted() == []

    change(puzzle)
    assert puzzle.unaccepted() == (["1.1", "2.1"] if dropped else [])


def test_pins_of_a_picture_are_on_every_plan_with_it(puzzle: Puzzle) -> None:
    """docs/ARCHIVE/TZ-pins.md, ФТ-1, ФТ-2, ФТ-7: метки — в собранной сцене картинки, их вид — в задании каждого
    её плана; правка метки меняет отпечаток картинки, правка вида — отметки её планов. Без меток кадр прежний (ФТ-5)."""
    puzzle.graphics.draft(None)
    plain = [puzzle.job(scene)["shots"][0]["view"] for scene in (1, 2)]
    assert all("pins" not in view for view in plain)
    assert all("pins" not in json.loads((puzzle.root / view["scene"]).read_text("utf-8")) for view in plain)

    puzzle.scene(SCENE | {"states": SCENE["states"] | {"night": SCENE["states"]["night"] | PINNED}})
    puzzle.graphics.draft(None)
    views = [puzzle.job(scene)["shots"][0]["view"] for scene in (1, 2)]
    look = CONFIG.shorts.pins.model_dump() | {"ink": CONFIG.shorts.comic.ink, "paper": CONFIG.shorts.comic.paper}
    assert [view["pins"] for view in views] == [look, look]
    stage = json.loads((puzzle.root / views[0]["scene"]).read_text("utf-8"))
    assert stage["pins"] == PINNED["pins"]
    assert views[0]["scene"] != plain[0]["scene"], "метки — в отпечатке картинки"

    puzzle.graphics.accept("1.1")
    puzzle.graphics.accept("2.1")
    puzzle.change_settings("pins", text_px=40)
    assert puzzle.unaccepted() == ["1.1", "2.1"]


def test_comic_puts_the_words_of_the_plan_on_its_panel(puzzle: Puzzle) -> None:
    """Комикс: слова под планом — подписями, реплика роли, чья фигурка видна, — пузырём к
    ней; черновик показывает кадр, где появляется каждая."""
    puzzle.graphics.draft(None)
    shot = puzzle.job(1)["shots"][0]
    look = shot["view"]["look"]
    comic = CONFIG.shorts.comic.model_dump(mode="json")

    assert {key: look[key] for key in comic} == comic
    assert look["smallest"] == 20
    roles = [(line["role"], line["speaker"]) for line in look["lines"]]
    assert roles == [("ANN", None), ("BEN", "kira"), ("BEN", "kira")], "у Бена есть фигурка, у Анны нет"
    assert 0 <= look["lines"][0]["start"] < look["lines"][1]["start"]
    assert [line["text"] for line in look["lines"]] == [ANN, QUESTION, NUDGE]
    assert look["lines"][1]["start"] in [still["frame"] for still in shot["stills"]]
    assert shot["view"]["camera"]["settle"] == round(MOVE_S * FPS)


def test_comic_tones_are_checked() -> None:
    settings = yaml.safe_load((REPO / "tools/config.yaml").read_text(encoding="utf-8"))
    settings["shorts"]["comic"] |= {"black": 0.9, "white": 0.2}
    with pytest.raises(Exception, match=r"порог туши 0\.9 не темнее порога бумаги 0\.2"):
        Config.model_validate(settings)


def test_comic_captions_in_the_bottom_zone_of_shorts_are_refused() -> None:
    """ФТ-7: стопка подписей комикса кончается выше нижней зоны Shorts — иначе их закроют кнопки и подпись ролика."""
    settings = yaml.safe_load((REPO / "tools/config.yaml").read_text(encoding="utf-8"))
    assert CONFIG.shorts.comic.bottom <= 1 - CONFIG.shorts.zones.bottom
    settings["shorts"]["comic"] |= {"bottom": 0.76}
    with pytest.raises(Exception, match=r"подписи комикса кончаются на 0\.76 кадра — в нижней зоне Shorts"):
        Config.model_validate(settings)


def test_film_of_a_short_has_no_subtitles(puzzle: Puzzle) -> None:
    """US-1.3: субтитры — только у серии (`docs/ARCHIVE/TZ-release.md`, допущения)."""
    puzzle.graphics.draft(None)
    for plan in ("1.p", "2.p"):
        puzzle.graphics.accept(plan)
    out = puzzle.graphics.film(None)
    assert out.is_file()
    assert not list(out.parent.glob("*.srt"))
    assert not list(out.parent.glob("*.sound.json")), "и отпечатка для субтитров нет"
    with pytest.raises(DetectiveError, match="субтитры — только у серии"):
        puzzle.graphics.subtitles()


def ready(puzzle: Puzzle) -> int:
    """Загадка нарисована и сверена; её длина в кадрах."""
    puzzle.graphics.draft(None)
    for plan in ("1.p", "2.p"):
        puzzle.graphics.accept(plan)
    scenes, _ = puzzle.graphics._plans(None)
    return sum(scene.length for scene in scenes)


def test_short_longer_than_shorts_by_a_frame_is_refused_before_drawing(puzzle: Puzzle) -> None:
    """КУ-2: предел — у всей загадки, на кадр длиннее — отказ до рисования роликов; ровно предел — выходит; сцене
    отдельно предел не мешает."""
    length = ready(puzzle)
    settings = yaml.safe_load((puzzle.root / "tools/config.yaml").read_text(encoding="utf-8"))
    settings["shorts"]["max_s"] = (length - 1) / FPS
    puzzle.settings(settings)
    puzzle.renderer.drawn.clear()
    with pytest.raises(DetectiveError, match=r"загадка длится [\d.]+ с — дольше предела Shorts"):
        puzzle.graphics.film(None)
    assert puzzle.renderer.drawn == [] and not (puzzle.project.out / "film/episode.mp4").exists()
    assert puzzle.graphics.film(1).is_file()

    settings["shorts"]["max_s"] = length / FPS
    puzzle.settings(settings)
    assert puzzle.graphics.film(None).is_file()


def test_short_off_its_loudness_keeps_the_film_it_had(puzzle: Puzzle, monkeypatch: pytest.MonkeyPatch) -> None:
    """КУ-3: громкость загадки вне допуска — отказ, а не предупреждение; прежний чистовик остаётся, временного нет."""
    ready(puzzle)
    out = puzzle.graphics.film(None)
    before = out.read_bytes()
    settings = yaml.safe_load((puzzle.root / "tools/config.yaml").read_text(encoding="utf-8"))
    level = CONFIG.graphics.film.loudness
    settings["graphics"]["film"]["loudness"]["tolerance_lu"] = level.tolerance_lu
    puzzle.settings(settings)
    real = loudness.measure

    def off(source: list[str], chain: str, timeout_s: float, data: bytes | None = None) -> loudness.Loudness:
        made = real(source, chain, timeout_s, data)
        quiet = level.target_lufs - level.tolerance_lu - 0.5  # замер готового файла — мимо цели
        return loudness.Loudness(quiet, made.peak_db) if chain == "anull" else made

    monkeypatch.setattr(video, "measure", off, raising=True)
    with pytest.raises(DetectiveError, match=r"громкость -15\.5 LUFS мимо цели -14 ±1: чистовик не вышел"):
        puzzle.graphics.film(None)
    assert out.read_bytes() == before
    assert not list(out.parent.glob(".*tmp*"))


def recorded(puzzle: Puzzle, **sounds: tuple[float, float, bool]) -> None:
    """Файлы фонотеки загадки в sounds/ и их список: имя — длина, тон, музыка ли это."""
    listed = {}
    for name, (seconds, hz, music) in sounds.items():
        file = puzzle.root / "sounds" / f"{name}.flac"
        file.parent.mkdir(parents=True, exist_ok=True)
        t = np.arange(round(seconds * fakes.RATE)) / fakes.RATE
        pcm = (0.3 * np.sin(2 * np.pi * hz * t)).astype(np.float32)
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "f32le", "-ac", "1", "-ar", str(fakes.RATE), "-i", "-", "-y", str(file)],
            input=pcm.tobytes(),
            check=True,
        )
        sha = hashlib.sha256(file.read_bytes()).hexdigest()
        listed[name] = {"file": file.name, "music": music, "source": "проба", "license": "своё", "sha256": sha}
    write(puzzle.root / "series/sounds.yaml", yaml.safe_dump(listed, allow_unicode=True))


def pcm_of(file: Path) -> Any:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(file), "-f", "f32le", "-ac", "1", "-ar", str(fakes.RATE), "-"],
        capture_output=True,
        check=True,
    ).stdout
    return np.frombuffer(raw, np.float32)


def strength(pcm: Any, hz: float) -> float:
    t = np.arange(len(pcm)) / fakes.RATE
    return float(abs(np.dot(pcm, np.exp(-2j * np.pi * hz * t))) * 2 / max(1, len(pcm)))


def test_noise_and_music_of_the_puzzle_sound_in_their_scenes_and_the_film_keeps_its_limits(puzzle: Puzzle) -> None:
    """US-3.1, US-3.2: шум и музыка из sound.yaml загадки звучат в своих сценах, музыка под речью тише голоса;
    чистовик с ними проходит те же пределы длины и громкости (общее ревью ТЗ, 14.12.2026)."""
    recorded(puzzle, hum=(3.0, 1000.0, False), theme=(20.0, 440.0, True))
    scenes = {1: [{"play": "hum", "at": "start", "level": -10}], 2: [{"play": "theme", "at": "start", "level": -6}]}
    puzzle.project.score({"pauses": {TIMER: 6}, "timer": fakes.CLOCK, "scenes": scenes})
    puzzle.graphics.draft(None)
    mixed = pcm_of(puzzle.project.out / "film/sound.flac")
    voice = pcm_of(puzzle.project.out / "episode.flac")[: len(mixed)]
    added = mixed[: len(voice)] - voice
    planned, _ = puzzle.graphics._plans(None)
    second = round(planned[1].start * fakes.RATE / FPS)
    window = round(0.5 * fakes.RATE)
    first_part, second_part = added[:window], added[second : second + window]
    assert strength(first_part, 1000) > 10 * strength(first_part, 440), "в сцене 1 — шум, без музыки"
    assert strength(second_part, 440) > 10 * strength(second_part, 1000), "в сцене 2 — музыка, шум кончился"
    assert any("музыка под речью тише голоса на" in line for line in puzzle.said)

    for plan in ("1.p", "2.p"):
        puzzle.graphics.accept(plan)
    puzzle.said.clear()
    assert puzzle.graphics.film(None).is_file()
    assert any(re.search(r"чистовик — .*громкость -?[\d.]+ LUFS", line) for line in puzzle.said)


def test_shots_writes_nothing_and_draft_tidies_old_scenes(puzzle: Puzzle) -> None:
    """shots идёт без замка и ничего не пишет; draft пишет под замком и убирает прежние версии."""
    puzzle.graphics.shots(None)
    assert puzzle.built() == []
    puzzle.graphics.draft(None)
    (before,) = puzzle.built()

    puzzle.scene(SCENE | {"states": SCENE["states"] | {"night": {"time": "night"}}})
    puzzle.graphics.shots(None)
    assert puzzle.built() == [before]
    puzzle.graphics.draft(None)
    (after,) = puzzle.built()
    assert after != before


def test_state_no_plan_needs_is_not_assembled(puzzle: Puzzle) -> None:
    puzzle.pictures(photo={"about": ABOUT, "state": "night"}, spare={"about": ABOUT, "state": "dawn"})
    puzzle.graphics.draft(1)
    assert [file.name.split("-")[0] for file in puzzle.built()] == ["photo"]


# ------------------------------------------------------------------------------------------------------- обводка

STEPS = {
    "id": "steps",
    "kind": "prints",
    "path": [[0, 2], [4, 2], [4, 0.5]],
    "step": 0.7,
    "side": 0.1,
    "size": [0.3, 0.12],
}
STEPS |= {"who": "constable", "time": "dawn", "hidden": True}
MARKS = {"turn": {"prints": "steps", "along": [3.0, 5.0]}, "strip": {"box": [[1, 0, 0.2], [2, 0.02, 1.0]]}}
CIRCLED = {**SCENE, "objects": [*SCENE["objects"], STEPS], "marks": MARKS}
CIRCLED["states"] = SCENE["states"] | {"night": {"time": "night", "lit": ["lamp"], "show": ["kira", "steps"]}}


def circle(target: str, **at: Any) -> dict[str, Any]:
    """Обводка цели target на последних словах загадки."""
    return {"at": {"quote": LAST, **at}, "circle": target}


def answer(puzzle: Puzzle, *cues: dict[str, Any], picture: str = "photo") -> None:
    puzzle.scene(CIRCLED)
    puzzle.pictures(photo={"about": ABOUT, "state": "night"}, morning={"about": ABOUT, "state": "dawn"})
    puzzle.board(2, {"show": {"view": "scene", "picture": picture, "camera": {"from": FROM}}, "cues": list(cues)})


def test_circle_turns_red_on_the_first_frame_not_before_its_words(puzzle: Puzzle) -> None:
    """ФТ-5, КУ-4: первый красный кадр — первый кадр, который начинается не раньше слова; черновик показывает его и
    готовую обводку; задание несёт точки цели, настройки карандаша и зоны Shorts."""
    answer(puzzle, circle("turn"), circle("strip", plus_s=0.2), circle("kira", plus_s=0.4))
    puzzle.graphics.draft(None)
    shot = puzzle.job(2)["shots"][0]
    view = shot["view"]
    graphics = puzzle.graphics
    scenes, _ = graphics._plans(2)
    ((plan,),) = [scene.plans for scene in scenes]
    word = find(scenes[0].time, Place(quote=LAST)).start_s
    circles = [event for event in view["events"] if event["kind"] == "circle"]

    for event, shift in zip(circles, (0.0, 0.2, 0.4), strict=True):
        shown = (plan.start + event["start"]) / FPS
        assert word + shift <= shown < word + shift + 1 / FPS
        assert event["end"] == min(event["start"] + round(CONFIG.graphics.effects.circle_s * FPS), view["length"])
        stills = [still["frame"] for still in shot["stills"]]
        assert event["start"] in stills and (event["end"] in stills or event["end"] == view["length"])
    assert set(view["targets"]) == {"turn", "strip", "kira"}
    assert view["targets"]["turn"]["own"] == ["steps"] and view["targets"]["strip"]["own"] == []
    assert view["targets"]["kira"]["own"] == ["kira"]
    assert view["circle"] == CONFIG.shorts.circle.model_dump(include={"pad", "min_px", "hidden", "depth_m"})
    assert view["zones"] == CONFIG.shorts.zones.model_dump()
    puzzle.said.clear()
    puzzle.graphics.shots(2)
    told = [line for line in puzzle.said if "circle" in line]
    assert len(told) == 3 and all(re.search(r"через 0\.\d\d с после слова  КРАСНОЕ$", line) for line in told)


def test_circle_points_follow_the_trail_the_strip_and_the_faces_of_a_thing() -> None:
    """Участок цепочки — точки по её пути, коробка — по граням, через step_m и не больше samples вдоль стороны."""
    book = load_scene_from(CIRCLED)
    rule = CONFIG.shorts.circle
    turn = aim(book, "turn", (0.42, 0.12), rule)
    assert turn.points[0] == pytest.approx((3.0, 0.0, 2.0)) and turn.points[-1] == pytest.approx((4.0, 0.0, 1.0))
    assert len(turn.points) == round(2.0 / rule.step_m) + 1
    assert any(point == pytest.approx((4.0, 0.0, 2.0)) for point in turn.points), "угол пути — на пути"
    strip = aim(book, "strip", (0.42, 0.12), rule)
    xs, ys = sorted({p[0] for p in strip.points}), sorted({p[1] for p in strip.points})
    assert (xs[0], xs[-1], len(xs)) == (1, 2, min(rule.samples, round(1 / rule.step_m) + 1))
    assert ys == [0, 0.02]
    house = aim(book, "house", (0.42, 0.12), rule)
    assert house.own == ("house",) and all(0 <= p[0] <= 6 for p in house.points)


@pytest.mark.parametrize(
    ("cue", "picture", "why"),
    [
        (circle("nothing"), "photo", "обвести нельзя: нет предмета или места nothing"),
        (circle("kira"), "morning", "обвести нельзя: предмет kira в картинке dawn скрыт"),
        (circle("turn"), "morning", "обвести нельзя: место turn — на следах steps, а в картинке dawn их нет"),
        (circle("strip", plus_s=-0.1), "photo", r"раньше своих слов \(-0\.1 с\): красное"),
        (circle("strip", plus_s=0.6), "photo", r"обводка strip через 0\.6\d с после слов — дальше 0\.5 с"),
    ],
    ids=["unknown", "hidden-thing", "hidden-trail", "early", "late"],
)
def test_circle_that_cannot_be_seen_or_comes_early_or_late_is_refused(
    puzzle: Puzzle, cue: dict[str, Any], picture: str, why: str
) -> None:
    answer(puzzle, cue, picture=picture)
    with pytest.raises(DetectiveError, match=why):
        puzzle.graphics.shots(None)


def test_circle_on_a_remark_and_not_on_words_is_refused(puzzle: Puzzle) -> None:
    """ФТ-5: красное — не раньше слов. Ремарка перед ответом стоит раньше слов об улике, и обводка на ней выдала бы
    разгадку до них: обводку ставят только на слова."""
    told = "The strip is circled."
    puzzle.project.script(fakes.SHORT.replace(f"**ANN.** {LAST}", f"*{told}*\n\n**ANN.** {LAST}"))
    puzzle.project.score({"pauses": {TIMER: 6}, "timer": fakes.CLOCK})
    puzzle.project.studio.voice(None)
    answer(puzzle, {"at": {"remark": told}, "circle": "strip"})
    with pytest.raises(DetectiveError, match="обводку strip ставят на слова, а не на ремарку"):
        puzzle.graphics.shots(None)


def load_scene_from(scene: dict[str, Any]) -> Book:
    return _Scene.model_validate(scene).root


# -------------------------------------------------------------------------------------------------------- сводка

PAPER = "From above, the street fades to paper."
CTA = "Spotted it first? Tell me."
SUMMARY: dict[str, Any] = {
    "state": "night",
    "trails": {"steps": {"at": 1.0, "label": [2, 0, 4]}},
    "claim": {"who": "Pell", "text": "a man climbed out", "path": [[1.5, 1, 0], [1.5, 0, 3]], "label": [1.5, 0, 4]},
    "notes": [{"text": "Glass on top of the snow", "at": [1, 0, 0.5], "label": [4, 3, 0]}],
}
SUMMED = CIRCLED | {"summary": SUMMARY}
PAPER_CUE = {"at": {"remark": PAPER}, "paper": True}
SUMMARY_S = {"paper_s": 0.5, "read_s": 1.0}  # быстрее, чтобы хватило подставной реплики


def summarised(puzzle: Puzzle, scene: dict[str, Any] = SUMMED, *cues: dict[str, Any], picture: str = "photo") -> None:
    """Загадка со сценой 3 — сводкой: ремарка бумаги с паузой и призыв Бена; ответ сцены 2 обводит turn и strip."""
    puzzle.project.script(fakes.SHORT + f"\n## 3. The End\n\n*{PAPER}*\n\n**BEN.** {CTA}\n")
    puzzle.project.score({"pauses": {TIMER: 6, PAPER: 2.5}, "timer": fakes.CLOCK})
    puzzle.change_settings("summary", **SUMMARY_S)
    answer(puzzle, circle("turn"), circle("strip", plus_s=0.2))
    puzzle.scene(scene)
    puzzle.board(3, {"show": {"view": "scene", "picture": picture, "camera": {"from": FROM}}, "cues": list(cues)})
    puzzle.project.studio.voice(None)


def test_summary_is_the_schema_of_the_scene_and_circles_what_the_answer_circled(puzzle: Puzzle) -> None:
    """US-4.1, US-4.2, ФТ-13: схема — из scene.yaml (подписи цепочек — из who и time), обводки — всё, что обводил
    ответ, с конца бумаги; слова сводки — подписями; черновик показывает бумагу и обводки. Сводка одной сцены
    рисуется так же, как в черновике всей загадки: она знает ответ всех сцен."""
    summarised(puzzle, SUMMED, PAPER_CUE)
    puzzle.graphics.draft(3)
    shot = puzzle.job(3)["shots"][0]
    view, summary = shot["view"], shot["view"]["summary"]
    (paper,) = [event for event in view["events"] if event["kind"] == "paper"]
    assert paper["end"] - paper["start"] == round(SUMMARY_S["paper_s"] * FPS)
    (trail,) = summary["trails"]
    assert trail["text"] == "Constable\ndawn" and trail["tone"] == CONFIG.shorts.summary.tones[0]
    assert trail["path"] == [[0, 0, 2], [4, 0, 2], [4, 0, 0.5]] and trail["at"] == pytest.approx([1.0, 0.0, 2.0])
    claim = {"text": "Pell: a man climbed out", "path": [[1.5, 1, 0], [1.5, 0, 3]], "label": [1.5, 0, 4]}
    assert summary["claim"] == claim
    assert summary["notes"] == [{"text": "Glass on top of the snow", "at": [1, 0, 0.5], "label": [4, 3, 0]}]
    drawn = paper["end"] + round(CONFIG.graphics.effects.circle_s * FPS)
    assert summary["circles"] == [
        {"kind": "circle", "value": name, "start": paper["end"], "end": drawn} for name in ("turn", "strip")
    ]
    assert set(view["targets"]) == {"turn", "strip"} and "circle" in view
    assert summary["text_px"] == CONFIG.shorts.summary.text_px and summary["ink"] == CONFIG.shorts.comic.ink
    stills = {still["frame"] for still in shot["stills"]}
    assert {paper["end"], drawn} <= stills  # бумага легла, обводки готовы
    assert drawn <= view["length"] - round(SUMMARY_S["read_s"] * FPS)

    puzzle.scene(SUMMED)
    puzzle.graphics.draft(3)
    lines = puzzle.job(3)["shots"][0]["view"]["look"]["lines"]
    assert [line["speaker"] for line in lines] == [None], "в сводке Бен говорит подписью, а не пузырём"
    alone = puzzle.job(3)["shots"][0]["view"]
    puzzle.renderer.drawn.clear()
    puzzle.graphics.draft(None)
    assert "3.1" not in puzzle.renderer.drawn and puzzle.job(3)["shots"][0]["view"] == alone


def test_paper_of_the_summary_is_not_an_evidence_late_from_its_words(puzzle: Puzzle) -> None:
    """КУ-3 — про улики: бумагу сводки ставят, когда встала камера, и shots не зовёт её далёкой от слов."""
    summarised(puzzle, SUMMED, {"at": {"remark": PAPER, "plus_s": 0.8}, "paper": True})
    puzzle.said.clear()
    puzzle.graphics.shots(3)
    assert any("paper" in line for line in puzzle.said) and not any("от слов" in line for line in puzzle.said)


def test_summary_circles_are_changes_of_the_frame_and_shots_prints_them(puzzle: Puzzle) -> None:
    """КУ-3: карандаш сводки меняет кадр — неподвижный кадр начинается с конца её обводок, а не с конца бумаги;
    shots показывает, когда сводка обводит."""
    summarised(puzzle, SUMMED, PAPER_CUE)
    (scene,), _ = puzzle.graphics._plans(3)
    (plan,) = scene.plans
    assert plan.summary is not None and plan.summary[1] > plan.summary[0]
    assert longest_still(scene)[1] == plan.start + plan.summary[1]
    puzzle.said.clear()
    puzzle.graphics.shots(3)
    assert any("обводки сводки" in line and "КРАСНОЕ" in line for line in puzzle.said)


TWO_TRAILS = SUMMED | {
    "objects": [*SUMMED["objects"], STEPS | {"id": "steps-two", "hidden": False}],
    "summary": SUMMARY | {"trails": SUMMARY["trails"] | {"steps-two": {"at": 0.5, "label": [3, 0, 4]}}},
}


@pytest.mark.parametrize(
    ("scene", "cues", "picture", "settings", "why"),
    [
        (CIRCLED, [PAPER_CUE], "photo", {}, "бумага — у сводки, а её нет в scene.yaml"),
        (SUMMED, [PAPER_CUE, circle("strip")], "photo", {}, "обводки сводки рисует она сама"),
        (SUMMED, [PAPER_CUE, PAPER_CUE], "photo", {}, "бумага сводки ложится один раз"),
        (SUMMED, [PAPER_CUE], "morning", {}, "картинка сводки — состояние night, а у morning — dawn"),
        (SUMMED, [PAPER_CUE], "photo", {"read_s": 60}, "схему читают 60 с"),
        (TWO_TRAILS, [PAPER_CUE], "photo", {"tones": [0.2]}, "цепочек в сводке 2, а тонов в summary.tones 1"),
        (
            SUMMED | {"summary": {"state": "dawn", "trails": {}}},
            [PAPER_CUE],
            "morning",
            {},
            "сводке не обвести: место turn — на следах steps, а в картинке dawn их нет",
        ),
    ],
    ids=["no-summary", "own-circle", "two-papers", "wrong-state", "no-time-to-read", "few-tones", "hidden-answer"],
)
def test_summary_that_breaks_its_rules_is_refused(
    puzzle: Puzzle, scene: dict[str, Any], cues: list[Any], picture: str, settings: dict[str, Any], why: str
) -> None:
    summarised(puzzle, scene, *cues, picture=picture)
    if settings:
        puzzle.change_settings("summary", **settings)
    with pytest.raises(DetectiveError, match=why):
        puzzle.graphics.shots(3)


def test_summary_is_the_last_plan_and_there_is_one(puzzle: Puzzle) -> None:
    """US-4: сводка — последний план последней сцены, одна на загадку: это видно и при рисовании одной сцены."""
    summarised(puzzle, SUMMED, PAPER_CUE)
    answer(puzzle, {"at": {"quote": LAST}, "paper": True})
    puzzle.scene(SUMMED)
    with pytest.raises(DetectiveError, match=r"сводка у загадки одна, а планов с бумагой 2: 2\.1, 3\.1"):
        puzzle.graphics.shots(3)
    puzzle.board(3, {"show": {"view": "scene", "picture": "photo", "camera": {"from": FROM}}})
    with pytest.raises(DetectiveError, match=r"план 2\.1: сводка — последний план загадки, в её последней сцене 3"):
        puzzle.graphics.shots(2)


def test_summary_without_its_paper_is_refused(puzzle: Puzzle) -> None:
    """Сводка — концовка загадки: сводка в scene.yaml без плана с бумагой — отказ, а не план без схемы."""
    summarised(puzzle, SUMMED)
    with pytest.raises(DetectiveError, match=r"в scene\.yaml сводка, а плана с бумагой у загадки нет"):
        puzzle.graphics.shots(None)


def test_paper_laid_before_the_camera_stops_is_refused(puzzle: Puzzle) -> None:
    """Подписи стоят в сцене: бумага, легшая во время подъёма камеры, повела бы их по кадру — отказ с кадрами."""
    summarised(puzzle, SUMMED, PAPER_CUE)
    camera = {"from": FROM, "to": TO, "until": {"remark": PAPER, "plus_s": 0.2}}
    puzzle.board(3, {"show": {"view": "scene", "picture": "photo", "camera": camera}, "cues": [PAPER_CUE]})
    with pytest.raises(DetectiveError, match=r"бумага ложится с кадра \d+, а камера встаёт на кадре \d+"):
        puzzle.graphics.shots(3)
    paper = {"at": {"remark": PAPER, "plus_s": 0.2}, "paper": True}
    puzzle.board(3, {"show": {"view": "scene", "picture": "photo", "camera": camera}, "cues": [paper]})
    puzzle.graphics.shots(3)


def test_one_scene_of_a_puzzle_is_refused_as_the_whole_puzzle(puzzle: Puzzle) -> None:
    """Загадка проверяется вся, какую бы сцену ни рисовали: сводка не в последней сцене и обводка ответа, что не
    сходится с текстом, — отказ и при рисовании другой сцены, а не цель сводки, которой у ответа нет."""
    summarised(puzzle)
    answer(puzzle, {"at": {"quote": LAST}, "paper": True})
    puzzle.scene(SUMMED)
    with pytest.raises(DetectiveError, match=r"план 2\.1: сводка — последний план загадки"):
        puzzle.graphics.shots(3)
    summarised(puzzle, SUMMED, PAPER_CUE)
    answer(puzzle, circle("turn"), {"at": {"quote": "no such words"}, "circle": "strip"})
    puzzle.scene(SUMMED)
    with pytest.raises(DetectiveError, match="no such words"):
        puzzle.graphics.shots(3)


def test_summary_counts_the_scenes_of_the_script_and_not_the_files_in_shots(puzzle: Puzzle) -> None:
    """Сцены загадки — те, что в сценарии: раскадровка выброшенной сцены и посторонний файл в shots/ сводке не
    мешают, а сцене сценария без раскадровки отказ называет её и при рисовании одной сцены."""
    summarised(puzzle, SUMMED, PAPER_CUE)
    puzzle.board(4, {"show": {"view": "scene", "picture": "photo"}, "cues": [{"at": "start", "paper": True}]})
    write(puzzle.project.folder / "shots/scene-03-old.yaml", "[]")
    puzzle.graphics.shots(3)
    (puzzle.project.folder / "shots/scene-01.yaml").unlink()
    with pytest.raises(DetectiveError, match="нет раскадровки сцен 1"):
        puzzle.graphics.shots(3)


@pytest.mark.parametrize(
    ("summary", "why"),
    [
        (SUMMARY | {"state": "noon"}, "сводка: нет состояния noon"),
        (SUMMARY | {"trails": {"house": {"at": 0, "label": [0, 0, 0]}}}, "сводка: нет цепочки следов house"),
        (SUMMARY | {"trails": {"steps": {"at": 9.0, "label": [0, 0, 0]}}}, "дальше пути длиной 5.50 м"),
        (SUMMARY | {"trails": {}}, "сводка: цепочки без подписи — steps"),
        (SUMMARY | {"state": "dawn"}, "сводка: цепочки steps в состоянии dawn не видно"),
    ],
    ids=["state", "not-prints", "beyond-path", "unnamed", "unseen"],
)
def test_summary_of_a_scene_is_checked(summary: dict[str, Any], why: str) -> None:
    with pytest.raises(ValueError, match=why):
        load_scene_from(CIRCLED | {"summary": summary})


@pytest.mark.parametrize(("section", "why"), [("summary", "подписи сводки кеглем"), ("pins", "метки мест кеглем")])
def test_labels_smaller_than_text_min_are_refused(tmp_path: Path, section: str, why: str) -> None:
    settings = yaml.safe_load((REPO / "tools/config.yaml").read_text(encoding="utf-8"))
    settings["shorts"][section]["text_px"] = settings["shorts"]["text_min_px"] - 1
    write(tmp_path / "config.yaml", yaml.safe_dump(settings, allow_unicode=True))
    with pytest.raises(DetectiveError, match=why):
        load(tmp_path / "config.yaml", Config)


# --------------------------------------------------------------------------------------------------------- отказы


def test_red_light_or_red_figure_stops_the_draft(puzzle: Puzzle) -> None:
    write(puzzle.root / CONFIG.shorts.parts, PARTS.replace("#333", "#c01020"))
    with pytest.raises(DetectiveError, match=r"parts\.svg#kira: <rect> fill=#c01020 — красное"):
        puzzle.graphics.draft(None)
    write(puzzle.root / CONFIG.shorts.parts, PARTS)
    puzzle.change_settings("scene", warm="#d01818")
    with pytest.raises(DetectiveError, match="цвет огней #d01818"):
        puzzle.graphics.draft(None)


@pytest.mark.parametrize(
    ("camera", "why"),
    [
        ({"from": FROM, "to": FROM | {"at": [3, 2, 0.1]}}, r"ближе 0\.3 м к house: .* — кадр \d+, [\d.]+ с от начала"),
        ({"from": FROM | {"at": [3, -1, 9]}}, r"камера под землёй — кадр 0, 0\.00 с от начала плана"),
        ({"from": FROM, "until": 1.0}, r"камера стоит \(нет to\), а ход кончается \(until\)"),
        ({"from": FROM, "to": TO, "until": 99.0}, "ход камеры кончается на кадре .* — не внутри плана"),
    ],
)
def test_camera_that_goes_where_it_must_not_is_refused_with_its_frame(
    puzzle: Puzzle, camera: dict[str, Any], why: str
) -> None:
    puzzle.board(2, {"show": {"view": "scene", "picture": "photo", "camera": camera}})
    with pytest.raises(DetectiveError, match=why):
        puzzle.graphics.shots(None)


@pytest.mark.parametrize(
    ("entry", "why"),
    [
        ({"about": ABOUT}, "картинку загадки photo рисует код"),
        ({"about": ABOUT, "state": "night", "draw": "a shop"}, "картинку загадки photo рисует код"),
        ({"about": ABOUT, "state": "night", "take": 1}, "картинку загадки photo рисует код"),
        ({"about": ABOUT, "state": "noon"}, "у картинки photo нет состояния noon в scene.yaml"),
    ],
)
def test_picture_of_a_short_is_a_state_of_its_scene(puzzle: Puzzle, entry: dict[str, Any], why: str) -> None:
    puzzle.pictures(photo=entry)
    with pytest.raises(DetectiveError, match=why):
        puzzle.graphics.draft(None)


def test_short_without_a_scene_or_with_a_picture_view_is_refused(puzzle: Puzzle) -> None:
    puzzle.board(2, {"show": {"view": "picture", "picture": "photo"}})
    with pytest.raises(DetectiveError, match="картинки загадки — сцена в объёме: вид scene, а не picture"):
        puzzle.graphics.shots(None)
    (puzzle.project.folder / "scene.yaml").unlink()
    with pytest.raises(DetectiveError, match=r"у загадки нет сцены: scene\.yaml"):
        puzzle.graphics.shots(None)


def test_page_without_three_is_refused(puzzle: Puzzle) -> None:
    (puzzle.root / THREE).unlink()
    with pytest.raises(DetectiveError, match=r"нет three\.js"):
        puzzle.graphics.shots(None)


def test_case_has_no_scene_no_state_and_no_caption(tmp_path: Path) -> None:
    """Сцена в объёме и надпись рубрики — у загадки; у дела иллюстрации, задание серии — то же, что до загадок."""
    film = Film(tmp_path)
    film.graphics.draft(1)
    view = film.job(1)[1]["view"]
    assert view["kind"] != "scene" and not {"caption", "camera", "scene"} & set(view)

    film.pictures(room={"about": ABOUT, "state": "night"})
    with pytest.raises(DetectiveError, match="у картинки дела room не бывает state"):
        film.graphics.draft(1)

    film.pictures(room={"about": ABOUT})
    scene = {"view": "scene", "picture": "room", "camera": {"from": FROM}}
    film.board(1, [{"name": "room", "at": "start", "show": scene}])
    with pytest.raises(DetectiveError, match=r"вид scene — только у загадки"):
        film.graphics.draft(1)

    film.board(1, [{"name": "room", "at": "start", "show": {"view": "picture", "picture": "room", "caption": "X"}}])
    with pytest.raises(DetectiveError, match="caption"):
        film.graphics.draft(1)


def test_summary_circles_sound_with_the_red_pencil(puzzle: Puzzle) -> None:
    """Этап 3: карандаш сводки, обводящий улики ответа, слышен, как красный карандаш любой обводки, — с конца бумаги
    до конца обводок."""
    summarised(puzzle, SUMMED, PAPER_CUE)
    graphics = puzzle.graphics
    (scene,), _ = graphics._plans(3)
    (plan,) = scene.plans
    assert plan.summary is not None
    rate = CONFIG.voicing.audio.rate
    pencils = [layer for layer in graphics._layers([scene]) if layer.red]
    assert [(layer.play, layer.start, layer.stop) for layer in pencils] == [
        (
            "pencil",
            round((plan.start + plan.summary[0]) * rate / FPS),
            round((plan.start + plan.summary[1]) * rate / FPS),
        )
    ]
    assert pencils[0].level == CONFIG.sound.code.red


def test_sound_of_a_puzzle_follows_its_own_frames_not_those_of_the_episode(puzzle: Puzzle) -> None:
    """Звук загадки считает кадры её планов по частоте её кадра (`shorts.frame.fps`), а не серии: иначе часы таймера и
    звуки sound.yaml встали бы мимо кадров (найдено 14.12.2026 при секундомере таймера)."""
    fps = 24
    assert fps != CONFIG.graphics.frame.fps
    puzzle.change_settings("frame", fps=fps)
    graphics = puzzle.graphics
    scenes, _ = graphics._plans(None)
    rate = CONFIG.voicing.audio.rate
    sounds = graphics._layers(scenes)
    (plan,) = scenes[0].plans
    (timer,) = [event for event in plan.events if event.cue.action[0] == "timer"]
    (clock,) = [layer for layer in sounds if layer.play == "clock"]
    assert (clock.start, clock.stop) == (
        round((plan.start + timer.start) * rate / fps),
        round((plan.start + timer.end) * rate / fps),
    )
    assert clock.limit == round((scenes[0].start + scenes[0].length) * rate / fps)
