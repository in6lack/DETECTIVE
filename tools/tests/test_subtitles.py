"""Субтитры серии: деление реплик на титры, время показа, файл SubRip (`docs/ARCHIVE/TZ-release.md`, US-1,
ФТ-1–ФТ-3, ФТ-7)."""

from __future__ import annotations

import re
from typing import Any

import pytest

from detective.config import SubtitleConfig
from detective.errors import DetectiveError
from detective.graphics.episode import Episode
from detective.graphics.subtitles import Title, subrip, titles

LIMITS = SubtitleConfig(line_chars=42, lines=2, min_s=0.833, max_s=7, gap_s=0.083)
WORD_S = 0.3  # подставное слово звучит столько
SPACE_S = 0.05  # и столько тишины после него
NARRATION = (
    "I came to the house at nine, and the door was open. Nobody answered when I knocked, so I went in, "
    "past the coats and the umbrellas, and up the narrow stairs to the room where the light was still on."
)


def line(text: str, start_s: float, role: str = "LAZAR", word_s: float = WORD_S) -> dict[str, Any]:
    """Реплика: слова одно за другим с начала start_s."""
    words, at = [], start_s
    for word in text.split():
        words.append({"text": word, "start_s": round(at, 3), "end_s": round(at + word_s, 3)})
        at += word_s + SPACE_S
    return {
        "kind": "line",
        "role": role,
        "text": text,
        "start_s": start_s,
        "end_s": words[-1]["end_s"],
        "words": words,
    }


def episode(*events: dict[str, Any]) -> Episode:
    end = max(event["end_s"] for event in events) + 1
    scene = {"number": 1, "title": "One", "start_s": 0.0, "end_s": end, "events": list(events)}
    return Episode.model_validate({"duration_s": end, "scenes": [scene]})


def text(shown: list[Title]) -> str:
    return " ".join(" ".join(title.lines) for title in shown)


def test_short_line_is_one_title_with_its_text_from_its_first_word_to_its_last() -> None:
    """US-1.1, ФТ-2."""
    said = line("Mr Hale was never here, Kira.", 1.0, word_s=0.4)
    (title,) = titles(episode(said), LIMITS)
    assert title.lines == ("Mr Hale was never here, Kira.",)
    assert title.start_s == said["words"][0]["start_s"]
    assert title.end_s == said["words"][-1]["end_s"]


def test_long_narration_is_cut_on_sentences_then_on_commas_within_the_limits() -> None:
    """US-1.2, ФТ-3, КУ-2: ни строки длиннее предела, ни титра дольше предела; текст реплики — весь и по порядку."""
    said = line(NARRATION, 2.0)
    shown = titles(episode(said), LIMITS)

    assert text(shown) == NARRATION
    assert shown[0].lines[-1].endswith("open."), "первая граница — конец предложения"
    assert all(title.lines[-1][-1] in ",." for title in shown), "второе предложение делится по запятым"
    for title in shown:
        assert len(title.lines) <= LIMITS.lines
        assert max(map(len, title.lines)) <= LIMITS.line_chars
        assert title.end_s - title.start_s <= LIMITS.max_s
    starts = {word["start_s"] for word in said["words"]}
    ends = {word["end_s"] for word in said["words"]}
    assert all(title.start_s in starts for title in shown), "титр начинается со своего первого слова"
    for title, after in zip(shown, [*shown[1:], None], strict=True):
        kept = title.end_s in ends or (after is not None and title.end_s == pytest.approx(after.start_s - LIMITS.gap_s))
        assert kept, "и кончается последним, а если до следующего меньше зазора — раньше на зазор"


def test_two_lines_of_a_title_are_cut_at_the_word_nearest_the_middle() -> None:
    (title,) = titles(episode(line("Somebody broke the window from the outside last night.", 0.0)), LIMITS)
    assert title.lines == ("Somebody broke the window", "from the outside last night.")
    (title,) = titles(episode(line("The lamp was lit and the window was broken from outside.", 0.0)), LIMITS)
    assert title.lines == ("The lamp was lit and the", "window was broken from outside."), "поровну — длиннее низ"


