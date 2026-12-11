"""Когда звучат слова (US-4.1): метки сервиса — в собранный звук."""

from __future__ import annotations

from itertools import pairwise

import numpy as np
import pytest

from detective.config import CutConfig
from detective.voicing.cast import Narration
from detective.voicing.fragments import Fragment
from detective.voicing.script import Line
from detective.voicing.timing import Mark, SpokenLine, Stretch, Timing, in_order
from fakes import quiet, tone

RATE = 1000
CUT = CutConfig(before_s=0.25, after_s=0.15, scan_s=1.0, window_s=0.02, min_s=0.06, quiet_db=-50, word_s=0.1)
NARRATION = Narration(direction="low", tempo=0.5, sentence_s=0.5, paragraph_s=1.0, turn_s=0.5)


def sound(*parts: tuple[str, float]) -> np.ndarray[tuple[int], np.dtype[np.float32]]:
    """Тон и тишина с частотой RATE."""
    made = [(tone if kind == "tone" else quiet)(seconds) for kind, seconds in parts]
    return np.concatenate(
        [piece[:: 44100 // RATE][: round(seconds * RATE)] for piece, (_, seconds) in zip(made, parts, strict=True)]
    )


def times(text: str, *words: float) -> tuple[float, ...]:
    """Время знаков: слово номер k начинается в words[k], его знаки — через 0,01 с."""
    out: list[float] = []
    word = -1
    for index, char in enumerate(text):
        if char != " " and (index == 0 or text[index - 1] == " "):
            word += 1
            at = words[word]
        else:
            at = out[-1] + 0.01
        out.append(at)
    return tuple(out)


def spans(line: SpokenLine) -> list[tuple[str, float, float]]:
    return [(w.text, round(w.start_s, 2), round(w.end_s, 2)) for w in line.words]


def dialogue(*texts: str) -> Fragment:
    return Fragment(1, 1, tuple(Line("ANN", text, i, at=i) for i, text in enumerate(texts)), None)


def test_word_at_a_silence_takes_its_edge_from_the_sound_not_from_the_marks() -> None:
    """Метки опоздали на 0,1 с внутрь речи; звук — с 0,2 до 0,8 и с 1,2 до 1,6."""
    pcm = sound(("quiet", 0.2), ("tone", 0.6), ("quiet", 0.4), ("tone", 0.4))
    timing = Timing(pcm, RATE, CUT, [Mark(0, 0, 0), Mark(1, 0, 1000)], len(pcm))

    first, second = timing.lines(
        dialogue("one two", "three"),
        0,
        (times("one two", 0.3, 0.5), times("three", 1.3)),
        [Stretch(0, len(pcm), 0, len(pcm))],
        (0, len(pcm)),
        0,
    )

    assert spans(first) == [("one", 0.2, 0.33), ("two", 0.5, 0.8)]
    assert spans(second) == [("three", 1.2, 1.6)]
    assert (round(first.start_s, 2), round(first.end_s, 2)) == (0.2, 0.8)


def test_tempo_pause_and_trimmed_start_move_the_words() -> None:
    """Вторая половина записи легла на ленту с отсчёта 1500 и вдвое медленнее; с начала ленты срезано 100."""
    pcm = sound(("tone", 0.8), ("quiet", 0.2), ("tone", 0.6))
    timing = Timing(pcm, RATE, CUT, [Mark(0, 0, 0), Mark(1, 0, 900)], len(pcm))

    stretches = [Stretch(0, 900, 0, 900), Stretch(900, 1600, 1500, 1400)]
    lines = timing.lines(dialogue("one", "two"), 0, (times("one", 0.0), times("two", 1.1)), stretches, (0, 2900), 100)

    assert spans(lines[0]) == [("one", -0.1, 0.7)]
    assert spans(lines[1]) == [("two", 1.6, 2.8)]


def test_word_ending_on_the_cut_stays_before_the_pause() -> None:
    pcm = sound(("tone", 1.0), ("tone", 1.0))
    timing = Timing(pcm, RATE, CUT, [Mark(0, 0, 0), Mark(1, 0, 1000)], len(pcm))
    stretches = [Stretch(0, 1000, 0, 1000), Stretch(1000, 2000, 6000, 1000)]

    lines = timing.lines(dialogue("one", "two"), 0, (times("one", 0.0), times("two", 1.0)), stretches, (0, 7000), 0)

    assert spans(lines[0]) == [("one", 0.0, 1.0)] and spans(lines[1]) == [("two", 6.0, 7.0)]


def test_direction_to_the_actor_is_not_a_word() -> None:
    fragment = Fragment(1, 1, (Line("ANN", "one two", 1, at=1),), NARRATION)
    pcm = sound(("tone", 1.0))
    timing = Timing(pcm, RATE, CUT, [Mark(0, 0, 0)], len(pcm))

    (line,) = timing.lines(
        fragment, 0, (times("[low] one two", 0.0, 0.1, 0.5),), [Stretch(0, 1000, 0, 1000)], (0, 1000), 0
    )

    assert [w.text for w in line.words] == ["one", "two"] and line.narration


def test_signs_stay_with_their_word() -> None:
    pcm = sound(("tone", 1.0))
    timing = Timing(pcm, RATE, CUT, [Mark(0, 0, 0)], len(pcm))
    text = "…Mine, I — think."

    (line,) = timing.lines(
        dialogue(text), 0, (times(text, 0.0, 0.3, 0.5, 0.6),), [Stretch(0, 1000, 0, 1000)], (0, 1000), 0
    )

    assert [w.text for w in line.words] == ["…Mine,", "I —", "think."]


def test_words_never_go_backwards_when_the_marks_do() -> None:
    """Границы сервиса неточны: первое слово после тишины оказалось по меткам до неё."""
    pcm = sound(("tone", 0.8), ("quiet", 0.4), ("tone", 0.8))
    timing = Timing(pcm, RATE, CUT, [Mark(0, 0, 0), Mark(1, 0, 1000)], len(pcm))

    lines = timing.lines(
        dialogue("one", "two three"),
        0,
        (times("one", 0.0), times("two three", 0.7, 1.5)),
        [Stretch(0, 2000, 0, 2000)],
        (0, 2000),
        0,
    )

    assert spans(lines[1])[0][1] == pytest.approx(1.2, abs=0.02)
    starts = [w.start_s for line in lines for w in line.words]
    assert starts == sorted(starts)


def test_marks_out_of_order_are_dropped() -> None:
    marks = [Mark(1, 0, 50), Mark(0, 0, 0), Mark(0, 5, 70), Mark(2, 0, 100)]
    assert in_order(marks, 100) == [Mark(0, 0, 0), Mark(0, 5, 70)]


def lasting(line: SpokenLine) -> list[tuple[str, float, float]]:
    assert all(w.end_s - w.start_s > 0.02 for w in line.words), spans(line)
    assert all(a.end_s <= b.start_s + 0.001 for a, b in pairwise(line.words)), spans(line)
    return spans(line)


def test_word_marked_after_its_sound_shares_the_time_with_the_word_before() -> None:
    """Серия 11.12.2026, «…in front of him.»: по меткам последнее слово целиком за концом звука."""
    pcm = sound(("tone", 1.0), ("quiet", 0.5), ("tone", 0.5))
    timing = Timing(pcm, RATE, CUT, [Mark(0, 0, 0), Mark(1, 0, 1250)], len(pcm))

    line, _ = timing.lines(
        dialogue("front of him.", "Next"),
        0,
        (times("front of him.", 0.0, 0.5, 1.2), times("Next", 1.5)),
        [Stretch(0, 2000, 0, 2000)],
        (0, 2000),
        0,
    )

    assert lasting(line) == [("front", 0.0, 0.05), ("of", 0.5, 0.67), ("him.", 0.67, 1.0)]


def test_words_marked_before_their_sound_share_the_time_up_to_the_next_word() -> None:
    """Серия 11.12.2026, «At midnight…»: по меткам первые слова фразы — ещё в паузе до неё."""
    pcm = sound(("tone", 0.5), ("quiet", 0.5), ("tone", 1.0))
    timing = Timing(pcm, RATE, CUT, [Mark(0, 0, 0), Mark(1, 0, 750)], len(pcm))

    _, line = timing.lines(
        dialogue("one", "At the top now"),
        0,
        (times("one", 0.0), times("At the top now", 0.6, 0.7, 1.5, 1.7)),
        [Stretch(0, 2000, 0, 2000)],
        (0, 2000),
        0,
    )

    found = lasting(line)
    assert found[0][1] == pytest.approx(1.0, abs=0.02) and found[1][2] == found[2][1] == 1.5


def test_word_starting_on_the_cut_stays_after_the_pause() -> None:
    """Звук начинается с самого разреза, а по меткам слово кончилось раньше него."""
    pcm = sound(("tone", 2.0))
    timing = Timing(pcm, RATE, CUT, [Mark(0, 0, 0), Mark(1, 0, 1000)], len(pcm))
    stretches = [Stretch(0, 1000, 0, 1000), Stretch(1000, 2000, 6000, 1000)]

    _, line = timing.lines(
        dialogue("one", "At nine"), 0, (times("one", 0.0), times("At nine", 0.8, 1.6)), stretches, (0, 7000), 0
    )

    assert lasting(line)[0] == ("At", 6.0, 6.6)


def test_line_does_not_outlast_the_sound_of_the_tape() -> None:
    """Ревью Codex 11.12.2026: после темпа выдох в конце записи стал тише порога и с ленты срезан, а в записи слышен."""
    pcm = sound(("tone", 1.0))
    timing = Timing(pcm, RATE, CUT, [Mark(0, 0, 0)], len(pcm))

    (line,) = timing.lines(
        dialogue("one two."), 0, (times("one two.", 0.0, 0.5),), [Stretch(0, 1000, 0, 2000)], (100, 1600), 100
    )

    assert (line.start_s, line.end_s) == (0.0, 1.5)


def test_line_without_a_sign_at_its_end_does_not_take_the_time_of_the_next() -> None:
    """Ревью Codex 11.12.2026: тишины между репликами нет, и конец «Go» неизвестен — но не дальше следующей реплики."""
    pcm = sound(("tone", 2.1))
    timing = Timing(pcm, RATE, CUT, [Mark(0, 0, 0)], len(pcm))

    first, second = timing.lines(
        dialogue("Go", "Come along."),
        0,
        (times("Go", 0.0), times("Come along.", 0.6, 1.2)),
        [Stretch(0, 2100, 0, 2100)],
        (0, 2100),
        0,
    )

    assert spans(first) == [("Go", 0.0, 0.6)] and second.start_s == 0.6
