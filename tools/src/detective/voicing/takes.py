"""Дубли отрывков (ФТ-4): каждая оплаченная запись хранится, тот же текст теми же голосами второй раз не оплачивается.

Папка отрывка названа хешем того, что ушло в сервис: модель, голоса и тексты. В ней дубли `N.mp3` и `N.json` и файл
`chosen` с номером дубля, который идёт в серию.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from detective.errors import DetectiveError
from detective.voicing.service import Answer, Turn

KEY_CHARS = 16  # столько знаков хеша в имени папки
SEED_CHARS = 8  # сид — столько первых знаков хеша: 32 бита
CHOSEN = "chosen"


class Segment(BaseModel):
    """Где в записи звучит абзац."""

    dialogue_input_index: int
    start_time_seconds: float
    end_time_seconds: float


class Alignment(BaseModel):
    characters: list[str]
    character_start_times_seconds: list[float]


class Marks(BaseModel):
    voice_segments: list[Segment]
    alignment: Alignment | None = None


@dataclass(frozen=True)
class Take:
    number: int
    audio: Path
    starts: tuple[float, ...]  # начало каждого абзаца в секундах
    chars: tuple[tuple[float, ...], ...]  # начало каждого знака каждого абзаца


class Takes:
    def __init__(self, root: Path, model: str) -> None:
        self._root = root
        self._model = model

    def folder(self, turns: list[Turn]) -> Path:
        source = json.dumps([self._model, [[t.voice, t.text] for t in turns]], ensure_ascii=False)
        return self._root / hashlib.sha256(source.encode()).hexdigest()[:KEY_CHARS]

    def numbers(self, turns: list[Turn]) -> list[int]:
        """Номера дублей; дубль без записи о нём — оборванное сохранение."""
        return sorted(int(p.stem) for p in self.folder(turns).glob("*.json") if p.with_suffix(".mp3").is_file())

    def next_seed(self, turns: list[Turn]) -> int:
        """У каждого дубля свой сид: с прежним сервис повторил бы прежнюю запись."""
        source = f"{self.folder(turns).name}#{self._next(turns)}"
        return int(hashlib.sha256(source.encode()).hexdigest()[:SEED_CHARS], 16)

    def save(self, turns: list[Turn], answer: Answer, seed: int) -> int:
        """Сохранить дубль и выбрать его. Звук — первым: запись о дубле значит, что звук уже на диске."""
        number, folder = self._next(turns), self.folder(turns)
        folder.mkdir(parents=True, exist_ok=True)
        record = {
            "model": self._model, "turns": [[t.voice, t.text] for t in turns], "seed": seed,
            "charged": answer.charged, "at": datetime.now(UTC).isoformat(timespec="seconds"), "marks": answer.marks,
        }  # fmt: skip
        write(folder / f"{number}.mp3", answer.audio)
        write(folder / f"{number}.json", json.dumps(record, ensure_ascii=False).encode())
        self.choose(turns, number)
        return number

    def choose(self, turns: list[Turn], number: int) -> None:
        if number not in (known := self.numbers(turns)):
            raise DetectiveError(f"дубля {number} нет, есть: {', '.join(map(str, known)) or 'ни одного'}")
        write(self.folder(turns) / CHOSEN, str(number).encode())

    def chosen(self, turns: list[Turn]) -> Take | None:
        """Выбранный дубль; None — отрывок ещё не озвучен."""
        known = self.numbers(turns)
        if not known:
            return None
        file = self.folder(turns) / CHOSEN
        try:
            number = int(file.read_text())
        except (FileNotFoundError, ValueError):
            number = known[-1]
        if number not in known:
            number = known[-1]
        return self._load(turns, number)

    def _load(self, turns: list[Turn], number: int) -> Take:
        folder = self.folder(turns)
        record: dict[str, Any] = json.loads((folder / f"{number}.json").read_text(encoding="utf-8"))
        try:
            marks = Marks.model_validate(record["marks"])
        except (ValidationError, KeyError) as exc:
            raise DetectiveError(f"{folder / f'{number}.json'}: сервис не отдал границ реплик: {exc}") from exc
        starts: dict[int, float] = {}
        for s in marks.voice_segments:
            starts[s.dialogue_input_index] = min(
                s.start_time_seconds, starts.get(s.dialogue_input_index, s.start_time_seconds)
            )
        if sorted(starts) != list(range(len(turns))):
            raise DetectiveError(f"{folder / f'{number}.json'}: границы есть не у всех реплик — сделайте другой дубль")
        chars = _chars(turns, marks.alignment)
        if chars is None:
            raise DetectiveError(f"{folder / f'{number}.json'}: сервис не отдал время знаков — сделайте другой дубль")
        return Take(number, folder / f"{number}.mp3", tuple(starts[i] for i in range(len(turns))), chars)

    def _next(self, turns: list[Turn]) -> int:
        """Номер следующего дубля. Звук, оставшийся от оборванного сохранения, тоже занимает номер: он оплачен."""
        stems = (p.stem for p in self.folder(turns).glob("*.*") if p.suffix in (".mp3", ".json"))
        return max((int(stem) for stem in stems if stem.isdigit()), default=0) + 1


def _chars(turns: list[Turn], alignment: Alignment | None) -> tuple[tuple[float, ...], ...] | None:
    """Время знаков по абзацам: сервис отдаёт его одной строкой на весь разговор."""
    if alignment is None or "".join(alignment.characters) != "".join(t.text for t in turns):
        return None
    times = alignment.character_start_times_seconds
    if len(times) != len(alignment.characters) or any(len(c) != 1 for c in alignment.characters):
        return None
    out = []
    at = 0
    for turn in turns:
        out.append(tuple(times[at : at + len(turn.text)]))
        at += len(turn.text)
    return tuple(out)


def write(path: Path, data: bytes) -> None:
    """Запись целиком или никак: оборванный процесс не оставит половину файла."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