def test_lines_of_a_title_break_on_the_end_of_a_sentence_then_on_a_comma() -> None:
    """Переносы — по той же лестнице, что деление на титры (владелец, 13.12.2026)."""
    (title,) = titles(episode(line("There was fog in London. Not the kind they write poems about.", 0.0)), LIMITS)
    assert title.lines == ("There was fog in London.", "Not the kind they write poems about.")
    (title,) = titles(episode(line("The first, at eight o'clock, was Arthur Hale.", 0.0)), LIMITS)
    assert title.lines == ("The first, at eight o'clock,", "was Arthur Hale."), "из запятых — у середины"


def test_sentence_ending_inside_a_line_of_two_splits_the_title() -> None:
    """Предложение в двухстрочном титре кончается только в конце строки, иначе — два титра; в одной строке — можно."""
    said = "The dead man's name was Jimmy Rook. Five people went up to see him that evening."
    (rook, five) = titles(episode(line(said, 0.0)), LIMITS)
    assert rook.lines == ("The dead man's name was Jimmy Rook.",)
    assert " ".join(five.lines) == "Five people went up to see him that evening."
    (title,) = titles(episode(line("Stand back! Nobody goes in.", 0.0)), LIMITS)
    assert title.lines == ("Stand back! Nobody goes in.",)


def test_line_long_in_time_is_cut_though_its_text_fits() -> None:
    """ФТ-3: предел показа делит и короткий текст, сказанный медленно."""
    shown = titles(episode(line("Slowly. Very slowly. He says it.", 0.0, word_s=1.5)), LIMITS)
    assert [title.lines for title in shown] == [("Slowly. Very slowly.",), ("He says it.",)]
    assert all(title.end_s - title.start_s <= LIMITS.max_s for title in shown)


def test_two_lines_in_a_row_are_two_titles_and_a_short_one_lasts_the_minimum_but_keeps_the_gap() -> None:
    """US-1.4, граничные случаи «короче минимума» и «зазор»."""
    first = line("No.", 1.0)
    roomy = line("Then who?", 3.0, role="KIRA")
    (no, who) = titles(episode(first, roomy), LIMITS)
    assert no.lines == ("No.",) and who.lines == ("Then who?",)
    assert no.end_s == pytest.approx(no.start_s + LIMITS.min_s), "короткий титр держится до минимума"

    close = line("Then who?", 1.5, role="KIRA")
    (no, who) = titles(episode(first, close), LIMITS)
    assert no.end_s == pytest.approx(who.start_s - LIMITS.gap_s), "но не ближе зазора к следующему"

    touching = line("Then who?", first["end_s"] + 0.01, role="KIRA")
    (no, _) = titles(episode(first, touching), LIMITS)
    assert no.end_s == pytest.approx(touching["start_s"] - LIMITS.gap_s), "конец сдвигается назад до зазора"


def test_remarks_are_not_in_the_subtitles() -> None:
    """ФТ-7: только речь."""
    remark = {"kind": "remark", "text": "A door slams.", "start_s": 0.0, "end_s": 1.0}
    shown = titles(episode(remark, line("Who is there?", 1.0)), LIMITS)
    assert text(shown) == "Who is there?"


def test_word_longer_than_a_line_is_refused_with_its_line() -> None:
    word = "x" * (LIMITS.line_chars + 1)
    with pytest.raises(DetectiveError, match=rf"реплика LAZAR на 0:01\.0 «{word}»: слово не помещается"):
        titles(episode(line(f"Look: {word}", 1.0)), LIMITS)


def test_offset_moves_the_titles_to_the_start_of_the_film() -> None:
    (title,) = titles(episode(line("Here.", 5.0)), LIMITS, offset_s=2.0)
    assert title.start_s == pytest.approx(3.0)


def test_subrip_is_plain_numbered_text() -> None:
    """ФТ-1: формат SubRip, UTF-8, без оформления."""
    shown = [Title(("It’s Hale —", "isn’t it?"), 3723.4567, 3725.0), Title(("No.",), 3726.0, 3727.25)]
    assert subrip(shown).decode("utf-8") == (
        "1\n01:02:03,457 --> 01:02:05,000\nIt’s Hale —\nisn’t it?\n\n2\n01:02:06,000 --> 01:02:07,250\nNo.\n"
    )
    assert not re.search(r"<[a-z/]", subrip(shown).decode())


def test_limits_without_room_are_refused() -> None:
    with pytest.raises(ValueError, match="пустой промежуток"):
        SubtitleConfig(line_chars=42, lines=2, min_s=7, max_s=7, gap_s=0.083)
