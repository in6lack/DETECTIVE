"""Русские субтитры: сверка русского текста с озвученным и время русских слов по английским
(`docs/ARCHIVE/TZ-subtitles-ru.md`, US-1, ФТ-2–ФТ-4)."""

from __future__ import annotations

from itertools import pairwise
from typing import Any

import pytest

from detective.config import SubtitleConfig
from detective.errors import DetectiveError
from detective.graphics.episode import Episode, LineEvent, Word
from detective.graphics.subtitles import titles
from detective.graphics.translation import align, timed, translate
from detective.voicing.script import RUSSIAN, parse

LIMITS = SubtitleConfig(line_chars=42, lines=2, min_s=0.833, max_s=7, gap_s=0.083)
WORD_S, SPACE_S = 0.3, 0.05

ENGLISH = """## 1. One

**ANN.** I came at nine. The door was open.

Nobody answered.

**BEN (aloud).** Then who?

*A pause.*

**ANN.** Nobody.

## 2. Two

**BEN.** Done.
"""

RUSSIAN_TEXT = """## 1. Один

**ЭНН.** Я пришёл в девять. Дверь была открыта настежь, «как всегда».

Никто не ответил.

**БЕН (вслух).** Тогда кто?

*Пауза.*

**ЭНН.** Никто.

## 2. Два

**БЕН.** Всё.
"""


def heard(text: str, start_s: float, gap_after: dict[int, float] | None = None) -> tuple[Word, ...]:
    """Английские слова одно за другим; gap_after — пауза после слова с этим номером."""
    words, at = [], start_s
    for i, word in enumerate(text.split()):
        words.append(Word(text=word, start_s=round(at, 3), end_s=round(at + WORD_S, 3)))
        at += WORD_S + SPACE_S + (gap_after or {}).get(i, 0.0)
    return tuple(words)


def event(role: str, text: str, start_s: float, gap_after: dict[int, float] | None = None) -> dict[str, Any]:
    words = heard(text, start_s, gap_after)
    return {
        "kind": "line",
        "role": role,
        "text": text,
        "start_s": start_s,
        "end_s": words[-1].end_s,
        "words": [word.model_dump() for word in words],
    }


def episode() -> Episode:
    """Время английского сценария ENGLISH: реплики подряд, с ремаркой, как в timeline.json."""
    first = [
        event("ANN", "I came at nine. The door was open.", 0.0, {3: 1.0}),
        event("ANN", "Nobody answered.", 5.0),
        event("BEN", "Then who?", 7.0),
        {"kind": "remark", "text": "A pause.", "start_s": 8.0, "end_s": 9.0},
        event("ANN", "Nobody.", 9.0),
    ]
    scenes = [
        {"number": 1, "title": "One", "start_s": 0.0, "end_s": 10.0, "events": first},
        {"number": 2, "title": "Two", "start_s": 10.0, "end_s": 12.0, "events": [event("BEN", "Done.", 10.5)]},
    ]
    return Episode.model_validate({"duration_s": 12.0, "scenes": scenes})


def line(text: str, start_s: float = 0.0, gap_after: dict[int, float] | None = None) -> LineEvent:
    return LineEvent.model_validate(event("ANN", text, start_s, gap_after))


def english() -> list[Any]:
    return parse(ENGLISH, "SCRIPT-EN.md")


def russian(text: str = RUSSIAN_TEXT) -> list[Any]:
    return parse(text, "SCRIPT-RU.md", RUSSIAN)


def test_russian_paragraphs_take_the_time_of_their_english_ones() -> None:
    """US-1.1, КУ-1: каждый русский абзац — за время своего английского, текстом русского сценария."""
    translated = translate(episode(), english(), russian(), "SCRIPT-RU.md")
    told = [e for s in episode().scenes for e in s.events if isinstance(e, LineEvent)]
    said = [e for s in translated.scenes for e in s.events]
    assert [e.text for e in said] == [x.text for s in russian() for x in s.lines]
    for theirs, ours in zip(told, said, strict=True):
        assert isinstance(ours, LineEvent)
        assert ours.words[0].start_s == theirs.words[0].start_s, "не раньше первого английского слова"
        assert ours.words[-1].end_s == pytest.approx(theirs.words[-1].end_s), "и до последнего"
        assert ours.role in {"ЭНН", "БЕН"}, "в отказах — русский говорящий"

    shown = titles(translated, LIMITS)
    assert " ".join(" ".join(t.lines) for t in shown) == " ".join(e.text for e in said)
    assert shown[0].start_s == told[0].words[0].start_s


def test_equal_sentences_keep_each_russian_sentence_in_its_english_one() -> None:
    """US-1.3: русское предложение — пока звучит своё английское, даже если по доле знаков ушло бы в соседнее."""
    english_line = line("I came at nine. The door was open.", gap_after={3: 1.0})
    words = timed(english_line, "Я. Дверь была открыта настежь, как всегда бывало.")
    nine, the = english_line.words[3], english_line.words[4]
    assert words[0].end_s <= nine.end_s, "первое предложение кончается с «nine.»"
    assert all(word.start_s >= the.start_s for word in words[1:]), "второе — не раньше «The»"


