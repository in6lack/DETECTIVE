"""Разбор сценария (US-1.1, US-1.4) и деление на отрывки (ФТ-2)."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from detective.errors import DetectiveError
from detective.voicing.cast import Cast, Narration, Voice, check_cast, load_cast
from detective.voicing.fragments import runs
from detective.voicing.montage import spans
from detective.voicing.script import RUSSIAN, Line, Scene, parse
from fakes import write

REPO = Path(__file__).resolve().parents[2]
LONDON = REPO / "cases" / "01-london"
PASS = REPO / "cases" / "02-pass"
LIMIT = 2000
NARRATION = Narration(direction="low voice", tempo=0.88, sentence_s=0.35, paragraph_s=0.8, turn_s=0.4)
CAST = Cast(model="m", voices={role: Voice(voice=role, name=role) for role in ("ANN", "BEN", "MRS DOVE")})

SCRIPT = """# Title

Any preamble, **bold** and all.

---

## 1. First

*Fog.*

**ANN.** One.

Two.

**BEN (aloud).** Three
goes on.

*A pause.*

**MRS DOVE.** Four.

*The end.*

---

## 2. Second

**ANN.** Five.
"""


def test_cues_remarks_and_continuations() -> None:
    first, second = parse(SCRIPT, "s")

    assert [(x.role, x.text, x.cue, x.remarks) for x in first.lines] == [
        ("ANN", "One.", 1, ("Fog.",)),
        ("ANN", "Two.", 1, ()),
        ("BEN", "Three goes on.", 2, ()),
        ("MRS DOVE", "Four.", 3, ("A pause.",)),
    ]
    assert [x.aloud for x in first.lines] == [False, False, True, False]
    assert (first.number, first.title, first.tail) == (1, "First", ("The end.",))
    assert [x.text for x in second.lines] == ["Five."] and second.tail == ()


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("**MRS DOVE.** Four.", "Four.", "кто говорит"),
        ("**ANN.** One.", "**Ann.** One.", "кто говорит"),
        ("**BEN (aloud).** Three", "**Ben (aloud).** Three", "разметка"),
        ("Two.", "Two *and* a half.", "разметка"),
        ("Two.", "SFX: the phone rings.", "без разметки"),
        ("Two.", "BEN. Two.", "без разметки"),
        ("## 2. Second", "## 3. Second", "не по порядку"),
        ("## 2. Second", "### Second", "не заголовок"),
        ("**ANN.** Five.", "*Only a remark.*", "нет реплик"),
    ],
)
def test_unclear_place_is_refused(old: str, new: str, reason: str) -> None:
    with pytest.raises(DetectiveError, match=reason):
        parse(SCRIPT.replace(old, new), "s")


def test_refusal_names_the_line() -> None:
    with pytest.raises(DetectiveError, match="s, строка 20"):
        parse(SCRIPT.replace("**MRS DOVE.** Four.", "Four."), "s")


def test_text_without_scenes_is_refused() -> None:
    with pytest.raises(DetectiveError, match="ни одной сцены"):
        parse("# Title\n\nText.", "s")


def test_the_real_script_is_read_whole_and_every_role_has_a_voice() -> None:
    """Настоящий сценарий: двенадцать сцен, весь текст реплик разобран, у каждой роли есть голос."""
    text = (LONDON / "SCRIPT-EN.md").read_text(encoding="utf-8")
    scenes = parse(text, "SCRIPT-EN.md")
    cast = load_cast(REPO / "series", LONDON)

    check_cast(scenes, cast)
    assert len(scenes) == 12
    assert sum(len(line.text) for s in scenes for line in s.lines) > 15_000
    for scene in scenes:
        got = runs(scene, cast, LIMIT)
        assert [line for run in got for line in run.lines] == scene.lines
        for fragment in (f for run in got for f in run.fragments):
            assert 0 < sum(len(cast.turn(line).text) for line in fragment.lines) <= LIMIT
    told = [line for s in scenes for line in s.lines if cast.narration(line)]
    assert {line.role for line in told} == {"LAZAR"} and len(told) > 50


def test_role_without_a_voice_is_refused_with_its_place(tmp_path: Path) -> None:
    write(tmp_path / "series/voices.yaml", "model: m\nvoices: {ANN: {voice: a, name: A}}")
    write(tmp_path / "case/voices.yaml", "voices: {BEN: {voice: b, name: B}}")
    cast = load_cast(tmp_path / "series", tmp_path / "case")

    with pytest.raises(DetectiveError, match=r"MRS DOVE \(строка 20\)"):
        check_cast(parse(SCRIPT, "s"), cast)


def test_role_given_twice_is_refused(tmp_path: Path) -> None:
    write(tmp_path / "series/voices.yaml", "model: m\nvoices: {ANN: {voice: a, name: A}}")
    write(tmp_path / "case/voices.yaml", "voices: {ANN: {voice: a, name: A}}")
    with pytest.raises(DetectiveError, match="ANN"):
        load_cast(tmp_path / "series", tmp_path / "case")


def test_runs_break_at_remarks() -> None:
    got = runs(parse(SCRIPT, "s")[0], CAST, LIMIT)
    assert [[x.text for x in run.lines] for run in got] == [["One.", "Two.", "Three goes on."], ["Four."]]
    assert [run.remarks for run in got] == [("Fog.",), ("A pause.",)]
    assert [(f.scene, f.number) for run in got for f in run.fragments] == [(1, 1), (1, 2)]


def test_narration_and_dialogue_are_recorded_apart_and_put_back_in_order() -> None:
    """Рассказ за кадром — свой отрывок с ремаркой; реплика рассказчика вслух остаётся в диалоге."""
    cast = Cast(model="m", voices={**CAST.voices, "ANN": Voice(voice="ANN", name="A", narration=NARRATION)})
    scene = parse(
        "## 1. T\n\n**ANN.** One.\n\n**BEN.** Two.\n\n**ANN (aloud).** Three.\n\n**ANN.** Four.\n\nFive.", "s"
    )[0]

    [run] = runs(scene, cast, LIMIT)

    story, talk = run.fragments
    assert [cast.turn(x).text for x in story.lines] == ["[low voice] One.", "[low voice] Four.", "[low voice] Five."]
    assert [cast.turn(x).text for x in talk.lines] == ["Two.", "Three."]
    assert (story.number, story.narration, talk.number, talk.narration) == (1, NARRATION, 2, None)
    assert [(s.fragment.number, s.first, s.last) for s in spans(run)] == [(1, 0, 0), (2, 0, 1), (1, 1, 2)]


def test_direction_is_written_without_brackets() -> None:
    with pytest.raises(ValidationError):
        Narration(direction="[low voice]", tempo=1, sentence_s=0, paragraph_s=0, turn_s=0)


DIRECTED = """## 1. Dinner

