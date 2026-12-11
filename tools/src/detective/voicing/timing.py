"""Когда звучат абзацы и слова (ФТ-7): время слова из меток сервиса — в собранный звук, через темп и паузы."""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, replace
from itertools import groupby, pairwise

from detective.config import CutConfig
from detective.voicing.audio import Pcm, sounding
from detective.voicing.fragments import Fragment
from detective.voicing.script import Line

WORD = re.compile(r"\S*\w\S*(?:\s+[^\w\s]+(?!\S))*")  # слово со знаками при нём: «…Mine.», «door —»
SPOKEN = re.compile(r"\w(?:.*\w)?")  # сам звук слова, без знаков по краям


@dataclass(frozen=True)
class SpokenWord:
    """Слово сценария со знаками при нём; время — в секундах."""

    text: str
    start_s: float
    end_s: float


@dataclass(frozen=True)
class SpokenLine:
    """Абзац реплики в собранном звуке."""

    line: Line
    fragment: int  # номер отрывка в сцене
    narration: bool
    start_s: float
    end_s: float
    words: tuple[SpokenWord, ...]

    def later(self, seconds: float) -> SpokenLine:
        words = tuple(SpokenWord(w.text, w.start_s + seconds, w.end_s + seconds) for w in self.words)
        return replace(self, start_s=self.start_s + seconds, end_s=self.end_s + seconds, words=words)


@dataclass(frozen=True)
class Mark:
    """Тишина записи, с которой начинаются слова абзаца: номер абзаца в отрывке, знак его текста, отсчёт."""

    line: int
    char: int
    at: int


@dataclass(frozen=True)
class Stretch:
    """Кусок записи, легший на ленту: откуда взят и где лежит, в отсчётах."""

    start: int
    end: int
    to: int
    length: int

    def place(self, at: int) -> float:
        return self.to + (at - self.start) * self.length / (self.end - self.start)


@dataclass(frozen=True)
class _Found:
    """Слово в записи: между какими тишинами стоит, начало и конец в отсчётах."""

    line: int
    section: int
    text: str
    start: int
    end: int


class Timing:
    """Время слов одной записи."""

    def __init__(self, pcm: Pcm, rate: int, cut: CutConfig, marks: list[Mark], end: int) -> None:
        """marks — тишины записи, первая — её начало; end — где запись кончается."""
        self._rate = rate
        ordered = in_order(marks, end)
        self._starts = [(mark.line, mark.char) for mark in ordered]
        self._sounds: list[tuple[int, int]] = []  # где между тишинами слышен голос
        for left, right in pairwise([*(mark.at for mark in ordered), end]):
            first, last = sounding(pcm[left:right], rate, cut)
            self._sounds.append((left + first, left + last))

    def lines(
        self,
        fragment: Fragment,
        first: int,
        chars: tuple[tuple[float, ...], ...],
        stretches: list[Stretch],
        sound: tuple[int, int],
        trim: int,
    ) -> list[SpokenLine]:
        """Абзацы отрывка, начиная с first, для которых даны chars — начала знаков по меткам сервиса. stretches — как
        запись легла на ленту; sound — где лента звучит: темп делает тихий край записи неслышным; trim — сколько
        отсчётов срезано с начала ленты."""
        found: list[_Found] = []
        for index, times in enumerate(chars, start=first):
            found += self._words(index, fragment.lines[index], times)
        words: dict[int, list[SpokenWord]] = {}
        cuts = [stretch.start for stretch in stretches]
        for word in self._snapped(found):
            # Слово, которое кончается на самом разрезе, — перед ним: за разрезом — чужая пауза.
            head = max(0, bisect_right(cuts, word.start) - 1)
            tail = max(head, bisect_left(cuts, word.end) - 1)
            start, end = (
                min(max(at, sound[0]), sound[1]) - trim
                for at in (stretches[head].place(word.start), stretches[tail].place(word.end))
            )
            words.setdefault(word.line, []).append(SpokenWord(word.text, start / self._rate, end / self._rate))
        told = fragment.narration is not None
        return [
            SpokenLine(fragment.lines[i], fragment.number, told, said[0].start_s, said[-1].end_s, tuple(said))
            for i, said in words.items()
        ]

    def _words(self, index: int, line: Line, times: tuple[float, ...]) -> list[_Found]:
        silent = len(times) - len(line.text)  # ремарка актёру перед текстом не звучит
        out = []
        for match in WORD.finditer(line.text):
            sound = SPOKEN.search(match[0])
            assert sound is not None  # слов без букв и цифр WORD не находит
            head, tail = (silent + match.start() + at for at in sound.span())
            section = bisect_right(self._starts, (index, head)) - 1
            left, right = self._sounds[section]
            start = min(max(round(times[head] * self._rate), left), right)
            end = min(max(round(times[tail] * self._rate), start), right) if tail < len(times) else right
            out.append(_Found(index, section, match[0], start, end))
        return out

    def _snapped(self, found: list[_Found]) -> list[_Found]:
        """Метки сервиса неточны, а слова у тишины стоят точно: первое после неё начинается с первым звуком, последнее
        перед ней кончается с последним."""
        out: list[_Found] = []
        for section, group in groupby(found, key=lambda word: word.section):
            words = list(group)
            left, right = self._sounds[section]
            words[0] = replace(words[0], start=left)
            words[-1] = replace(words[-1], end=right)
            for k, (word, after) in enumerate(pairwise(words)):
                words[k] = replace(word, end=min(word.end, after.start))
            out += _spread(words, right)
        return out


def _spread(words: list[_Found], right: int) -> list[_Found]:
    """Слова между двумя тишинами; right — конец звука. Тем, кого метки сервиса увели за край звука, времени не
    досталось: слова с одним началом делят время до следующего слова по числу букв, а у конца звука — с прежним."""
    out = list(words)
    i = 0
    while i < len(out):
        j = i + 1
        while j < len(out) and out[j].start <= out[i].start:
            j += 1
        until = out[j].start if j < len(out) else right
        if j - i > 1 or out[i].end <= out[i].start:
            if until <= out[i].start and i:
                i -= 1
            at, share = float(out[i].start), (until - out[i].start) / sum(len(word.text) for word in out[i:j])
            for k in range(i, j):
                after = at + share * len(out[k].text)
                out[k] = replace(out[k], start=round(at), end=round(after))
                at = after
        i = j
    return out


def in_order(marks: list[Mark], end: int) -> list[Mark]:
    """Отметки по порядку текста; та, что в звуке не позже прежней или не раньше конца, отброшена."""
    out: list[Mark] = []
    for mark in sorted(marks, key=lambda mark: (mark.line, mark.char)):
        if mark.at < end and (not out or mark.at > out[-1].at):
            out.append(mark)
    return out
