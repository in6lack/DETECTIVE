"""Иллюстрации: приметы, описание для генератора, дубли и лист с ними (US-3.1, ФТ-5)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from detective.config import Config, PictureConfig, load
from detective.errors import DetectiveError
from detective.files import digest
from detective.graphics.generator import StableDiffusion
from detective.graphics.look import Look, load_look
from detective.graphics.storyboard import load_storyboard
from detective.graphics.studio import GPU_LOCK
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
    people={"lazar": "a tall detective"},
    places={"attic": "an attic"},
    things={"camera": "a camera"},
)


def test_description_is_the_style_and_the_scene_with_the_look_of_everyone_in_it() -> None:
    assert LOOK.prompt("{lazar} in\n{attic}.") == "Ink wash. a tall detective in an attic."


def test_thing_is_described_but_is_not_somebody_on_the_picture() -> None:
    assert LOOK.prompt("{lazar} holds {camera}") == "Ink wash. a tall detective holds a camera"
    assert LOOK.people_on("{lazar} holds {camera}") == ["lazar"]


def test_unknown_name_is_refused() -> None:
    with pytest.raises(DetectiveError, match="нет примет: watson"):
        LOOK.prompt("{lazar} and {watson}")


def test_look_of_the_case_joins_that_of_the_series(tmp_path: Path) -> None:
    write(tmp_path / "series/look.yaml", "{style: Ink., people: {lazar: a detective}, things: {camera: a camera}}")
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
    write(tmp_path / "series/look.yaml", "{style: Ink., people: {lazar: a detective}, things: {camera: a camera}}")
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
    sheet = film.graphics.picture("room", 1)
    sheet_of_one, first = size(sheet), (folder(film) / "1.png").read_bytes()
    film.graphics.picture("room", 2)

    assert sorted(file.name for file in folder(film).glob("*.png")) == ["1.png", "2.png", "3.png"]
    assert (folder(film) / "1.png").read_bytes() == first
    tile, cell = CONFIG.sheet.width, CONFIG.sheet.width * CONFIG.height // CONFIG.width // 2 * 2
    assert sheet_of_one == (tile, cell)  # клетка — в пропорциях дубля, хоть подставная картинка и уже
    assert size(sheet) == (2 * tile, 2 * cell)  # три дубля — два ряда


def test_number_of_takes_is_taken_from_the_settings(film: Film) -> None:
    film.graphics.picture("room", None)
    assert len(film.generator.asked) == CONFIG.takes


def test_every_take_has_a_seed_of_its_own_and_a_record_of_what_it_is_made_of(film: Film) -> None:
    film.graphics.picture("room", 2)
    (prompt, first), (_, second) = film.generator.asked
    assert prompt == "Ink. a detective, alone."
    assert first != second
    record = json.loads((folder(film) / "2.json").read_text(encoding="utf-8"))
    assert (record["prompt"], record["seed"]) == (prompt, second)
    assert record["files"][CONFIG.files.model.name] == CONFIG.files.model.sha256


def test_broken_take_is_not_a_take(film: Film) -> None:
    film.generator.fail = True
    with pytest.raises(DetectiveError, match="видеокарта отказала"):
        film.graphics.picture("room", 1)
    assert list(folder(film).iterdir()) == []

    film.generator.fail = False
    film.graphics.picture("room", 1)
    assert [file.name for file in folder(film).glob("*.png")] == ["1.png"]


def test_take_whose_picture_is_lost_keeps_its_number(film: Film) -> None:
    film.graphics.picture("room", 1)
    (folder(film) / "1.png").unlink()
    film.graphics.picture("room", 1)
    assert (folder(film) / "2.png").is_file()


def test_picture_unknown_or_without_a_description_is_refused(film: Film) -> None:
    with pytest.raises(DetectiveError, match="нет картинки attic, есть: hall, room"):
        film.graphics.picture("attic", 1)
    with pytest.raises(DetectiveError, match="у картинки hall нет описания"):
        film.graphics.picture("hall", 1)
    assert film.generator.asked == []


def test_busy_videocard_is_refused(film: Film) -> None:
    with exclusive(film.root / GPU_LOCK, "занято"), pytest.raises(DetectiveError, match="видеокарта занята"):
        film.graphics.picture("room", 1)
    assert film.generator.asked == []


# --------------------------------------------------------------------------------------- дубль со стороны


def image(file: Path, width: int, height: int) -> Path:
    """Картинка со стороны: так её отдаёт ChatGPT — PNG своего размера."""
    file.parent.mkdir(parents=True, exist_ok=True)
    source = f"color=c=gray:s={width}x{height}"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source, "-frames:v", "1", str(file)], check=True)
    return file


def test_take_from_outside_is_the_next_take_of_the_same_size_with_a_record_where_it_is_from(film: Film) -> None:
    film.graphics.picture("room", 1)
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
    for file in CONFIG.files.all:
        write(root / CONFIG.folder / file.name, "")
    program = root / CONFIG.folder / CONFIG.files.program.name
    last = "for out; do :; done; out=$(printf '%s' \"$out\" | tr '\\\\' /)"
    write(program, f"#!/bin/sh\n{last}\n{body}\n")
    program.chmod(0o755)
    programs(root, monkeypatch, wslpath='echo "$2"')
    return StableDiffusion(root, sealed(root))


def sealed(root: Path) -> PictureConfig:
    """Настройки с суммами тех файлов, что лежат в папке генератора."""
    files = CONFIG.files.model_dump()
    for file in files.values():
        file["sha256"] = digest(root / CONFIG.folder / file["name"])
    return PictureConfig.model_validate(CONFIG.model_dump() | {"files": files})


def test_generator_is_told_what_to_draw_and_where(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out = tmp_path / "1.png"
    generator(tmp_path, monkeypatch, 'echo "$@" > "$out"; pwd >> "$out"').draw("a dark street", 7, out)
    told, where = out.read_text(encoding="utf-8").splitlines()
    for part in ("-p a dark street", "-s 7", f"-W {CONFIG.width} -H {CONFIG.height}", f"--vae {CONFIG.files.vae.name}"):
        assert part in told
    assert where == str(tmp_path / CONFIG.folder), "модели названы от папки генератора"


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