**ANN.** (mocking) No, Mr Tully.

And keep out of my sight.

**BEN (aloud).** (with a sigh,
quietly) Very well.

**ANN.** Good.
"""


def test_note_before_a_cue_is_a_direction_and_not_a_text() -> None:
    """Пометка относится ко всей реплике, до следующей."""
    [scene] = parse(DIRECTED, "s")
    assert [(x.text, x.direction, x.aloud) for x in scene.lines] == [
        ("No, Mr Tully.", "mocking", False),
        ("And keep out of my sight.", "mocking", False),
        ("Very well.", "with a sigh, quietly", True),
        ("Good.", None, False),
    ]


def test_note_of_a_russian_script_is_not_a_text_either() -> None:
    [scene] = parse("## 1. Ужин\n\n**БЕН (вслух).** (с издёвкой) Нет, мистер Тулли.", "SCRIPT-RU.md", RUSSIAN)
    assert [(x.text, x.direction) for x in scene.lines] == [("Нет, мистер Тулли.", "с издёвкой")]


@pytest.mark.parametrize(
    ("cue", "reason"),
    [
        ("**ANN.** (mocking No.", "целиком в скобках"),
        ("**ANN.** (mocking) (loud) No.", "одна"),
        ("**ANN.** No.\n\n(mocking) Never.", "только в начале реплики"),
        ("**ANN.** () No.", "пустая пометка"),
        ("**ANN.** (mocking)", "нет слов"),
        ("**ANN.** (*mocking*) No.", "разметка"),
        ("**ANN.** ([mocking]) No.", "разметка"),
        ("**ANN.** (mocking) BEN. No.", "без разметки"),
    ],
)
def test_unclear_note_is_refused(cue: str, reason: str) -> None:
    with pytest.raises(DetectiveError, match=f"s, строка .*{reason}"):
        parse(f"## 1. One\n\n{cue}\n", "s")


def test_brackets_inside_a_phrase_are_its_words() -> None:
    [scene] = parse("## 1. One\n\n**ANN.** (mocking) Who broke it (and when)?", "s")
    assert [(x.text, x.direction) for x in scene.lines] == [("Who broke it (and when)?", "mocking")]


def test_direction_goes_to_the_service_in_square_brackets() -> None:
    """У рассказа своя манера: пометка реплики добавляется к ней."""
    cast = Cast(model="m", voices={**CAST.voices, "BEN": Voice(voice="BEN", name="B", narration=NARRATION)})
    lines = [
        Line("ANN", "No.", 1, direction="mocking"),
        Line("BEN", "No.", 2, direction="drily"),
        Line("BEN", "No.", 3, direction="drily", aloud=True),
        Line("BEN", "No.", 4),
        Line("ANN", "No.", 5),
    ]
    assert [cast.turn(line).text for line in lines] == [
        "[mocking] No.",
        "[low voice, drily] No.",
        "[drily] No.",
        "[low voice] No.",
        "No.",
    ]


def test_notes_of_the_second_episode_are_read_whole() -> None:
    """Настоящий сценарий второй серии: реплик с пометкой столько, сколько скобок сразу после роли."""
    text = (PASS / "SCRIPT-EN.md").read_text(encoding="utf-8")
    scenes = parse(text, "SCRIPT-EN.md")
    directed = {(scene.number, line.cue) for scene in scenes for line in scene.lines if line.direction}
    assert len(directed) == text.count(".** (") > 0


def scene_of(*lines: tuple[int, int]) -> Scene:
    """Сцена из абзацев: номер реплики и длина."""
    return Scene(1, "t", [Line("ANN", "x" * size, cue, at=at) for at, (cue, size) in enumerate(lines)])


def sizes(scene: Scene, cast: Cast = CAST) -> list[int]:
    [run] = runs(scene, cast, 100)
    return [sum(len(line.text) for line in f.lines) for f in run.fragments]


def test_long_run_is_split_between_cues() -> None:
    assert sizes(scene_of((1, 40), (1, 40), (2, 40), (3, 10))) == [80, 50]


def test_long_cue_is_split_between_paragraphs() -> None:
    assert sizes(scene_of((1, 60), (1, 60), (2, 30))) == [60, 90]


def test_direction_counts_towards_the_limit() -> None:
    """Ремарка уходит в сервис вместе с текстом: «[low voice] » — двенадцать знаков на абзац."""
    cast = Cast(model="m", voices={"ANN": Voice(voice="ANN", name="A", narration=NARRATION)})
    assert sizes(scene_of((1, 38), (2, 38)), cast) == [76]
    assert sizes(scene_of((1, 39), (2, 38)), cast) == [39, 38]


def test_paragraph_over_the_limit_is_refused() -> None:
    with pytest.raises(DetectiveError, match="длиннее предела"):
        sizes(scene_of((1, 101)))


@pytest.mark.parametrize("cue", ["**BEN.** ...", "**BEN.** — …", "**BEN.** Yes.\n\n..."])
def test_cue_without_words_is_refused(cue: str) -> None:
    """Ревью Codex 11.12.2026: читать в ней нечего, и из файла времени пропадала и она, и ремарка перед ней."""
    with pytest.raises(DetectiveError, match="нет слов"):
        parse(f"## 1. One\n\n*A clock ticks.*\n\n{cue}\n", "S")


RUSSIAN_SCRIPT = """# Название

