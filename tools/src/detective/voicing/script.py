"""Разбор сценария серии (`cases/<дело>/SCRIPT-EN.md`, ФТ-1).

Абзац `**РОЛЬ.** текст` начинает реплику; `(aloud)` после роли — рассказчик говорит в сцене, а не за кадром. Абзац
без роли продолжает реплику, *курсив* — ремарка, `## N. Название` — сцена. Всё до первой сцены — не сценарий. Прочее —
отказ с номером строки: непонятое место иначе прочёл бы вслух голос.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from detective.errors import DetectiveError

SCENE = re.compile(r"## (\d+)\. (\S.*)")
CUE = re.compile(r"\*\*([A-Z][A-Z ]*?)( \(aloud\))?\.\*\* (\S.*)", re.DOTALL)
REMARK = re.compile(r"\*([^*]+)\*")
MARKUP = re.compile(r"[*_#\[\]<>`|]")  # в реплике разметке не место: голос её прочёл бы
UNMARKED = re.compile(r"[A-Z]{2,}[A-Z ]*[.:]")  # «BEN. …», «SFX: …» — роль или ремарка без звёздочек
WORDS = re.compile(r"\w")
RULE = "---"


@dataclass(frozen=True)
class Line:
    """Абзац реплики: то, что роль говорит подряд."""

    role: str
    text: str
    cue: int  # номер реплики в сцене, с единицы: абзацы одной реплики — с одним номером
    remarks: tuple[str, ...] = ()  # ремарки перед абзацем
    at: int = 0  # строка файла
    aloud: bool = False  # рассказчик говорит в сцене


@dataclass
class Scene:
    number: int
    title: str
    lines: list[Line] = field(default_factory=list)
    tail: tuple[str, ...] = ()  # ремарки после последней реплики


def parse(text: str, name: str) -> list[Scene]:
    """Сцены сценария. name — чем назвать файл в отказе."""
    scenes: list[Scene] = []
    remarks: list[str] = []
    cue = 0
    aloud = False
    for at, block in paragraphs(text):
        where = f"{name}, строка {at}"
        if block.startswith("#"):
            found = SCENE.fullmatch(block)
            if found is None:
                if scenes:
                    raise DetectiveError(f"{where}: не заголовок сцены: {block[:60]}")
                continue
            number = int(found[1])
            if number != len(scenes) + 1:
                raise DetectiveError(f"{where}: сцена {number} идёт не по порядку")
            _close(scenes, remarks)
            scenes.append(Scene(number, found[2]))
            remarks, cue = [], 0
            continue
        if not scenes or block == RULE:
            continue
        scene = scenes[-1]
        if found := REMARK.fullmatch(block):
            remarks.append(_joined(found[1]))
            continue
        if found := CUE.fullmatch(block):
            cue += 1
            role, aloud, said = found[1], bool(found[2]), _joined(found[3])
        elif scene.lines and not remarks:
            role, said = scene.lines[-1].role, _joined(block)
        else:
            raise DetectiveError(f"{where}: непонятно, кто говорит: {block[:60]}")
        if not WORDS.search(said):
            raise DetectiveError(f"{where}: в реплике нет слов: {said[:60]}")
        if UNMARKED.match(said):
            raise DetectiveError(f"{where}: роль или ремарка без разметки: {said[:60]}")
        if MARKUP.search(said):
            raise DetectiveError(f"{where}: разметка внутри реплики: {said[:60]}")
        scene.lines.append(Line(role, said, cue, tuple(remarks), at, aloud))
        remarks = []
    _close(scenes, remarks)
    if not scenes:
        raise DetectiveError(f"{name}: нет ни одной сцены")
    for scene in scenes:
        if not scene.lines:
            raise DetectiveError(f"{name}: в сцене {scene.number} нет реплик")
    return scenes


def paragraphs(text: str) -> list[tuple[int, str]]:
    """Абзацы текста с номером первой строки."""
    out: list[tuple[int, str]] = []
    block: list[str] = []
    for at, line in enumerate([*text.splitlines(), ""], start=1):
        if line.strip():
            block.append(line.strip())
        elif block:
            out.append((at - len(block), "\n".join(block)))
            block = []
    return out


def _joined(text: str) -> str:
    return " ".join(text.split())


def _close(scenes: list[Scene], remarks: list[str]) -> None:
    if scenes:
        scenes[-1].tail = tuple(remarks)