def test_other_sentences_spread_the_paragraph_by_its_text() -> None:
    """US-1.3: при разном числе предложений — по доле текста, от первого английского слова до последнего."""
    english_line = line("I came at nine. The door was open.")
    words = timed(english_line, "Я пришёл в девять, дверь была открыта.")
    assert words[0].start_s == english_line.words[0].start_s
    assert words[-1].end_s == pytest.approx(english_line.words[-1].end_s)
    assert [w.start_s for w in words] == sorted(w.start_s for w in words)
    assert all(a.end_s <= b.start_s + 1e-9 for a, b in pairwise(words)), "слова идут друг за другом"


def test_no_russian_word_starts_in_an_english_pause_and_none_is_empty_of_time() -> None:
    """Граничный случай: пауза между английскими словами не достаётся середине русского; короткое слово в паузе
    получает время соседа, а не отрицательное."""
    english_line = line("Yes, no and maybe so", gap_after={0: 2.0, 2: 1.5})
    pauses = [(a.end_s, b.start_s) for a, b in pairwise(english_line.words)]
    long = "Да, конечно же, нет, и, может быть, совсем-совсем иначе, всё может быть, и так, и сяк"
    for word in timed(english_line, long):
        assert word.end_s >= word.start_s
        assert not any(a < word.start_s < b - 1e-9 for a, b in pauses), f"«{word.text}» начинается в паузе"


def test_long_russian_paragraph_is_cut_on_sentences_and_commas_with_russian_quotes_and_dashes() -> None:
    """US-1.4: русские кавычки и тире делят как английские знаки; строки не длиннее предела."""
    english_line = line(" ".join(["word"] * 40) + ".")
    text = (
        "Тысяча фунтов — это дом. За дом убивают чаще, чем из-за любви, и об этом знает «любой» в Лондоне, "
        "кто хоть раз брал в долг у Джимми Рука."
    )
    said = LineEvent(kind="line", role="ЛАЗАР", text=text, start_s=0.0, end_s=14.0, words=timed(english_line, text))
    scene = {"number": 1, "title": "Один", "start_s": 0.0, "end_s": 15.0, "events": [said.model_dump()]}
    shown = titles(Episode.model_validate({"duration_s": 15.0, "scenes": [scene]}), LIMITS)
    assert " ".join(" ".join(t.lines) for t in shown) == text
    assert shown[0].lines[-1].endswith("дом."), "первая граница — конец предложения"
    for title in shown:
        assert len(title.lines) <= LIMITS.lines
        assert max(map(len, title.lines)) <= LIMITS.line_chars


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        (
            "Никто не ответил.",
            "Никто не ответил.\n\nИ тишина.",
            r"сцена 1, SCRIPT-RU.md строка 7: «И тишина\.».+реплика",
        ),
        ("\nНикто не ответил.\n", "\n", r"сцена 1, SCRIPT-RU.md строка 6: «Тогда кто\?».+реплика 2"),
        ("**ЭНН.** Никто.", "**БЕН.** Никто.", r"БЕН — это BEN, а здесь говорит ANN"),
        ("**БЕН (вслух).** Тогда кто?", "**ЭНН (вслух).** Тогда кто?", r"ЭНН — это ANN, а здесь говорит BEN"),
        ("**БЕН (вслух).**", "**БЕН.**", r"«вслух»"),
        ("**БЕН.** Всё.", "**ЛИДД.** Всё.", r"BEN — это БЕН, а здесь ЛИДД"),
        ("**ЭНН.** Никто.\n", "**ЭНН.** Никто.\n\nИ ещё.\n", r"строка 13: «И ещё\.» — лишний абзац"),
        ("\n## 2. Два\n\n**БЕН.** Всё.\n", "", r"сцен 1, а в озвученном сценарии 2"),
    ],
)
def test_russian_text_that_does_not_match_the_voiced_is_refused_with_its_place(old: str, new: str, reason: str) -> None:
    """US-1.2, ФТ-2: абзац лишний или пропущен, реплика не с того места, говорящий не тот — отказ с местом."""
    assert old in RUSSIAN_TEXT
    with pytest.raises(DetectiveError, match=reason):
        align(english(), russian(RUSSIAN_TEXT.replace(old, new)), "SCRIPT-RU.md")


def test_missing_russian_paragraph_at_the_end_of_a_scene_is_named() -> None:
    text = RUSSIAN_TEXT.replace("*Пауза.*\n\n**ЭНН.** Никто.\n", "*Пауза.*\n")
    with pytest.raises(
        DetectiveError, match=r"сцена 1: в SCRIPT-RU.md нет абзаца «Nobody\.» \(SCRIPT-EN.md строка 11\)"
    ):
        align(english(), russian(text), "SCRIPT-RU.md")


def test_timeline_of_another_script_is_refused() -> None:
    other = ENGLISH.replace("Nobody answered.", "Nobody came.")
    with pytest.raises(DetectiveError, match="сначала voice"):
        translate(episode(), parse(other, "SCRIPT-EN.md"), russian(), "SCRIPT-RU.md")
