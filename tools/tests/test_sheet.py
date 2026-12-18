"""Лист Киры и документы: ссылки, порядок событий, задание отрисовщику и красное в отчёте (US-2; ФТ-2, ФТ-4, ФТ-8)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from detective.errors import DetectiveError
from detective.graphics.jobs import Artist
from detective.graphics.plans import Plan, place
from detective.graphics.storyboard import (
    Board,
    CardEntry,
    Cue,
    DocumentEntry,
    NicknameEntry,
    Row,
    SheetBook,
    Storyboard,
)
from detective.graphics.studio import what
from film import Film
from test_shots import CONFIG, FPS, TALK, TICK_S, board, shot, told

BOOK = SheetBook(
    centre="vic",
    cards={
        "vic": CardEntry(name="Vic Victim", picture="hall"),
        "ann": CardEntry(name="Ann", picture="hall", crop=(0.1, 0.2, 0.3, 0.4)),
        "ben": CardEntry(name="Ben", picture="hall"),
    },
    nicknames={"owl": NicknameEntry(name="The Owl", sum="£5", card="ben")},
    notes={"smell": "Smell"},
)
DOCUMENTS = {
    "ledger": DocumentEntry(
        paper="ledger", hand="jimmy", rows=(Row(scrawl=True), Row(text="The Owl", right="£5", name="owl"))
    ),
    "columns": DocumentEntry(
        paper="notebook",
        hand="kira",
        rows=(
            Row(head="Wet", column=0),
            Row(text="Ann", column=0, name="ann-wet"),
            Row(head="Cold", column=1),
            Row(text="Ann", column=1, name="ann-cold"),
        ),
    ),
}
COLUMNS = {"view": "document", "document": "columns"}
SHEET = {"view": "sheet", "cards": ["vic", "ann"], "lines": [1]}


def sheet_board(*shots: dict[str, Any]) -> Storyboard:
    return replace(board(*shots), sheet=BOOK, documents=DOCUMENTS)


def sheet_plans(*shots: dict[str, Any]) -> tuple[Plan, ...]:
    return place(told(TALK), sheet_board(*shots), CONFIG)[0].plans


def refusal(*shots: dict[str, Any]) -> str:
    with pytest.raises(DetectiveError) as caught:
        sheet_plans(*shots)
    return str(caught.value)


def frames(seconds: float) -> int:
    return round(seconds * FPS)


# ---------------------------------------------------------------------------------------------- лист


def test_sheet_plan_with_every_event_fits_and_each_event_lasts_its_own_time() -> None:
    cues: list[dict[str, Any]] = [
        {"at": "It was", "pin": "ben"},
        {"at": "a dark", "thread": "ben"},
        {"at": "night", "write": 2},
        {"at": "Nobody came", "note": "smell"},
        {"at": {"remark": "A knock."}, "pin": "owl"},
        {"at": "Who", "turn": "owl"},
        {"at": "is there", "circle": "line 2"},
        {"at": {"quote": "Nobody", "nth": 2}, "snap": "ben"},
    ]
    (plan,) = sheet_plans(shot("a", "start", *cues, show=SHEET))
    effects = CONFIG.effects
    lengths = {event.cue.action[0]: event.end - event.start for event in plan.events}
    assert lengths["pin"] == frames(effects.pin_s)
    assert lengths["thread"] == frames(effects.thread_s)
    assert lengths["turn"] == frames(effects.turn_s)
    assert lengths["circle"] == frames(effects.circle_s)
    assert lengths["write"] == frames(0.5)  # строка пишется, пока её говорят
    assert lengths["note"] == frames(1.0)
    assert [event.red for event in plan.events] == [False, True, False, False, False, False, True, True]


def test_clock_runs_while_its_place_sounds() -> None:
    show = {**SHEET, "notes": ["smell"]}
    (plan,) = sheet_plans(shot("a", "start", {"at": {"remark": "A knock."}, "clock": True}, show=show))
    (event,) = plan.events
    assert event.end - event.start == frames(0.5)


def test_clock_runs_on_to_the_end_of_a_later_place() -> None:
    show = {**SHEET, "notes": ["smell"]}
    cue = {"at": {"remark": "A knock."}, "to": "Who is there?", "clock": True}
    (plan,) = sheet_plans(shot("a", "start", cue, show=show))
    (event,) = plan.events
    assert event.end - event.start == frames(2.0)  # ремарка, полсекунды тишины и три слова по полсекунды


LAST = {"quote": "Nobody.", "nth": 2}


@pytest.mark.parametrize(
    ("cue", "why"),
    [
        ({"at": "Who is there?", "to": "It was"}, "кончается раньше, чем начинается"),
        ({"at": {"remark": "A knock."}, "to": LAST}, "кончается за планом"),
        ({"at": {"remark": "A knock."}, "to": "Ghost words"}, "нет слов «Ghost words»"),
    ],
)
def test_event_to_a_place_is_checked(cue: dict[str, Any], why: str) -> None:
    shots = [shot("a", "start", {**cue, "clock": True}, show=SHEET), shot("b", LAST, show=SHEET)]
    assert why in refusal(*shots)


def test_only_an_event_that_lasts_while_its_place_sounds_runs_to_a_place() -> None:
    with pytest.raises(ValidationError, match="до места"):
        Cue.model_validate({"at": "It was", "to": "Nobody came", "pin": "ann"})


def test_clock_to_a_place_is_named_with_both_places(tmp_path: Path) -> None:
    film = Film(tmp_path)
    film.case("sheet.yaml", {"centre": "vic", "cards": {"vic": {"name": "Vic", "picture": "room"}}})
    show = {"view": "sheet", "cards": ["vic"]}
    cue = {"at": "scene begins", "to": "scene begins", "clock": True}
    film.board(2, [{"name": "list", "at": "start", "show": show, "cues": [cue]}])
    film.graphics.shots(2)
    assert any(line.endswith("clock — «scene begins» – «scene begins»") for line in film.said)


def test_clock_is_named_without_a_value(tmp_path: Path) -> None:
    film = Film(tmp_path)
    film.case("sheet.yaml", {"centre": "vic", "cards": {"vic": {"name": "Vic", "picture": "room"}}})
    show = {"view": "sheet", "cards": ["vic"]}
    film.board(2, [{"name": "list", "at": "start", "show": show, "cues": [{"at": "scene begins", "clock": True}]}])
    film.graphics.shots(2)
    assert any(line.endswith("clock — «scene begins»") for line in film.said)


@pytest.mark.parametrize(
    ("show", "cue", "why"),
    [
        ({**SHEET, "cards": ["zed"]}, {}, "нет карточки zed в sheet.yaml"),
        ({**SHEET, "nicknames": ["fox"]}, {}, "нет прозвища fox"),
        ({**SHEET, "notes": ["taste"]}, {}, "нет заметки taste"),
        ({**SHEET, "lines": [9]}, {}, "нет строки 9 в inventory.yaml"),
        (SHEET, {"pin": "ann"}, "карточка ann уже на листе"),
        (SHEET, {"write": 1}, "строка 1 уже на листе"),
        (SHEET, {"thread": "ben"}, "нить к ben не протянуть"),
        (SHEET, {"thread": "vic"}, "нить к vic не протянуть"),
        ({**SHEET, "cards": ["ann", "ben"]}, {"thread": "ben"}, "не от чего тянуть: карточки vic на листе нет"),
        ({**SHEET, "threads": ["ann"]}, {"thread": "ann"}, "нить к ann уже натянута"),
        (SHEET, {"snap": "ann"}, "рвётся нить к ann, а её нет"),
        ({**SHEET, "cards": ["ann"], "threads": ["ann"]}, {}, "нитям не от чего тянуться: карточки vic на листе нет"),
        ({**SHEET, "close": "line 01"}, {}, "крупно line 01 — этого на листе нет"),
        (SHEET, {"circle": "line 01"}, "обвести line 01 нельзя"),
        (SHEET, {"turn": "owl"}, "перевернуть owl нельзя"),
        ({**SHEET, "nicknames": ["owl"], "turned": ["owl"]}, {"turn": "owl"}, "перевернуть owl нельзя"),
        (SHEET, {"circle": "line 2"}, "обвести line 2 нельзя"),
        (SHEET, {"circle": "cards"}, "обвести cards нельзя"),
        ({**SHEET, "close": "owl"}, {}, "крупно owl — этого на листе нет"),
        ({**SHEET, "close": "nicknames"}, {}, "крупно nicknames — этого на листе нет"),
        (SHEET, {"tick": "ann"}, "у вида sheet не бывает события tick"),
        (SHEET, {"flash": [0, 0]}, "у вида sheet не бывает события flash"),
        ({"view": "document", "document": "diary"}, {}, "нет документа diary в documents.yaml"),
        ({"view": "document", "document": "ledger", "close": "cat"}, {}, "в документе ledger нет строки cat"),
        ({"view": "document", "document": "ledger"}, {"circle": "cat"}, "в документе ledger нет строки cat"),
        ({"view": "document", "document": "ledger"}, {"pin": "ann"}, "у вида document не бывает события pin"),
        (COLUMNS, {"note": "cat"}, "в документе columns нет строки cat"),
        ({"view": "document", "document": "ledger"}, {"note": "owl"}, "в документе ledger не пишут"),
    ],
)
def test_reference_to_nothing_or_event_out_of_turn_is_refused(
    show: dict[str, Any], cue: dict[str, Any], why: str
) -> None:
    """ФТ-2: всё названное есть в деле, и лист не делает невозможного."""
    cues = [{"at": "Nobody came", **cue}] if cue else []
    assert why in refusal(shot("a", "start", *cues, show=show))


def test_thread_snapped_in_a_plan_is_not_pulled_again_in_it() -> None:
    """Порванная нить в том же плане не тянется заново: лист рисует одну нить к карточке за план."""
    cues = [{"at": "It was", "snap": "ann"}, {"at": "Nobody came", "thread": "ann"}]
    assert "нить к ann в этом плане уже порвана" in refusal(
        shot("a", "start", *cues, show={**SHEET, "threads": ["ann"]})
    )


def test_cards_that_do_not_fit_the_sheet_are_refused_before_drawing() -> None:
    """Раскадровка отказывает сама, а не отрисовщик посреди черновика. Во второй серии вокруг жертвы — семеро."""
    entry = CardEntry(name="X", picture="hall")

    def book(around: int) -> SheetBook:
        return BOOK.model_copy(update={"cards": BOOK.cards | {f"x{n}": entry for n in range(around - 2)}})

    show = shot("a", "start", show=SHEET)
    place(told(TALK), replace(sheet_board(show), sheet=book(8)), CONFIG)
    with pytest.raises(DetectiveError, match=r"карточек вокруг vic в sheet\.yaml 9, а на листе помещается 8"):
        place(told(TALK), replace(sheet_board(show), sheet=book(9)), CONFIG)


def test_case_without_a_sheet_is_refused() -> None:
    with pytest.raises(DetectiveError, match=r"у дела нет sheet\.yaml"):
        place(told(TALK), board(shot("a", "start", show=SHEET)), CONFIG)


def test_what_is_pinned_during_the_plan_can_be_threaded_circled_and_taken_close() -> None:
    cues = [{"at": "It was", "pin": "ben"}, {"at": "night", "thread": "ben"}, {"at": "Nobody came", "circle": "ben"}]
    sheet_plans(shot("a", "start", *cues, show={**SHEET, "close": "cards"}))


@pytest.mark.parametrize(
    "broken",
    [
        {"centre": "zed", "cards": {"vic": {"name": "V", "picture": "p"}}},
        {
            "centre": "vic",
            "cards": {"vic": {"name": "V", "picture": "p"}},
            "nicknames": {"o": {"name": "O", "sum": "1", "card": "zed"}},
        },
        {"centre": "vic", "cards": {"vic": {"name": "V", "picture": "p"}}, "notes": {"vic": "Vic"}},
        {"centre": "vic", "cards": {"vic": {"name": "V", "picture": "p"}}, "notes": {"lines": "All"}},
    ],
)
def test_sheet_of_the_case_out_of_form_is_refused(broken: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        SheetBook.model_validate(broken)


@pytest.mark.parametrize(
    "broken",
    [
        {"view": "sheet", "turned": ["owl"]},
        {"view": "sheet", "threads": ["ann"]},
        {"view": "sheet", "clock": True},
    ],
)
def test_sheet_plan_out_of_form_is_refused(broken: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Board.model_validate([{"name": "a", "at": "start", "show": broken}])


@pytest.mark.parametrize("row", [{}, {"scrawl": True, "text": "x"}, {"scrawl": True, "head": "x"}])
def test_document_row_is_text_or_scrawl(row: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Row.model_validate(row)


def test_notebook_writes_its_rows_while_they_sound_and_circles_only_what_is_written() -> None:
    cues = [
        {"at": "It was", "note": "ann-wet"},
        {"at": "Who", "note": "ann-cold"},
        {"at": "is there", "circle": "ann-cold"},
    ]
    (plan,) = sheet_plans(shot("a", "start", *cues, show=COLUMNS))
    write, _, circle = plan.events
    assert (write.end - write.start, write.red, circle.red) == (frames(1.0), False, True)  # пишется, пока звучит место


@pytest.mark.parametrize(
    ("cues", "why"),
    [
        (
            [{"at": "It was", "circle": "ann-wet"}, {"at": "Who", "note": "ann-wet"}],
            "обвести ann-wet нельзя: её ещё не написали",
        ),
        ([{"at": "It was", "note": "ann-wet"}, {"at": "Who", "note": "ann-wet"}], "строку ann-wet пишут не один раз"),
    ],
)
def test_notebook_refuses_writing_out_of_turn(cues: list[dict[str, Any]], why: str) -> None:
    assert why in refusal(shot("a", "start", *cues, show=COLUMNS))


def test_underline_is_red_drawn_while_its_row_is_read_and_only_under_a_row_that_is_there() -> None:
    """Кира читает запись: красный карандаш подчёркивает строку, пока она звучит, и черта бледнеет (владелец,
    18.12.2026: внимание — на строку, а блокнот не исписан красным)."""
    cues: list[dict[str, Any]] = [
        {"at": "It was", "note": "ann-wet"},
        {"at": {"remark": "A knock."}, "to": "Who is there?", "underline": "ann-wet"},
    ]
    (plan,) = sheet_plans(shot("a", "start", *cues, show=COLUMNS))
    _, under = plan.events
    assert (under.red, under.end - under.start) == (True, frames(2.0))  # до конца «Who is there?»


@pytest.mark.parametrize(
    ("cue", "why"),
    [
        ({"at": "It was", "underline": "cat"}, "в документе columns нет строки cat"),
        ({"at": {"quote": "It was", "plus_s": -0.2}, "underline": "ann-cold"}, "красное выдаёт разгадку"),
    ],
)
def test_underline_of_no_row_or_before_its_words_is_refused(cue: dict[str, Any], why: str) -> None:
    assert why in refusal(shot("a", "start", cue, show=COLUMNS))


def test_underline_is_not_drawn_under_a_row_not_yet_written() -> None:
    cues = [{"at": "It was", "underline": "ann-wet"}, {"at": "Who", "note": "ann-wet"}]
    assert "подчеркнуть ann-wet нельзя: её ещё не написали" in refusal(shot("a", "start", *cues, show=COLUMNS))


def test_underline_is_only_for_documents() -> None:
    cue = {"at": "It was", "underline": "x"}
    assert "у вида sheet не бывает события underline" in refusal(shot("a", "start", cue, show=SHEET))


@pytest.mark.parametrize(
    "rows",
    [
        [{"text": "Ann", "column": 0}, {"text": "Ben"}],  # столбцы — у всех строк или ни у одной
        [{"head": "Wet"}],  # заголовок бывает только у столбца
        [{"text": "Ann", "column": 0, "right": "£5"}],  # сумм в блокноте нет
        [{"text": "Ann", "right": "£5"}],
        [{"scrawl": True, "column": 0}],
        [{"scrawl": True}],
    ],
)
def test_notebook_is_columns_or_one_list(rows: list[dict[str, Any]]) -> None:
    with pytest.raises(ValidationError):
        DocumentEntry.model_validate({"paper": "notebook", "hand": "kira", "rows": rows})


def test_notebook_page_without_columns_is_a_list() -> None:
    rows = [{"text": "The moon set at 9.50.", "name": "moon"}, {"text": "The baby was crying."}]
    made = DocumentEntry.model_validate({"paper": "notebook", "hand": "kira", "rows": rows})
    assert [row.column for row in made.rows] == [None, None]


@pytest.mark.parametrize(
    ("paper", "row", "why"),
    [
        ("ledger", {"head": "copper", "name": "a"}, "в книге нет заглавных слов"),
        ("print", {"scrawl": True}, "на печатной странице нет сумм и зачёркнутого"),
        ("print", {"text": "x", "right": "£5"}, "на печатной странице нет сумм и зачёркнутого"),
    ],
)
def test_document_row_holds_only_what_its_paper_draws(paper: str, row: dict[str, Any], why: str) -> None:
    with pytest.raises(ValidationError, match=why):
        DocumentEntry.model_validate({"paper": paper, "hand": "jimmy", "rows": [row]})


def test_only_notebook_has_columns() -> None:
    with pytest.raises(ValidationError, match="столбцы — только в блокноте"):
        DocumentEntry.model_validate({"paper": "ledger", "hand": "jimmy", "rows": [{"text": "x", "column": 1}]})


def test_document_rows_have_names_once() -> None:
    with pytest.raises(ValidationError, match="занято дважды: a"):
        DocumentEntry(paper="print", hand="print", rows=(Row(text="x", name="a"), Row(text="y", name="a")))


# ---------------------------------------------------------------------------------- задание отрисовщику


def view_of(show: dict[str, Any], *cues: dict[str, Any], root: Path) -> tuple[dict[str, Any], tuple[str, ...]]:
    made = sheet_board(shot("a", "start", *cues, show=show))
    scene = place(told(TALK), made, CONFIG)[0]
    (drawing,) = Artist(root, root / "out", made, CONFIG, tick_s=TICK_S).drawings(scene)
    return drawing.view, drawing.missing


def test_sheet_view_keeps_every_thing_in_its_own_place(tmp_path: Path) -> None:
    """Место вещи — её номер среди всех вещей дела: от плана к плану она не сдвигается."""
    show = {**SHEET, "lines": [2], "nicknames": ["owl"], "threads": ["ann"]}
    cues = [{"at": "It was", "pin": "ben"}, {"at": "Nobody came", "note": "smell"}, {"at": "Who", "turn": "owl"}]
    view, missing = view_of(show, *cues, root=tmp_path)
    assert view["slots"] == {"ring": 2, "rows": 3, "tags": 1}
    assert [(card["name"], card["slot"], card["title"]) for card in view["cards"]] == [
        ("vic", -1, "Vic Victim"),
        ("ann", 0, "Ann"),
        ("ben", 1, "Ben"),
    ]
    assert view["cards"][1]["crop"] == [0.1, 0.2, 0.3, 0.4]
    assert view["cards"][0]["missing"] == "Прихожая"  # портрета ещё нет: в черновике — что на нём будет
    assert missing == ("hall", "hall", "hall", "hall")
    assert view["lines"] == [{"name": "line 2", "row": 1, "text": "2. Glass"}]
    assert view["notes"] == [{"name": "smell", "row": 2, "text": "Smell"}]
    (owl,) = view["nicknames"]
    assert (owl["title"], owl["sum"], owl["card"]["name"]) == ("The Owl", "£5", "ben")  # перевернут — нужен портрет
    assert (view["threads"], view["turned"], view["smallest"]) == (["ann"], [], CONFIG.text.min_px)


def test_clock_in_the_job_ticks_with_the_clock_heard(tmp_path: Path) -> None:
    """Стрелка прыгает на тике, который слышно: шаг — тот же, что у звука часов."""
    view, _ = view_of(SHEET, {"at": {"remark": "A knock."}, "clock": True}, root=tmp_path)
    (clock,) = view["events"]
    assert (clock["kind"], clock["tick"]) == ("clock", round(TICK_S * FPS))


def test_underline_in_the_job_knows_how_long_it_is_drawn_and_fades(tmp_path: Path) -> None:
    view, _ = view_of(COLUMNS, {"at": "It was", "underline": "ann-wet"}, root=tmp_path)
    (under,) = view["events"]
    effects = CONFIG.effects
    assert (under["kind"], under["draw"], under["fade"]) == (
        "underline",
        frames(effects.underline_s),
        frames(effects.underline_fade_s),
    )


def test_nickname_that_is_not_turned_needs_no_portrait(tmp_path: Path) -> None:
    view, _ = view_of({**SHEET, "nicknames": ["owl"]}, root=tmp_path)
    assert view["nicknames"][0]["card"] is None


def test_document_view_carries_its_rows(tmp_path: Path) -> None:
    view, missing = view_of({"view": "document", "document": "ledger", "close": "owl"}, root=tmp_path)
    assert (view["paper"], view["hand"], view["close"], missing) == ("ledger", "jimmy", "owl", ())
    assert view["rows"][1] == {
        "text": "The Owl",
        "right": "£5",
        "head": None,
        "scrawl": False,
        "name": "owl",
        "column": None,
    }


def test_notebook_view_carries_columns(tmp_path: Path) -> None:
    view, _ = view_of(COLUMNS, {"at": "Who", "note": "ann-cold"}, root=tmp_path)
    assert (view["paper"], [row["column"] for row in view["rows"]]) == ("notebook", [0, 0, 1, 1])
    assert view["events"][0]["kind"] == "note" and view["events"][0]["value"] == "ann-cold"


def test_plan_line_names_the_document_and_the_close_up() -> None:
    plan, other = sheet_plans(
        shot("a", "start", show={"view": "document", "document": "ledger"}),
        shot("b", "Who", show={**SHEET, "close": "line 1"}),
    )
    assert (what(plan), what(other)) == ("a: document ledger", "b: sheet крупно line 1")


def test_shots_names_every_red_thing_and_when_it_appears(tmp_path: Path) -> None:
    """ФТ-8: красное раньше слов выдаёт разгадку — команда shots печатает всё красное."""
    film = Film(tmp_path)
    film.case(
        "sheet.yaml",
        {
            "centre": "vic",
            "cards": {"vic": {"name": "Vic", "picture": "room"}, "ann": {"name": "Ann", "picture": "room"}},
        },
    )
    show = {"view": "sheet", "cards": ["vic", "ann"], "threads": ["ann"]}
    film.board(2, [{"name": "list", "at": "start", "show": show, "cues": [{"at": "scene begins", "snap": "ann"}]}])
    film.graphics.shots(2)
    red = [line for line in film.said if "КРАСНОЕ" in line]
    assert len(red) == 2
    assert "с начала  нити к ann" in red[0]
    assert "snap ann — «scene begins»" in red[1]
