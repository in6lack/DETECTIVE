"""Проверка записи (ФТ-6): реплики, где сказано не то, что написано.

Сцена распознаётся целиком, и каждая реплика под подозрением — ещё раз отдельно: в длинной записи распознавание само
глотает короткие слова. В список идёт то, что не сошлось оба раза.
"""

from __future__ import annotations

from dataclasses import dataclass

from detective.config import CheckConfig
from detective.voicing.comparison import compare, words_of
from detective.voicing.montage import SceneSound
from detective.voicing.recognition import Listener
from detective.voicing.timing import SpokenLine


@dataclass(frozen=True)
class Mismatch:
    spoken: SpokenLine
    heard: str
    words: tuple[str, ...]  # слова сценария, которые не сошлись; нет — услышано лишнее


def verify(
    sound: SceneSound, rate: int, listener: Listener, config: CheckConfig, names: frozenset[str]
) -> list[Mismatch]:
    """names — имена дела: распознавание пишет их по-своему."""
    written = [words_of(spoken.line.text) for spoken in sound.lines]
    whole = compare([w for words in written for w in words], listener.words(sound.pcm), config, names)
    found = []
    offset = 0
    for index, (spoken, words) in enumerate(zip(sound.lines, written, strict=True)):
        mine = range(offset, offset + len(words))
        offset += len(words)
        wrong = {i - mine.start for i in whole.wrong if i in mine}
        extra = any(i in mine for i in whole.extra)
        if not wrong and not extra:
            continue
        left, right = clip(sound, index, rate, config.margin_s)
        heard = listener.words(sound.pcm[left:right])
        again = compare(words, heard, config, names)
        wrong &= again.wrong
        if wrong or (extra and again.extra):
            found.append(Mismatch(spoken, " ".join(heard), tuple(words[i] for i in sorted(wrong))))
    return found


def clip(sound: SceneSound, index: int, rate: int, margin_s: float) -> tuple[int, int]:
    """Где в звуке сцены реплика: с тишиной по краям, но без соседних реплик."""
    line = sound.lines[index]
    before = sound.lines[index - 1].end_s if index else 0.0
    after = sound.lines[index + 1].start_s if index + 1 < len(sound.lines) else len(sound.pcm) / rate
    left = max(line.start_s - margin_s, min(before, line.start_s))
    right = min(line.end_s + margin_s, max(after, line.end_s))
    return round(left * rate), round(right * rate)
