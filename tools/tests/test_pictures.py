"""Иллюстрации: приметы, описание для генератора, дубли и лист с ними (US-3.1, ФТ-5)."""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest

from detective.cli import main
from detective.config import Config, PictureConfig, load
from detective.errors import DetectiveError
from detective.ffmpeg import ffmpeg
from detective.files import digest
from detective.graphics.generator import StableDiffusion
from detective.graphics.look import Look, load_look
from detective.graphics.storyboard import load_storyboard
from detective.graphics.studio import GPU_LOCK
from detective.graphics.tone import Levels, tone
from detective.lock import exclusive
from fakes import REPO, write
from film import ABOUT, Film, programs

CONFIG: PictureConfig = load(REPO / "tools/config.yaml", Config).graphics.pictures
DRAW = "{lazar}, alone."


@pytest.fixture
def film(tmp_path: Path) -> Film:
    film = Film(tmp_path)
    film.pictures(room={"about": ABOUT, "draw": DRAW}, hall={"about": "Прихожая"})
    return film


def folder(film: Film) -> Path:
    return film.root / "out/c/pictures/room"


def size(file: Path) -> tuple[int, ...]:
    entries = ["-show_entries", "stream=width,height", "-of", "csv=p=0"]
    done = subprocess.run(["ffprobe", "-v", "error", *entries, str(file)], capture_output=True, check=True, text=True)
    return tuple(map(int, done.stdout.strip().split(",")))


# ------------------------------------------------------------------------------------------------ приметы


LOOK = Look(
    style="Ink\n  wash.",
    like="Same\n  people.",
    people={"lazar": "a tall detective"},
    places={"attic": "an attic"},
    things={"camera": "a camera"},
)


SERIES = "{style: Ink., like: Same., people: {lazar: a detective}, things: {camera: a camera}}"


def test_description_is_the_style_and_the_scene_with_the_look_of_everyone_in_it() -> None:
    assert LOOK.prompt("{lazar} in\n{attic}.") == "Ink wash. a tall detective in an attic."


def test_description_by_samples_begins_with_what_they_show() -> None:
    told = LOOK.like_prompt(["the man", "his face"], "{lazar} in {attic}.")
    shown = "Picture 1 shows the man. Picture 2 shows his face. Same people."
    assert told == f"{shown} Ink wash. a tall detective in an attic."


def test_thing_is_described_but_is_not_somebody_on_the_picture() -> None:
    assert LOOK.prompt("{lazar} holds {camera}") == "Ink wash. a tall detective holds a camera"
    assert LOOK.people_on("{lazar} holds {camera}") == ["lazar"]


def test_unknown_name_is_refused() -> None:
    with pytest.raises(DetectiveError, match="нет примет: watson"):
        LOOK.prompt("{lazar} and {watson}")


def test_look_of_the_case_joins_that_of_the_series(tmp_path: Path) -> None:
    write(tmp_path / "series/look.yaml", SERIES)
    assert load_look(tmp_path / "series", tmp_path / "case").people == {"lazar": "a detective"}
    write(tmp_path / "case/look.yaml", "{people: {hale: an inspector}, places: {hall: a hall}, things: {book: a book}}")
    look = load_look(tmp_path / "series", tmp_path / "case")
    assert (look.people, look.places) == ({"lazar": "a detective", "hale": "an inspector"}, {"hall": "a hall"})
    assert look.things == {"camera": "a camera", "book": "a book"}


@pytest.mark.parametrize(
    "own",
    [
        "{people: {lazar: a butler}}",
        "{places: {lazar: a street}}",
        "{things: {lazar: a hat}}",
        "{places: {camera: a shop}}",
    ],
)
def test_look_given_twice_is_refused(tmp_path: Path, own: str) -> None:
    write(tmp_path / "series/look.yaml", SERIES)
    write(tmp_path / "case/look.yaml", own)
    with pytest.raises(DetectiveError, match=r"заданы дважды: (lazar|camera)$"):
        load_look(tmp_path / "series", tmp_path / "case")


