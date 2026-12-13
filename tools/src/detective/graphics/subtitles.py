"""Английские субтитры серии (`docs/ARCHIVE/TZ-release.md`, US-1): реплики сценария по времени их слов, в титрах
SubRip."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations, pairwise

from detective.config import SubtitleConfig
from detective.errors import DetectiveError
from detective.graphics.episode import Episode, LineEvent, Word, stamp

CLOSING = "\"'”’»)"  # кавычки и скобки, которые закрывают фразу после её знака
SENTENCE = re.compile(rf"[.?!…][{CLOSING}]*$")  # слово кончает предложение
CLAUSE = re.compile(rf"[,;:—–][{CLOSING}]*$")  # слово кончает часть предложения
BOUNDARIES = (SENTENCE, CLAUSE)  # где делить реплику на титры и титр на строки — по порядку предпочтения
MS = 1000


@dataclass(frozen=True)
class Title:
    """Титр: строки текста и время показа от начала ролика."""

    lines: tuple[str, ...]
    start_s: float
    end_s: float


def titles(episode: Episode, config: SubtitleConfig, offset_s: float = 0.0) -> list[Title]:
    """Титры всех реплик серии по порядку; offset_s — с какой секунды серии начинается ролик. Ремарок и шумов
    в субтитрах нет (ФТ-7): только слова реплик."""
    parts = [
        (part, line)
        for scene in episode.scenes
        for line in scene.events
        if isinstance(line, LineEvent)
        for part in _parts(line, line.words, config)
    ]
    out: list[Title] = []
    for i, (words, line) in enumerate(parts):
        start = words[0].start_s
        following = parts[i + 1][0][0].start_s if i + 1 < len(parts) else None
        end = max(words[-1].end_s, start + config.min_s)  # короткий титр держится до минимума
        if following is not None:
            end = min(end, following - config.gap_s)  # но не заходит на следующий ближе зазора
        if end <= start:
            raise DetectiveError(f"{_who(line, words)}: следующий титр начинается раньше, чем этот можно показать")
        out.append(Title(_layout(words, config), start - offset_s, end - offset_s))
    return out


def subrip(shown: Sequence[Title]) -> bytes:
    """Файл SubRip, который принимает YouTube: обычный текст UTF-8 без оформления (ФТ-1)."""
    blocks = [
        f"{number}\n{_clock(title.start_s)} --> {_clock(title.end_s)}\n" + "\n".join(title.lines) + "\n"
        for number, title in enumerate(shown, 1)
    ]
    return "\n".join(blocks).encode()


# ---------------------------------------------------------------------------------------------------- внутреннее


def _parts(line: LineEvent, words: Sequence[Word], config: SubtitleConfig) -> list[Sequence[Word]]:
    """Части реплики, каждая — в один титр: по границам предложений, затем частей предложения, затем слов; из границ
    одного рода — ближайшая к середине по знакам (ФТ-3)."""
    if not words:
        raise DetectiveError(f"реплика {line.role} на {stamp(line.start_s)} — без слов, соберите серию заново (voice)")
    if _fits(words, config):
        return [words]
    if len(words) == 1:
        raise DetectiveError(f"{_who(line, words)}: слово не помещается в титр — {config.line_chars} знаков в строке")
    cut = _cut(words)
    return _parts(line, words[:cut], config) + _parts(line, words[cut:], config)


def _fits(words: Sequence[Word], config: SubtitleConfig) -> bool:
    return words[-1].end_s - words[0].start_s <= config.max_s and _lines(words, config) is not None


def _cut(words: Sequence[Word]) -> int:
    """Где делить: номер первого слова второй части."""
    texts = [word.text for word in words]
    middle = len(" ".join(texts)) / 2
    return min(range(1, len(texts)), key=lambda cut: (_rank(texts[cut - 1]), abs(_width(texts[:cut]) - middle)))


def _layout(words: Sequence[Word], config: SubtitleConfig) -> tuple[str, ...]:
    lines = _lines(words, config)
    assert lines is not None  # иначе часть не прошла бы _fits
    return lines


def _lines(words: Sequence[Word], config: SubtitleConfig) -> tuple[str, ...] | None:
    """Строки титра: как можно меньше строк; переносы — по той же лестнице, что деление на титры, а из равных — с самой
    короткой длинной строкой, то есть у середины. Из совсем равных — первое: верхняя строка короче, как принято
    в субтитрах. Предложение в титре из нескольких строк кончается только в конце строки (владелец, 13.12.2026).
    None — так не разложить: титр делится дальше."""
    texts = [word.text for word in words]
    ends = {i + 1 for i, text in enumerate(texts[:-1]) if SENTENCE.search(text)}  # где кончаются предложения
    for count in range(1, config.lines + 1):
        layouts = [
            (cuts, lines)
            for cuts in combinations(range(1, len(texts)), count - 1)
            if count == 1 or ends <= set(cuts)
            if max(map(len, lines := _split(texts, cuts))) <= config.line_chars
        ]
        if layouts:
            return min(layouts, key=lambda found: _score(texts, *found))[1]
    return None


def _split(texts: list[str], cuts: tuple[int, ...]) -> tuple[str, ...]:
    edges = (0, *cuts, len(texts))
    return tuple(" ".join(texts[a:b]) for a, b in pairwise(edges))


def _score(texts: list[str], cuts: tuple[int, ...], lines: tuple[str, ...]) -> tuple[int, int, int]:
    """Чем меньше, тем лучше: худший перенос, все переносы вместе, самая длинная строка."""
    ranks = [_rank(texts[cut - 1]) for cut in cuts] or [0]
    return max(ranks), sum(ranks), max(map(len, lines))


def _rank(text: str) -> int:
    """Род границы после слова: 0 — конец предложения, 1 — конец его части, 2 — просто между словами."""
    return next((rank for rank, kind in enumerate(BOUNDARIES) if kind.search(text)), len(BOUNDARIES))


def _width(texts: Sequence[str]) -> int:
    return len(" ".join(texts))


def _clock(seconds: float) -> str:
    """Время SubRip: 01:02:03,456."""
    ms = round(seconds * MS)
    return f"{ms // 3_600_000:02d}:{ms // 60_000 % 60:02d}:{ms // MS % 60:02d},{ms % MS:03d}"


def _who(line: LineEvent, words: Sequence[Word]) -> str:
    return f"реплика {line.role} на {stamp(line.start_s)} «{' '.join(word.text for word in words)}»"
