"""Картинка короткой загадки (`docs/TZ/shorts.md`, этап 2а): SVG из общих деталей, проверка красного, вертикальный
кадр, надпись рубрики и черновик загадки."""

from __future__ import annotations

import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest
import yaml

from detective.config import Config, RedConfig, load, work_graphics
from detective.errors import DetectiveError
from detective.graphics.studio import Graphics
from detective.graphics.svg import SVG, build, distance, is_red
from fakes import REPO, Project, short, write
from film import ABOUT, FakeGenerator, FakeRenderer, Film

CONFIG = load(REPO / "tools/config.yaml", Config)
RED = RedConfig(delta_e=CONFIG.shorts.red.delta_e, allowed=("lazar",))
NS = f'xmlns="{SVG}" xmlns:xlink="http://www.w3.org/1999/xlink"'
PARTS = f"""<svg {NS}>
  <defs><linearGradient id="glow"><stop offset="0" stop-color="#ffe9b0"/></linearGradient></defs>
  <symbol id="lazar" overflow="visible">
    <rect width="10" height="40" fill="#222"/><path d="M0 0h2v9z" fill="#b3121d"/>
  </symbol>
  <symbol id="lamp"><rect width="2" height="30" fill="url(#glow)"/></symbol>
  <symbol id="kira"><g id="hat"><rect width="10" height="38" fill="#333"/></g></symbol>
</svg>"""
TIE = PARTS.replace(
    '<path d="M0 0h2v9z" fill="#b3121d"/>',
    '<linearGradient id="tie"><stop stop-color="#b3121d"/></linearGradient>'
    '<path id="knot" d="M0 0h2v9z" fill="url(#tie)"/>',
)  # краска галстука — градиент внутри символа


def picture(body: str, size: str = 'width="90" height="160"') -> str:
    return f'<svg {NS} {size}><rect width="90" height="160" fill="#101418"/>{body}</svg>'


def built(tmp_path: Path, body: str, parts: str = PARTS, size: str = 'width="90" height="160"') -> ET.Element:
    write(tmp_path / "parts.svg", parts)
    write(tmp_path / "picture.svg", picture(body, size))
    return ET.fromstring(build(tmp_path / "picture.svg", tmp_path / "parts.svg", RED))


def refusal(tmp_path: Path, body: str, parts: str = PARTS, size: str = 'width="90" height="160"') -> str:
    with pytest.raises(DetectiveError) as caught:
        built(tmp_path, body, parts, size)
    return str(caught.value)


# ----------------------------------------------------------------------------------------------- сборка SVG


def test_part_comes_with_everything_it_refers_to_and_nothing_else(tmp_path: Path) -> None:
    """ФТ-3: деталь подставлена символом, её градиент — с ней; ненужная деталь не едет."""
    root = built(tmp_path, '<use href="parts.svg#lamp" x="5"/><use xlink:href="parts.svg#lazar" x="40"/>')

    defs = root.find(f"{{{SVG}}}defs")
    assert defs is not None
    assert sorted(element.get("id", "") for element in defs) == ["glow", "lamp", "lazar"]
    uses = root.findall(f"{{{SVG}}}use")
    assert [use.get("href") or use.get("{http://www.w3.org/1999/xlink}href") for use in uses] == ["#lamp", "#lazar"]


@pytest.mark.parametrize(
    ("body", "size", "why"),
    [
        ('<use href="parts.svg#cat"/>', None, "нет детали cat"),
        ('<use href="other.svg#lamp"/>', None, "не на деталь parts.svg"),
        ('<g id="lamp"/><use href="parts.svg#lamp"/>', None, "id lamp уже заняты"),
        ('<g id="hat"/><use href="parts.svg#kira"/>', None, "id hat уже заняты"),  # id внутри детали — тоже
        ("", 'width="100%" height="160"', "нет width числом"),
        ("", 'width="90"', "нет height числом"),
    ],
)
def test_picture_that_cannot_be_built_is_refused(tmp_path: Path, body: str, size: str | None, why: str) -> None:
    assert why in refusal(tmp_path, body, size=size or 'width="90" height="160"')


# ----------------------------------------------------------------------------------------------- красное


@pytest.mark.parametrize(
    ("body", "why"),
    [
        ('<rect width="9" height="9" fill="#ff0000"/>', "fill=#ff0000"),
        ('<path d="M0 0h9" stroke="rgb(200, 20, 30)"/>', "stroke=rgb(200, 20, 30)"),
        ('<defs><radialGradient id="g"><stop stop-color="#B3121D"/></radialGradient></defs>', "stop-color=#B3121D"),
        ('<g id="lazar"><rect width="9" height="9" fill="#b3121d"/></g>', "fill=#b3121d"),  # разрешён символ, не id
        ('<rect width="9" height="9" fill="red"/>', "словом его не проверить"),
        ('<rect width="9" height="9" style="fill:#000"/>', "атрибут style"),
        ("<style>rect { fill: red }</style>", "<style>"),
        ('<image width="9" height="9"/>', "<image>"),
        ('<filter id="f"><feFlood flood-color="#333"/></filter>', "<filter"),
        ('<rect width="9" height="9" fill="#333"><animate attributeName="fill" to="#f00"/></rect>', "<animate>"),
        ('<rect width="9" height="9" fill="rgb(., 0, 0)"/>', "пишите числом"),
        # своя «lazar» — не из деталей: разрешение только у символов, пришедших из parts.svg
        (
            '<symbol id="lazar"><rect width="90" height="160" fill="#ff0000"/></symbol><use href="#lazar"/>',
            "fill=#ff0000",
        ),
    ],
)
def test_red_before_the_words_is_refused_with_its_place(tmp_path: Path, body: str, why: str) -> None:
    """ФТ-5: красное до слов выдаёт разгадку; цвет, которого не проверить, — тоже отказ."""
    assert why in refusal(tmp_path, body)