@pytest.mark.parametrize("case", sorted(file.parent for file in (REPO / "cases").glob("*/pictures.yaml")))
def test_descriptions_of_the_real_cases_fit_their_look(case: Path) -> None:
    board = load_storyboard(REPO, case, [])
    for picture in board.pictures.values():
        if picture.draw is not None:
            board.look.prompt(picture.draw)


# -------------------------------------------------------------------------------------------------- дубли


def test_takes_are_drawn_and_put_on_a_sheet_and_the_old_ones_stay(film: Film) -> None:
    """US-3.1."""
    (sheet,) = film.graphics.picture(["room"], 1)
    sheet_of_one, first = size(sheet), (folder(film) / "1.png").read_bytes()
    film.graphics.picture(["room"], 2)

    assert sorted(file.name for file in folder(film).glob("*.png")) == ["1.png", "2.png", "3.png"]
    assert (folder(film) / "1.png").read_bytes() == first
    tile, cell = CONFIG.sheet.width, CONFIG.sheet.width * CONFIG.height // CONFIG.width // 2 * 2
    assert sheet_of_one == (tile, cell)  # клетка — в пропорциях дубля, хоть подставная картинка и уже
    assert size(sheet) == (2 * tile, 2 * cell)  # три дубля — два ряда


def test_number_of_takes_is_taken_from_the_settings(film: Film) -> None:
    film.graphics.picture(["room"], None)
    assert len(film.generator.asked) == CONFIG.takes


def test_every_take_has_a_seed_of_its_own_and_a_record_of_what_it_is_made_of(film: Film) -> None:
    film.graphics.picture(["room"], 2)
    (prompt, first), (_, second) = film.generator.asked
    assert prompt == "Ink. a detective, alone."
    assert first != second
    record = json.loads((folder(film) / "2.json").read_text(encoding="utf-8"))
    assert (record["prompt"], record["seed"]) == (prompt, second)
    assert record["files"][CONFIG.files.model.name] == CONFIG.files.model.sha256


def test_broken_take_is_not_a_take(film: Film) -> None:
    film.generator.fail = True
    with pytest.raises(DetectiveError, match="видеокарта отказала"):
        film.graphics.picture(["room"], 1)
    assert list(folder(film).iterdir()) == []

    film.generator.fail = False
    film.graphics.picture(["room"], 1)
    assert [file.name for file in folder(film).glob("*.png")] == ["1.png"]


def test_take_whose_picture_is_lost_keeps_its_number(film: Film) -> None:
    film.graphics.picture(["room"], 1)
    (folder(film) / "1.png").unlink()
    film.graphics.picture(["room"], 1)
    assert (folder(film) / "2.png").is_file()


def test_picture_unknown_or_without_a_description_is_refused(film: Film) -> None:
    with pytest.raises(DetectiveError, match="нет картинки attic, есть: hall, room"):
        film.graphics.picture(["attic"], 1)
    with pytest.raises(DetectiveError, match="у картинки hall нет описания"):
        film.graphics.picture(["hall"], 1)
    assert film.generator.asked == []


def test_busy_videocard_is_refused(film: Film) -> None:
    with exclusive(film.root / GPU_LOCK, "занято"), pytest.raises(DetectiveError, match="видеокарта занята"):
        film.graphics.picture(["room"], 1)
    assert film.generator.asked == []


# -------------------------------------------------------------------------------------- дубль по образцам


def like(film: Film, samples: dict[str, str], **more: Any) -> None:
    """Комната рисуется по образцам."""
    entry = {"about": ABOUT, "draw": DRAW, "like": samples, **more}
    film.pictures(room=entry, man={"about": "Портрет"}, face={"about": "Лицо"})


def sample(film: Film, name: str, case: str = "c") -> Path:
    return image(film.root / f"out/{case}/pictures/{name}.png", 64, 36)


