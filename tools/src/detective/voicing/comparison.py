"""Сверка сказанного с написанным. Копия из проекта MARKETING (`conveyor/smm/takes.py`), подогнана под канал.

Распознавание сопоставляется со словами текста по частям слов: «o'clock» оно пишет и одним словом, и двумя. Слово
текста бывает услышано; услышано близко — имя, которого распознавание не знает; услышано иначе; пропущено.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import StrEnum

from detective.config import CheckConfig
from detective.voicing import numerals

TOKEN = re.compile(r"[^\W_]+(?:[-'’][^\W_]+)*")  # буквы и цифры, через дефис и апостроф — одно слово
APOSTROPHE, TYPED_APOSTROPHE = "'", "’"  # распознавание пишет апостроф любым из двух
PART_SPLIT = re.compile(r"[-']")
THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")  # «1,000»
CONTINUES = re.compile(r",\d{3}\b")  # «1» и «,000» — одно число, отданное двумя словами
POUNDS = "£"  # фунты пишутся словом и знаком, а бывают только знаком: «a hundred and fifty» — «£150»
POUND_WORDS = frozenset({"pound", "pounds"})
NAME = re.compile(r"(?<=[\w,;:] )[\"'“‘]?([A-Z]\w+)")  # с прописной посреди фразы


class Heard(StrEnum):
    SAID = "said"
    NEAR = "near"  # имя, похожее по буквам в пределах допуска; засчитывается услышанным
    OTHER = "other"  # на его месте распознано другое
    MISSED = "missed"  # на его месте не распознано ничего


@dataclass(frozen=True)
class Comparison:
    words: list[Heard]  # как услышано каждое слово текста
    extra: frozenset[int]  # слова текста, рядом с которыми услышано лишнее

    @property
    def wrong(self) -> frozenset[int]:
        return frozenset(i for i, heard in enumerate(self.words) if heard in (Heard.OTHER, Heard.MISSED))


type Parts = list[tuple[int, str]]  # части слов: номер слова и часть


def words_of(text: str) -> list[str]:
    return TOKEN.findall(text)


def parts(word: str) -> list[str]:
    """Части слова для сопоставления: нижний регистр, без знаков; знак фунта и слово «pounds» — одно и то же."""
    text = THOUSANDS.sub("", word.lower().replace(TYPED_APOSTROPHE, APOSTROPHE))
    pieces = [p for token in TOKEN.findall(text) for p in PART_SPLIT.split(token) if p]
    if POUNDS in text:
        pieces.append(POUNDS)
    return [POUNDS if p in POUND_WORDS else p for p in pieces]


def names_of(texts: Iterable[str]) -> frozenset[str]:
    """Имена: распознавание пишет их по-своему."""
    return frozenset(found.lower() for text in texts for found in NAME.findall(text))


def compare(script: list[str], heard: list[str], rules: CheckConfig, names: frozenset[str]) -> Comparison:
    """Слова текста против распознанных. Похожее по буквам прощается только именам: «unlocked» — не «locked»."""
    heard = [rules.spelling.get("".join(TOKEN.findall(word.lower())), word) for word in _glued(heard)]
    script_parts = [(i, p) for i, word in enumerate(script) for p in parts(word)]
    heard_parts = [(j, p) for j, word in enumerate(heard) for p in parts(word)]
    total = {i: len(parts(word)) for i, word in enumerate(script)}
    matcher = SequenceMatcher(None, [p for _, p in script_parts], [p for _, p in heard_parts], autojunk=False)
    said: dict[int, int] = {}  # слово текста → частей, услышанных так же
    other: set[int] = set()  # слова, на месте которых что-то услышано
    near: set[int] = set()
    extra: set[int] = set()
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        around = {script_parts[k][0] for k in (i1 - 1, i1) if 0 <= k < len(script_parts)}
        if tag == "equal":
            for i, _ in script_parts[i1:i2]:
                said[i] = said.get(i, 0) + 1
        elif tag == "insert":
            if any(p != POUNDS for _, p in heard_parts[j1:j2]):
                extra |= around
        elif tag == "replace":
            block, spoken = script_parts[i1:i2], heard_parts[j1:j2]
            pairs = number_pairs(block, spoken, total)
            for a, b, _, _ in pairs:  # число цифрами — то же число словами
                said.update({i: total[i] for i, _ in block[a:b]})
            # Между числами — остальное блока.
            bounds = [(0, 0), *((b, d) for _, b, _, d in pairs)]
            ends = [*((a, c) for a, _, c, _ in pairs), (len(block), len(spoken))]
            for (a, c), (b, d) in zip(bounds, ends, strict=True):
                rest, left = _merged(block[a:b], [p for _, p in spoken[c:d] if p != POUNDS], said)
                if not rest:
                    if left:
                        extra |= around | {i for i, _ in block}
                    continue
                alike = _near(rest, left, script, rules.min_name_similarity, names)
                owners = {i for i, _ in rest}
                near |= alike
                other |= owners if left else set()
                if len(left) > len(rest) and alike != owners:
                    extra |= owners
    words = []
    for i in range(len(script)):
        if total[i] and said.get(i, 0) == total[i]:
            words.append(Heard.SAID)
        elif i in near:
            words.append(Heard.NEAR)
        else:
            words.append(Heard.OTHER if i in other or said.get(i) else Heard.MISSED)
    return Comparison(words, frozenset(extra))


def _glued(heard: list[str]) -> list[str]:
    out: list[str] = []
    for word in (w.strip() for w in heard):
        if out and out[-1][-1:].isdigit() and CONTINUES.match(word):
            out[-1] += word
        else:
            out.append(word)
    return out


def number_pairs(script_parts: Parts, heard_parts: Parts, sizes: dict[int, int]) -> list[tuple[int, int, int, int]]:
    """Числа блока: распознанному цифрами — первое после прежнего число текста того же значения из слов целиком
    (sizes — частей в слове): «40» на месте «forty-seven» — не то число. Отрезки частей [a, b) текста и [c, d)
    распознанного."""
    pairs = []
    after = 0
    for c, (_, part) in enumerate(heard_parts):
        number = numerals.digits(part)
        if number is None:
            continue
        found = next(
            ((a, b) for a in range(after, len(script_parts)) for b in range(a + 1, len(script_parts) + 1)
             if _whole(script_parts[a:b], sizes) and numerals.value([p for _, p in script_parts[a:b]]) == number),
            None,
        )  # fmt: skip
        if found is not None:
            pairs.append((*found, c, c + 1))
            after = found[1]
    return pairs


def _whole(span: Parts, sizes: dict[int, int]) -> bool:
    """Отрезок частей покрывает каждое своё слово целиком."""
    counts: dict[int, int] = {}
    for i, _ in span:
        counts[i] = counts.get(i, 0) + 1
    return all(count == sizes[i] for i, count in counts.items())


def _merged(block: Parts, heard: list[str], said: dict[int, int]) -> tuple[Parts, list[str]]:
    """Слова, которые распознавание склеило или разделило: «racecourse» — «race course». Сверяются с обоих краёв
    отрезка; вернуть то, что осталось между ними."""
    s, h = list(block), list(heard)

    def take(script: Parts) -> None:
        for i, _ in script:
            said[i] = said.get(i, 0) + 1

    while s and h:  # с начала отрезка
        if len(s) > 1 and s[0][1] + s[1][1] == h[0]:
            take(s[:2])
            s, h = s[2:], h[1:]
        elif len(h) > 1 and h[0] + h[1] == s[0][1]:
            take(s[:1])
            s, h = s[1:], h[2:]
        else:
            break
    while s and h:  # с конца
        if len(s) > 1 and s[-2][1] + s[-1][1] == h[-1]:
            take(s[-2:])
            s, h = s[:-2], h[:-1]
        elif len(h) > 1 and h[-2] + h[-1] == s[-1][1]:
            take(s[-1:])
            s, h = s[:-1], h[:-2]
        else:
            break
    return s, h


def _near(block: Parts, heard: list[str], script: list[str], tolerance: float, names: frozenset[str]) -> set[int]:
    """Имена отрезка, услышанные близко. Распознанное делится между словами по порядку."""
    owners = sorted({i for i, _ in block})
    found = set()
    for k, i in enumerate(owners):
        share = heard[k * len(heard) // len(owners) : (k + 1) * len(heard) // len(owners)]
        written = parts(script[i])
        if written[0] in names and _alike("".join(written), "".join(share), tolerance):
            found.add(i)
    return found


def _alike(written: str, heard: str, tolerance: float) -> bool:
    return bool(heard) and SequenceMatcher(None, written, heard, autojunk=False).ratio() >= tolerance