def test_red_is_allowed_only_inside_the_allowed_part(tmp_path: Path) -> None:
    """Галстук Лазара красный; та же краска на Кире — отказ, даже когда она пришла из файла деталей."""
    built(tmp_path, '<use href="parts.svg#lazar"/>')
    built(tmp_path, '<use href="parts.svg#lazar"/>', TIE)
    parts = PARTS.replace('fill="#333"', 'fill="#b3121d"')
    assert "<rect>: fill=#b3121d" in refusal(tmp_path, '<use href="parts.svg#kira"/>', parts)


@pytest.mark.parametrize(
    ("body", "taken"),
    [
        ('<use href="parts.svg#lazar"/><rect width="90" height="160" fill="url(#tie)"/>', "tie"),
        ('<use href="parts.svg#lazar"/><use href="#knot" transform="scale(40)"/>', "knot"),
    ],
)
def test_paint_of_the_allowed_part_cannot_be_taken_outside(tmp_path: Path, body: str, taken: str) -> None:
    """Краска и куски галстука снаружи символа — красное во весь кадр; символ целиком брать можно."""
    assert f"берёт {taken} изнутри lazar" in refusal(tmp_path, body, TIE)


@pytest.mark.parametrize(
    ("color", "red"),
    [
        ("#b3121d", True),
        ("#ff0000", True),
        ("#800000", True),
        ("#f00", True),
        ("rgba(179, 18, 29, 0.5)", True),
        ("rgb(999, 0, 0)", True),  # канал больше 255 рисуется как 255
        ("#e0a0a0", False),  # розовый — уже не красный
        ("#808080", False),
        ("#efe9da", False),
        ("#1b2a3a", False),
        ("none", False),
        ("url(#glow)", False),
    ],
)
def test_red_is_told_by_how_the_eye_sees_the_colour(color: str, red: bool) -> None:
    assert is_red(color, RED.delta_e, "x") is red


def test_greys_of_the_channel_banner_are_far_from_its_red() -> None:
    for grey in range(0, 256, 15):
        assert distance((grey, grey, grey), (0xB3, 0x12, 0x1D)) > RED.delta_e


@pytest.mark.parametrize("source", sorted((REPO / "shorts").glob("*/pictures/*.svg")), ids=lambda file: file.stem)
def test_pictures_of_the_real_shorts_build_from_the_real_parts(source: Path) -> None:
    build(source, REPO / CONFIG.shorts.parts, CONFIG.shorts.red)


# -------------------------------------------------------------------------------------------- кадр загадки


def test_short_has_its_own_frame_and_draft_and_the_case_keeps_the_series_one() -> None:
    case, puzzle = work_graphics(CONFIG, False), work_graphics(CONFIG, True)
    assert case is CONFIG.graphics
    shorts = CONFIG.shorts
    assert (puzzle.frame, puzzle.draft.height) == (shorts.frame, shorts.draft_height)
    assert puzzle.text.min_px == shorts.text_min_px
    assert puzzle.draft.model_copy(update={"height": case.draft.height}) == case.draft
    assert puzzle.model_copy(update={"frame": case.frame, "draft": case.draft, "text": case.text}) == case


class Puzzle:
    """Загадка «c» с картинкой photo из деталей lamp и lazar, озвученная и готовая к черновику."""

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
        write(root / "tools/config.yaml", yaml.safe_dump(settings, allow_unicode=True))
        for file in ("tools/graphics/page/page.js", "tools/graphics/page/views/picture.js"):
            write(root / file, f"// {file}")
        write(root / "tools/graphics/page/evidence/catalogue.json", "{}")
        write(root / "series/look.yaml", "{style: Ink., people: {lazar: a detective}}")
        write(root / CONFIG.shorts.parts, PARTS)
        self.draw('<use href="parts.svg#lamp" x="5"/><use href="parts.svg#lazar" x="40"/>')
        self.pictures(photo={"about": ABOUT, "svg": "photo.svg"})
        self.board(1, {"show": {"view": "picture", "picture": "photo", "caption": "Kira's Snapshot"}})
        self.board(2, {"show": {"view": "picture", "picture": "photo", "zoom": [1.2, 1.3]}})
        self.project.studio.voice(None)

    def draw(self, body: str) -> None:
        write(self.project.folder / "pictures/photo.svg", picture(body))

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
        return sorted((self.project.out / "pictures").glob("*.svg"))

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