def test_picture_by_samples_is_drawn_after_them_and_then_goes_over_with_coal(film: Film) -> None:
    man, face = sample(film, "man/9"), sample(film, "face/1", "first")
    like(film, {"man/9": "the man", "first/face/1": "his face"})
    film.graphics.picture(["room"], 2)

    stages, given, prompts, seeds = zip(*film.generator.steps, strict=True)
    assert stages == ("like", "like", "coal", "coal")  # смена модели — минуты, поэтому она одна
    assert given[:2] == ([man, face], [man, face])
    assert seeds[0] != seeds[1]
    assert seeds[2:] == seeds[:2]
    words = "Ink. a detective, alone."
    assert prompts[0] == f"Picture 1 shows the man. Picture 2 shows his face. Same people. {words}"
    assert prompts[2] == words
    assert film.generator.asked == []
    assert sorted(file.name for file in folder(film).iterdir()) == ["1.json", "1.png", "2.json", "2.png", "sheet.jpg"]

    record = json.loads((folder(film) / "2.json").read_text(encoding="utf-8"))
    assert (record["prompt"], record["seed"], record["strength"]) == (words, seeds[1], CONFIG.like.coal.strength)
    assert record["files"][CONFIG.files.model.name] == CONFIG.files.model.sha256
    assert record["base"]["samples"] == {"man/9": digest(man), "first/face/1": digest(face)}
    assert record["base"]["files"][CONFIG.like.files.model.name] == CONFIG.like.files.model.sha256


def test_strength_of_the_coal_is_that_of_the_picture_or_of_the_settings(film: Film) -> None:
    sample(film, "man/9")
    like(film, {"man/9": "the man"})
    film.graphics.picture(["room"], 1)
    like(film, {"man/9": "the man"}, coal=0.15)
    film.graphics.picture(["room"], 1)
    assert film.generator.strengths == [CONFIG.like.coal.strength, 0.15]
    assert json.loads((folder(film) / "2.json").read_text(encoding="utf-8"))["strength"] == 0.15


def test_take_made_before_the_refusal_stays_and_nothing_half_made_is_left(film: Film) -> None:
    sample(film, "man/9")
    like(film, {"man/9": "the man"})
    film.generator.fail_coal = 2
    with pytest.raises(DetectiveError, match="видеокарта отказала"):
        film.graphics.picture(["room"], 3)
    assert sorted(file.name for file in folder(film).iterdir()) == ["1.json", "1.png"]


def test_pictures_of_one_batch_change_the_model_once(film: Film) -> None:
    """Сначала основы всех картинок, потом всё, что рисует наша модель: и уголь, и картинки по словам."""
    sample(film, "man/9")
    entry = {"about": ABOUT, "draw": DRAW}
    by_sample = entry | {"like": {"man/9": "the man"}}
    film.pictures(room=by_sample, attic=entry, hall=by_sample, man={"about": "Портрет"})
    sheets = film.graphics.picture(["room", "attic", "hall", "room"], 1)

    assert [stage for stage, *_ in film.generator.steps] == ["like", "like", "coal", "coal"]
    assert len(film.generator.asked) == 1
    assert [sheet.parent.name for sheet in sheets] == ["room", "attic", "hall"]
    for sheet in sheets:
        assert sorted(file.name for file in sheet.parent.iterdir()) == ["1.json", "1.png", "sheet.jpg"]


def test_refusal_in_a_batch_keeps_the_pictures_already_made(film: Film) -> None:
    sample(film, "man/9")
    by_sample = {"about": ABOUT, "draw": DRAW, "like": {"man/9": "the man"}}
    film.pictures(room=by_sample, hall=by_sample, man={"about": "Портрет"})
    film.generator.fail_coal = 2
    with pytest.raises(DetectiveError, match="видеокарта отказала"):
        film.graphics.picture(["room", "hall"], 1)
    assert sorted(file.name for file in folder(film).iterdir()) == ["1.json", "1.png", "sheet.jpg"]
    assert list((film.root / "out/c/pictures/hall").iterdir()) == []