## 1. Первая

*Туман.*

**ЭНН.** Раз.

Два.

**БЕН (вслух).** Три
дальше.

**МИССИС ДАВ.** Четыре, «ёлка».
"""


def test_russian_script_is_read_with_russian_roles_and_aloud() -> None:
    """`docs/ARCHIVE/TZ-subtitles-ru.md`, ФТ-2: русский текст серии — те же правила, свои роли и «вслух»."""
    (scene,) = parse(RUSSIAN_SCRIPT, "SCRIPT-RU.md", RUSSIAN)
    assert [(x.role, x.text, x.cue, x.aloud) for x in scene.lines] == [
        ("ЭНН", "Раз.", 1, False),
        ("ЭНН", "Два.", 1, False),
        ("БЕН", "Три дальше.", 2, True),
        ("МИССИС ДАВ", "Четыре, «ёлка».", 3, False),
    ]


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("Два.", "По-английски — *dahlia*.", "разметка"),
        ("Два.", "БЕН. Два.", "без разметки"),
        ("**ЭНН.** Раз.", "**ANN.** Раз.", "кто говорит"),
        ("**БЕН (вслух).** Три", "**БЕН (aloud).** Три", "разметка"),
    ],
)
def test_unclear_place_of_a_russian_script_is_refused(old: str, new: str, reason: str) -> None:
    """Курсив внутри русской реплики — отказ: в субтитрах оформления нет (граничные случаи ТЗ)."""
    with pytest.raises(DetectiveError, match=reason):
        parse(RUSSIAN_SCRIPT.replace(old, new), "SCRIPT-RU.md", RUSSIAN)


def test_english_script_does_not_take_russian_roles() -> None:
    with pytest.raises(DetectiveError, match="кто говорит"):
        parse(RUSSIAN_SCRIPT, "SCRIPT-EN.md")
