"""Английские числа словами и цифрами. Копия из проекта MARKETING (`conveyor/smm/numerals.py`), подогнана под канал.

В сценарии числа словами, а распознавание пишет их цифрами: «three hundred pounds» — «£300», «fifty-eight» — «58»,
«twenty-first» — «21st», «nineteen oh five» — «1905». Сверка сравнивает значения.
"""

from __future__ import annotations

import re

UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}  # fmt: skip
TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}  # fmt: skip
HUNDRED = "hundred"
SCALES = {"thousand": 10**3, "million": 10**6}
AND, A, OH = "and", "a", "oh"  # «a hundred and five», «nineteen oh five»
UNIT_ORDINALS = {
    "first": "one", "second": "two", "third": "three", "fifth": "five", "eighth": "eight", "ninth": "nine",
    "twelfth": "twelve",
}  # fmt: skip
CENTURY = 100
DIGIT_UNITS = range(1, 10)  # единицы при десятках: «forty-seven»
YEAR_HALF = range(10, 100)  # половины года парами: «eighteen | forty-seven»
DIGITS = re.compile(r"(\d+)(?:st|nd|rd|th|s)?")  # «1847», «21st», «1990s»


def _last_forms() -> dict[str, str]:
    """Последнее слово числа, которое значит то же, что количественное: порядковые («twenty-first» — «21st») и
    множественные («the nineteen twenties» — «1920s»)."""
    forms = dict(UNIT_ORDINALS)
    for word, value in UNITS.items():
        if word not in forms.values() and value:
            forms[f"{word}th"] = word
    for word in TENS:
        forms[f"{word[:-1]}ieth"] = word
        forms[f"{word[:-1]}ies"] = word
    for word in (HUNDRED, *SCALES):
        forms[f"{word}th"] = word
        forms[f"{word}s"] = word
    return forms


LAST = _last_forms()


def value(words: list[str]) -> int | None:
    """Значение числа, записанного словами-частями: «forty-seven» — две части; не число — None."""
    if not words:
        return None
    base = [*words[:-1], LAST.get(words[-1], words[-1])]
    cardinal = _cardinal(base)
    return cardinal if cardinal is not None else _year(base)


def digits(part: str) -> int | None:
    """Значение части, записанной цифрами; не цифры — None."""
    found = DIGITS.fullmatch(part)
    return int(found[1]) if found else None


def _below_hundred(words: list[str], i: int) -> tuple[int, int] | None:
    """Число меньше ста с места i: «seven», «fifteen», «forty-seven» — значение и место после него."""
    if i >= len(words):
        return None
    word = words[i]
    if word in UNITS:
        return UNITS[word], i + 1
    if word not in TENS:
        return None
    unit = UNITS.get(words[i + 1]) if i + 1 < len(words) else None
    if unit is not None and unit in DIGIT_UNITS:
        return TENS[word] + unit, i + 2
    return TENS[word], i + 1


def _group(words: list[str], i: int) -> tuple[int, int] | None:
    """Группа разряда с места i: «seven», «a hundred», «nineteen hundred and five»."""
    multiplied = {HUNDRED, *SCALES}
    if words[i] == A:
        head = (1, i + 1) if i + 1 < len(words) and words[i + 1] in multiplied else None
    elif words[i] in multiplied and i == 0:
        head = (1, i)  # «hundred» и «thousand» без множителя — только в начале числа
    else:
        head = _below_hundred(words, i)
    if head is None:
        return None
    found, j = head
    if j < len(words) and words[j] == HUNDRED:
        found, j = found * CENTURY, j + 1
        if j < len(words) and words[j] == AND:
            j += 1
            if _below_hundred(words, j) is None:
                return None
        rest = _below_hundred(words, j)
        if rest is not None:
            found, j = found + rest[0], rest[1]
    return found, j


def _cardinal(words: list[str]) -> int | None:
    """Количественное число целиком: «two hundred and fifty thousand» — 250000; не число — None."""
    total, i, last_scale = 0, 0, None
    while i < len(words):
        group = _group(words, i)
        if group is None:
            return None
        found, i = group
        if i < len(words) and words[i] in SCALES:
            scale = SCALES[words[i]]
            if last_scale is not None and scale >= last_scale:
                return None
            total, last_scale, i = total + found * scale, scale, i + 1
            if i < len(words) and words[i] == AND:
                i += 1
                if i == len(words):
                    return None
            continue
        return total + found if i == len(words) else None
    return total if words else None


def _year(words: list[str]) -> int | None:
    """Год парами: «eighteen forty-seven» — 1847, «nineteen oh five» — 1905."""
    first = _below_hundred(words, 0)
    if first is None or first[0] not in YEAR_HALF:
        return None
    century, i = first
    if i + 2 == len(words) and words[i] == OH:
        unit = UNITS.get(words[i + 1])
        return century * CENTURY + unit if unit is not None and unit in DIGIT_UNITS else None
    second = _below_hundred(words, i)
    if second is None or second[1] != len(words) or second[0] not in YEAR_HALF:
        return None
    return century * CENTURY + second[0]