def test_one_unknown_picture_stops_the_batch_before_drawing(film: Film) -> None:
    with pytest.raises(DetectiveError, match="нет картинки attic"):
        film.graphics.picture(["room", "attic"], 1)
    assert film.generator.asked == []


def test_take_from_outside_is_for_one_picture(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["picture", "01-london", "hall", "stairs", "--from", "gpt-1.png"]) == 1
    assert "одну картинку" in capsys.readouterr().err


def test_lost_sample_and_too_many_of_them_are_refused_before_drawing(film: Film) -> None:
    sample(film, "man/9")
    like(film, {"man/9": "the man", "man/8": "the man again"})
    with pytest.raises(DetectiveError, match="у картинки room нет образца man/8"):
        film.graphics.picture(["room"], 1)
    like(film, {"man/9": "one", "man/8": "two", "man/7": "three"})
    with pytest.raises(DetectiveError, match=f"образцов 3, а в видеокарту помещается {CONFIG.like.samples_max}"):
        film.graphics.picture(["room"], 1)
    assert film.generator.steps == []


@pytest.mark.parametrize(
    ("entry", "complaint"),
    [
        ({"about": ABOUT, "like": {"man/9": "the man"}}, "описания draw нет"),
        ({"about": ABOUT, "draw": DRAW, "coal": 0.2}, "только у картинки по образцам"),
        ({"about": ABOUT, "draw": DRAW, "like": {"man": "the man"}}, "pattern"),
        ({"about": ABOUT, "draw": DRAW, "like": {"../c/man/9": "the man"}}, "pattern"),
    ],
)
def test_sample_is_a_take_and_needs_a_description(film: Film, entry: dict[str, Any], complaint: str) -> None:
    film.pictures(room=entry)
    with pytest.raises(DetectiveError, match=complaint):
        film.graphics.picture(["room"], 1)


RAW = ["-f", "rawvideo", "-pix_fmt", "rgb24"]
MEASURED = Levels(ink_share=CONFIG.outside.ink_share, paper_share=CONFIG.outside.paper_share)


def cellular(file: Path, cells: list[tuple[int, int, int]]) -> Path:
    """Картинка в одну строку: точка — клетка."""
    data = bytes(c for cell in cells for c in cell)
    ffmpeg([*RAW, "-s", f"{len(cells)}x1", "-i", "-", "-frames:v", "1", str(file)], 10, data)
    return file


def told(file: Path) -> list[tuple[int, ...]]:
    data = ffmpeg(["-i", str(file), *RAW, "-"], 10)
    return [tuple(data[i : i + 3]) for i in range(0, len(data), 3)]


def test_base_loses_every_colour_but_the_red_of_the_tie(tmp_path: Path) -> None:
    """Клетки: белая, серая бумага Klein, чёрная, огонь, бурое дерево ChatGPT, яркий галстук, тёмный галстук ChatGPT."""
    config, level = CONFIG.tone, CONFIG.like.white
    paper = round(255 * level)
    plain = [(255, 255, 255), (paper, paper, paper), (0, 0, 0), (230, 120, 40), (138, 88, 62)]
    ties = [(170, 30, 40), (86, 48, 46)]
    cells = [*plain, *ties]
    source, out = cellular(tmp_path / "base.png", cells), tmp_path / "toned.png"

    tone(source, out, (len(cells), 1), config, Levels(paper=level), 10)

    white, klein, black, *brown = told(out)[: len(plain)]
    assert white == klein == config.paper
    assert black == config.ink
    assert told(out)[len(plain) :] == ties
    for cell in brown:
        steps = [(got - ink) / (top - ink) for got, ink, top in zip(cell, config.ink, config.paper, strict=True)]
        assert max(steps) - min(steps) < 0.02, "огонь и дерево — на той же прямой от туши к бумаге"