def test_draft_of_a_short_is_vertical_and_its_picture_is_the_built_svg(puzzle: Puzzle) -> None:
    """ФТ-1, ФТ-3: кадр — из задания, картинка — собранная в out/, надпись — только где она задана."""
    out = puzzle.graphics.draft(None)

    assert out == puzzle.project.out / "film/draft.mp4"
    assert size(out) == (90, 160)
    first, second = puzzle.job(1), puzzle.job(2)
    assert (first["frame"]["width"], first["frame"]["height"]) == (180, 320)
    view = first["shots"][0]["view"]
    (made,) = puzzle.built()
    assert view["image"] == f"out/shorts/c/pictures/{made.name}"
    assert (view["caption"], view["smallest"]) == ("Kira's Snapshot", 20)
    assert "caption" not in second["shots"][0]["view"]
    assert ET.fromstring(made.read_bytes()).find(f"{{{SVG}}}defs") is not None


def test_change_of_a_part_redraws_the_pictures_that_use_it(puzzle: Puzzle) -> None:
    """Отпечатки плана и сверки — от собранного файла: правка детали перерисовывает её картинки и снимает их отметки,
    без правки — ничего."""
    puzzle.graphics.draft(None)
    puzzle.graphics.accept("1.1")
    assert puzzle.redrawn() == []
    assert puzzle.unaccepted() == ["2.1"]

    write(puzzle.root / CONFIG.shorts.parts, PARTS.replace("#ffe9b0", "#fff2c8"))
    assert puzzle.redrawn() == ["1.1", "2.1"]
    assert puzzle.unaccepted() == ["1.1", "2.1"]
    assert len(puzzle.built()) == 1, "прежняя версия картинки убрана"


def test_shots_writes_its_version_beside_the_one_being_drawn(puzzle: Puzzle) -> None:
    """shots идёт без замка: правка картинки во время draft не подменяет файл, отпечаток которого draft уже взял."""
    puzzle.graphics.draft(None)
    (drawing,) = puzzle.built()
    before = drawing.read_bytes()

    puzzle.draw('<rect width="9" height="9" fill="#555"/>')
    puzzle.graphics.shots(None)

    assert drawing.read_bytes() == before
    assert len(puzzle.built()) == 2, "shots чужого не убирает: убирает draft под замком"
    puzzle.graphics.draft(None)
    assert puzzle.built() != [drawing] and len(puzzle.built()) == 1


def test_picture_no_plan_needs_is_not_built(puzzle: Puzzle) -> None:
    """Черновик сцены собирает только свои картинки: недорисованная картинка другой сцены ему не мешает."""
    puzzle.pictures(photo={"about": ABOUT, "svg": "photo.svg"}, spare={"about": ABOUT, "svg": "spare.svg"})
    puzzle.graphics.draft(1)
    assert [file.name.split("-")[0] for file in puzzle.built()] == ["photo"]


def test_horizontal_frame_of_a_short_is_refused(tmp_path: Path) -> None:
    settings = yaml.safe_load((REPO / "tools/config.yaml").read_text(encoding="utf-8"))
    settings["shorts"]["frame"] |= {"width": 1920, "height": 1080}
    write(tmp_path / "config.yaml", yaml.safe_dump(settings, allow_unicode=True))
    with pytest.raises(DetectiveError, match="кадр загадки — вертикальный"):
        load(tmp_path / "config.yaml", Config)


def test_red_in_a_picture_of_a_short_stops_the_draft(puzzle: Puzzle) -> None:
    puzzle.draw('<rect width="9" height="9" fill="#c01020"/>')
    with pytest.raises(DetectiveError, match=r"photo\.svg: <rect>: fill=#c01020"):
        puzzle.graphics.draft(None)


@pytest.mark.parametrize(
    "entry",
    [
        {"about": ABOUT},
        {"about": ABOUT, "svg": "photo.svg", "draw": "a shop"},
        {"about": ABOUT, "svg": "photo.svg", "take": 1},
    ],
)
def test_picture_of_a_short_is_drawn_by_code_only(puzzle: Puzzle, entry: dict[str, Any]) -> None:
    puzzle.pictures(photo=entry)
    with pytest.raises(DetectiveError, match="картинку загадки photo рисует код"):
        puzzle.graphics.draft(None)


def test_case_has_no_caption_and_no_svg_pictures(tmp_path: Path) -> None:
    """Надпись рубрики и SVG — у загадки; задание серии без надписи — то же, что до загадок, отметки сверки целы."""
    film = Film(tmp_path)
    film.graphics.draft(1)
    assert "caption" not in film.job(1)[1]["view"]

    film.pictures(room={"about": ABOUT, "svg": "room.svg"})
    with pytest.raises(DetectiveError, match="у картинки дела room не бывает svg"):
        film.graphics.draft(1)

    film.pictures(room={"about": ABOUT})
    film.board(1, [{"name": "room", "at": "start", "show": {"view": "picture", "picture": "room", "caption": "X"}}])
    with pytest.raises(DetectiveError, match=r"надпись рубрики \(caption\) бывает только у загадки"):
        film.graphics.draft(1)
