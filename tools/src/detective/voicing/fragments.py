"""Деление сцены на отрывки: отрывок записывается одним вызовом и переозвучивается целиком (ФТ-2).

Ремарка прерывает разговор, и реплики между ремарками — заход. В заходе диалог — один отрывок, а рассказ за кадром —
другой, хотя реплики их чередуются: рассказ читается в своей манере, и в диалог она перетекать не должна. Отрывок
длиннее предела сервиса делится между репликами, реплика длиннее предела — между абзацами.
"""

from __future__ import annotations

from dataclasses import dataclass

from detective.errors import DetectiveError
from detective.voicing.cast import Cast, Narration
from detective.voicing.script import Line, Scene


@dataclass(frozen=True)
class Fragment:
    scene: int
    number: int  # в сцене, с единицы
    lines: tuple[Line, ...]
    narration: Narration | None  # None — диалог


@dataclass(frozen=True)
class Run:
    """Заход: реплики от ремарки до ремарки в порядке сценария и отрывки, которыми они записаны."""

    remarks: tuple[str, ...]  # ремарки перед заходом
    lines: tuple[Line, ...]
    fragments: tuple[Fragment, ...]


def runs(scene: Scene, cast: Cast, max_chars: int) -> list[Run]:
    out: list[Run] = []
    number = 0
    for lines in _between_remarks(scene.lines):
        pieces: list[tuple[list[Line], Narration | None]] = []
        for told in (False, True):
            chosen = [line for line in lines if (cast.narration(line) is not None) is told]
            pieces += [(piece, cast.narration(piece[0])) for piece in _split(chosen, cast, max_chars)]
        pieces.sort(key=lambda piece: piece[0][0].at)
        fragments = []
        for piece, narration in pieces:
            number += 1
            fragments.append(Fragment(scene.number, number, tuple(piece), narration))
        out.append(Run(lines[0].remarks, tuple(lines), tuple(fragments)))
    return out


def _between_remarks(lines: list[Line]) -> list[list[Line]]:
    out: list[list[Line]] = []
    for line in lines:
        if line.remarks or not out:
            out.append([])
        out[-1].append(line)
    return out


def _split(lines: list[Line], cast: Cast, max_chars: int) -> list[list[Line]]:
    def size(part: list[Line]) -> int:
        return sum(len(cast.turn(line).text) for line in part)

    cues: list[list[Line]] = []
    for line in lines:
        if size([line]) > max_chars:
            raise DetectiveError(
                f"строка {line.at}: абзац в {size([line])} знаков длиннее предела сервиса {max_chars} — поделите его"
            )
        if cues and cues[-1][0].cue == line.cue:
            cues[-1].append(line)
        else:
            cues.append([line])
    pieces: list[list[Line]] = []
    for cue in cues:  # реплика целиком, а длинная — по абзацам
        pieces += [cue] if size(cue) <= max_chars else [[line] for line in cue]
    out: list[list[Line]] = []
    for piece in pieces:
        if out and size(out[-1]) + size(piece) <= max_chars:
            out[-1] += piece
        else:
            out.append(list(piece))
    return out