def test_paper_is_measured_by_its_share_of_the_picture(tmp_path: Path) -> None:
    """У каждой картинки со стороны бумага своя: желтее, серее, темнее. Блик ярче бумаги её не подменяет."""
    cells = [(0, 0, 0)] * 80 + [(220, 197, 171)] * 19 + [(255, 255, 255)]
    source, out = cellular(tmp_path / "gpt.png", cells), tmp_path / "toned.png"

    tone(source, out, (len(cells), 1), CONFIG.tone, MEASURED, 10)

    assert told(out) == [CONFIG.tone.ink] * 80 + [CONFIG.tone.paper] * 20


def test_ink_is_measured_by_its_share_of_the_picture(tmp_path: Path) -> None:
    """Чёрное у ChatGPT — серое, 33 из 255 (бар второй серии, 17.12.2026): тушью становится оно, а не только ноль.
    Одинокая чёрная точка его не подменяет, а середина между тушью и бумагой остаётся серединой."""
    cells = [(0, 0, 0)] + [(34, 34, 34)] * 79 + [(124, 124, 124)] * 10 + [(214, 214, 214)] * 110
    source, out = cellular(tmp_path / "gpt.png", cells), tmp_path / "toned.png"

    tone(source, out, (len(cells), 1), CONFIG.tone, MEASURED, 10)

    middle = tuple(round((ink + top) / 2) for ink, top in zip(CONFIG.tone.ink, CONFIG.tone.paper, strict=True))
    assert told(out) == [CONFIG.tone.ink] * 80 + [middle] * 10 + [CONFIG.tone.paper] * 110


def test_black_picture_stays_black(tmp_path: Path) -> None:
    source, out = cellular(tmp_path / "night.png", [(0, 0, 0)] * 4), tmp_path / "toned.png"
    tone(source, out, (4, 1), CONFIG.tone, MEASURED, 10)
    assert told(out) == [CONFIG.tone.ink] * 4


# --------------------------------------------------------------------------------------- дубль со стороны


def image(file: Path, width: int, height: int) -> Path:
    """Картинка со стороны: так её отдаёт ChatGPT — PNG своего размера."""
    file.parent.mkdir(parents=True, exist_ok=True)
    source = f"color=c=gray:s={width}x{height}"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source, "-frames:v", "1", str(file)], check=True)
    return file


