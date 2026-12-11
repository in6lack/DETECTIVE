"""Сверка сказанного с написанным (US-3). Услышанное — так, как пишет Whisper medium в серии 11.12.2026."""

from __future__ import annotations

import pytest

from detective.config import CheckConfig
from detective.voicing import numerals
from detective.voicing.comparison import Comparison, Heard, compare, names_of, parts, words_of

RULES = CheckConfig(
    min_name_similarity=0.75,
    spelling={"whiskey": "whisky", "alright": "all right", "altogether": "all together"},
    margin_s=0.3,
)
NAMES = frozenset({"lydd", "vidak", "kira", "rook"})


def check(script: str, heard: str) -> Comparison:
    return compare(words_of(script), heard.split(), RULES, NAMES)


def value(text: str) -> int | None:
    return numerals.value([p for word in text.split() for p in parts(word)])


@pytest.mark.parametrize(
    ("script", "heard"),
    [
        ("At ten o'clock, somebody screamed.", "At ten o 'clock somebody screamed."),
        ("He’d kept it.", "He'd kept it."),
        ("a deposit, three hundred pounds. And the bottle.", "a deposit, £300, and the bottle."),
        ("The Copper, a hundred and fifty. The Veil, two hundred.", "The Copper, £150, the veil, £200."),
        ("And Dahlia, one thousand.", "and Dahlia, £1 ,000"),
        ("James Rook, aged fifty-eight. Head wound.", "James Rook, aged 58. Head wound."),
        ("One: the body. Two: broken glass.", "1. The body. 2. Broken glass."),
        ("twenty-five years in the police", "25 years in the police"),
        ("muscle at the racecourse, and more", "muscle at the race course and more"),
        ("We searched the house all together.", "We searched the house altogether."),
        ("All right! I went up!", "Alright, I went up."),
        ("The second was Percival Lydd.", "The second was Percival Lidd."),
        ("Kira carried the camera.", "Keira carried the camera."),
        ("You didn't keep whisky, dear.", "You didn't keep whiskey, dear."),
        ("…Mine.", "Mine."),
    ],
)
def test_said_as_written_is_not_a_mismatch(script: str, heard: str) -> None:
    found = check(script, heard)
    assert found.wrong == frozenset() and found.extra == frozenset()


@pytest.mark.parametrize(
    ("script", "heard", "wrong"),
    [
        ("your own money is the first thing", "your own is the first thing", ["money"]),
        ("Nobody wanted to call the police", "Nobody wanted", ["to", "call", "the", "police"]),
        ("He was alive.", "He was dead.", ["alive"]),
        ("aged fifty-eight", "aged 40", ["fifty-eight"]),
        ("aged fifty-eight", "aged 8", ["fifty-eight"]),
        ("Oh.", "", ["Oh"]),
        ("he'd brought a bottle", "he brought a bottle", ["he'd"]),
        ("The window was locked.", "The window was unlocked.", ["locked"]),
        ("He was listening.", "He was listened.", ["listening"]),
        ("He was at the door.", "He was at the doors.", ["door"]),
    ],
)
def test_lost_or_changed_words_are_named(script: str, heard: str, wrong: list[str]) -> None:
    """US-3.2."""
    words = words_of(script)
    assert [words[i] for i in sorted(check(script, heard).wrong)] == wrong


@pytest.mark.parametrize(
    ("script", "heard"),
    [
        ("He was alive.", "He was very much alive."),
        ("He was alive.", "He was alive. Thank you for watching."),
        ("three hundred pounds", "three hundred pounds sterling silver"),
        ("aged fifty-eight then", "aged 58 or so then"),
    ],
)
def test_words_beyond_the_script_are_noticed(script: str, heard: str) -> None:
    found = check(script, heard)
    assert found.wrong == frozenset() and found.extra


def test_pound_sign_alone_is_not_an_extra_word() -> None:
    assert check("It costs a hundred and fifty now", "It costs £150 now").extra == frozenset()


def test_a_name_is_heard_nearly_and_a_different_word_is_not() -> None:
    assert check("Mr Vidak left", "Mr Vedak left").words[1] is Heard.NEAR
    assert check("Mr Vidak left", "Mr Rook left").words[1] is Heard.OTHER


def test_nothing_written_matches_nothing_heard() -> None:
    assert check("", "").words == []
    assert check("", "something").words == []


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("seven", 7),
        ("twenty-four", 24),
        ("a hundred", 100),
        ("one hundred and five", 105),
        ("two hundred and fifty thousand", 250_000),
        ("three million two hundred thousand", 3_200_000),
        ("nineteen hundred", 1900),
        ("eighteen forty-seven", 1847),
        ("nineteen oh five", 1905),
        ("third", 3),
        ("twelfth", 12),
        ("twenty-first", 21),
        ("nineteen twenties", 1920),
        ("eighteen hundreds", 1800),
        ("zero", 0),
    ],
)
def test_numerals_have_their_values(text: str, number: int) -> None:
    assert value(text) == number


@pytest.mark.parametrize(
    "text",
    ["the", "a", "and", "one hundred and", "first twenty", "thousand thousand", "nineteen oh", "five forty-seven"],
)
def test_words_that_are_not_one_number_have_no_value(text: str) -> None:
    assert value(text) is None


@pytest.mark.parametrize(("part", "number"), [("1847", 1847), ("21st", 21), ("3rd", 3), ("1990s", 1990), ("x1", None)])
def test_digits_have_their_values(part: str, number: int | None) -> None:
    assert numerals.digits(part) == number


def test_names_are_the_words_capitalised_inside_a_phrase() -> None:
    """Ревью Codex 11.12.2026: похожесть прощается только именам, иначе «unlocked» сходит за «locked»."""
    texts = [
        "Lydd was downstairs. Locked doors.",
        "I asked Mr Lydd and Kira's friend, I'm sure.",
        '"Nobody," said Mrs Dove.',
    ]
    assert names_of(texts) == {"mr", "lydd", "kira", "mrs", "dove"}