def test_take_from_outside_is_the_next_take_of_the_same_size_with_a_record_where_it_is_from(film: Film) -> None:
    film.graphics.picture(["room"], 1)
    source = image(folder(film) / "gpt-1.png", 1672, 942)
    sheet = film.graphics.bring("room", Path("gpt-1.png"), "ChatGPT по образцу kira-camera/1")

    assert size(folder(film) / "2.png") == (CONFIG.width, CONFIG.height)
    record = json.loads((folder(film) / "2.json").read_text(encoding="utf-8"))
    assert record["from"] == "gpt-1.png"
    assert record["sha256"] == digest(source)
    assert (record["width"], record["height"], record["note"]) == (1672, 942, "ChatGPT по образцу kira-camera/1")
    assert source.is_file()
    assert len(film.generator.asked) == 1
    assert size(sheet) == (2 * CONFIG.sheet.width, CONFIG.sheet.width * CONFIG.height // CONFIG.width // 2 * 2)


def test_take_from_outside_gets_the_ink_and_the_paper_of_the_series(film: Film) -> None:
    """ChatGPT желтит бумагу и бурит тушь (владелец, 17.12.2026); принесённый файл не тронут."""
    half = "color=c=0x{}:s=1672x471"
    inputs = [arg for colour in ("DCC5AB", "262320") for arg in ("-f", "lavfi", "-i", half.format(colour))]
    source = folder(film) / "gpt-1.png"
    source.parent.mkdir(parents=True)
    ffmpeg([*inputs, "-filter_complex", "[0][1]vstack", "-frames:v", "1", str(source)], 10)
    before = digest(source)

    film.graphics.bring("room", Path("gpt-1.png"), "")

    middle = f"crop=1:{CONFIG.height}:{CONFIG.width // 2}:0"
    column = ffmpeg(["-i", str(folder(film) / "1.png"), "-vf", middle, *RAW, "-"], 10)
    assert (tuple(column[:3]), tuple(column[-3:])) == (CONFIG.tone.paper, CONFIG.tone.ink)
    assert digest(source) == before
    record = json.loads((folder(film) / "1.json").read_text(encoding="utf-8"))
    shares = {"ink_share": CONFIG.outside.ink_share, "paper_share": CONFIG.outside.paper_share}
    assert record["tone"] == CONFIG.tone.model_dump(mode="json") | shares
    assert not list(folder(film).glob(".*"))


def test_take_from_outside_may_come_by_a_full_path_and_needs_no_description(film: Film, tmp_path: Path) -> None:
    source = image(tmp_path / "elsewhere/stairs.png", 1666, 944)
    film.graphics.bring("hall", source, "")
    assert size(film.root / "out/c/pictures/hall/1.png") == (CONFIG.width, CONFIG.height)


@pytest.mark.parametrize(
    ("name", "make", "complaint"),
    [
        ("lost.png", None, "нет файла"),
        ("note.png", "text", "note.png — не картинка"),
        ("square.png", (1024, 1024), "обрезка срезала бы 43% кадра"),
    ],
)
def test_take_from_outside_that_does_not_fit_is_refused_and_leaves_nothing(
    film: Film, name: str, make: str | tuple[int, int] | None, complaint: str
) -> None:
    folder(film).mkdir(parents=True)
    if make == "text":
        write(folder(film) / name, "not a picture")
    elif isinstance(make, tuple):
        image(folder(film) / name, *make)
    with pytest.raises(DetectiveError, match=complaint):
        film.graphics.bring("room", Path(name), "")
    assert not any(file.stem.isdigit() or file.name.startswith(".") for file in folder(film).iterdir())


def test_take_from_outside_for_an_unknown_picture_is_refused(film: Film) -> None:
    with pytest.raises(DetectiveError, match="нет картинки attic"):
        film.graphics.bring("attic", Path("gpt-1.png"), "")


# ---------------------------------------------------------------------------------------------- генератор


def generator(root: Path, monkeypatch: pytest.MonkeyPatch, body: str) -> StableDiffusion:
    """Генератор с подставной программой, чьи суммы вписаны в настройки; $out в ней — куда рисовать."""
    for file in (*CONFIG.files.all, *CONFIG.like.files.all):
        write(root / CONFIG.folder / file.name, "")
    program = root / CONFIG.folder / CONFIG.files.program.name
    last = "for out; do :; done; out=$(printf '%s' \"$out\" | tr '\\\\' /)"
    write(program, f"#!/bin/sh\n{last}\n{body}\n")
    program.chmod(0o755)
    programs(root, monkeypatch, wslpath='echo "$2"')
    return StableDiffusion(root, sealed(root))


def sealed(root: Path) -> PictureConfig:
    """Настройки с суммами тех файлов, что лежат в папке генератора."""
    settings = CONFIG.model_dump()
    for file in (*settings["files"].values(), *settings["like"]["files"].values()):
        file["sha256"] = digest(root / CONFIG.folder / file["name"])
    return PictureConfig.model_validate(settings)


def test_generator_is_told_what_to_draw_and_where(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out = tmp_path / "1.png"
    generator(tmp_path, monkeypatch, 'echo "$@" > "$out"; pwd >> "$out"').draw("a dark street", 7, out)
    told, where = out.read_text(encoding="utf-8").splitlines()
    for part in ("-p a dark street", "-s 7", f"-W {CONFIG.width} -H {CONFIG.height}", f"--vae {CONFIG.files.vae.name}"):
        assert part in told
    assert where == str(tmp_path / CONFIG.folder), "модели названы от папки генератора"


def test_generator_by_samples_takes_the_other_model_and_the_samples(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out, files = tmp_path / "1.png", CONFIG.like.files
    made = generator(tmp_path, monkeypatch, 'echo "$@" > "$out"')
    made.like([tmp_path / "man.png", tmp_path / "face.png"], "a dark street", 7, out)
    told = out.read_text(encoding="utf-8")
    for part in (
        f"--diffusion-model {files.model.name} --llm {files.text.name} --vae {files.vae.name}",
        f"-r {tmp_path}/man.png -r {tmp_path}/face.png",
        f"--steps {CONFIG.like.steps}",
        "-p a dark street",
    ):
        assert part in told


def test_coal_goes_over_the_base_with_our_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out, coal = tmp_path / "1.png", CONFIG.like.coal
    generator(tmp_path, monkeypatch, 'echo "$@" > "$out"').coal(tmp_path / "base.png", 0.15, "a dark street", 7, out)
    told = out.read_text(encoding="utf-8")
    for part in (
        f"--diffusion-model {CONFIG.files.model.name}",
        f"-i {tmp_path}/base.png --strength 0.15",
        f"--steps {coal.steps}",
    ):
        assert part in told


def test_generator_gone_to_the_processor_is_stopped_at_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Владелец, 16.12.2026: рисует только видеокарта; признак — эта строка в выводе."""
    told = "echo '[W] Failed to allocate pinned memory for 1.2 GB' >&2; exec sleep 30"
    made, start = generator(tmp_path, monkeypatch, told), time.monotonic()
    with pytest.raises(DetectiveError, match="ушёл считать на процессор — остановлен"):
        made.draw("a dark street", 7, tmp_path / "1.png")
    assert time.monotonic() - start < 10


COMPLAINT = "echo '[E] ErrorDeviceLost'; echo bye"


@pytest.mark.parametrize("body", [f"{COMPLAINT}; exit 1", COMPLAINT])
def test_complaint_of_the_generator_is_the_reason_of_the_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str
) -> None:
    """Генератор отказал или смолчал, а картинки нет."""
    with pytest.raises(DetectiveError, match=r"генератор: \[E\] ErrorDeviceLost$"):
        generator(tmp_path, monkeypatch, body).draw("a dark street", 7, tmp_path / "1.png")


def test_generator_out_of_time_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    slow = generator(tmp_path, monkeypatch, "exec sleep 5")
    hasty = StableDiffusion(tmp_path, sealed(tmp_path).model_copy(update={"timeout_s": 0.2}))
    assert slow is not hasty
    with pytest.raises(DetectiveError, match="не уложился"):
        hasty.draw("a dark street", 7, tmp_path / "1.png")


def test_model_that_is_not_the_one_in_the_settings_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Запись дубля называет суммы из настроек: чужая модель сделала бы её ложной."""
    made, out = generator(tmp_path, monkeypatch, 'echo x > "$out"'), tmp_path / "1.png"
    made.draw("a dark street", 7, out)
    write(tmp_path / CONFIG.folder / CONFIG.files.model.name, "another model")
    with pytest.raises(DetectiveError, match=rf"не те, что в config.yaml:\n  {CONFIG.files.model.name} — .*$"):
        made.draw("a dark street", 7, out)


def test_sums_of_the_models_are_counted_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    made, out = generator(tmp_path, monkeypatch, 'echo x > "$out"'), tmp_path / "1.png"
    made.draw("a dark street", 7, out)

    def again(_: Path) -> str:
        raise AssertionError("файлы прежние, а сумма считается заново")

    monkeypatch.setattr("detective.graphics.generator.digest", again)
    made.draw("a dark street", 8, out)


def test_missing_files_are_named_with_their_addresses(tmp_path: Path) -> None:
    with pytest.raises(DetectiveError) as caught:
        StableDiffusion(tmp_path, CONFIG).draw("a dark street", 7, tmp_path / "1.png")
    for file in CONFIG.files.all:
        assert f"{file.name} — {file.url}, sha256 {file.sha256}" in str(caught.value)
