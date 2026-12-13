"""Подставной сервис: каждый знак «звучит» CHAR_S секунды тоном своего голоса, ремарка в скобках не звучит; между
фразами — тишина SENTENCE_S, между абзацами — GAP_S."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

from detective.voicing.audio import Audio, Pcm
from detective.voicing.service import Answer, ServiceError, Turn
from detective.voicing.studio import Studio

REPO = Path(__file__).resolve().parents[2]
RATE = 44100
HEARING_RATE = 16000  # с такой частотой слушает распознавание
CHAR_S = 0.02
GAP_S = 0.3
SENTENCE_S = 0.2
DIRECTION = re.compile(r"\[[^\]]*\] ")
SENTENCE_END = ".?!"
LOUD = 0.3
PRICE = 0.44
ANN = "I am Ann and I speak for a while here."
BEN = "I am Ben and I answer her."
LAST = "And that is all there is."
PAUSES = {"Ten seconds. The clock.": 10.0}  # ремарки со своей паузой
NEXT = "Second scene begins right now."
SCRIPT = f"""## 1. First

**ANN.** {ANN}

**BEN.** {BEN}

*A pause.*

**ANN.** {LAST}

*Ten seconds. The clock.*

## 2. Second

**BEN.** {NEXT}
"""


def tone(seconds: float, hz: float = 220.0) -> Pcm:
    t = np.arange(round(seconds * RATE)) / RATE
    return (LOUD * np.sin(2 * np.pi * hz * t)).astype(np.float32)


def quiet(seconds: float) -> Pcm:
    return np.zeros(round(seconds * RATE), np.float32)


def mp3(pcm: Pcm) -> bytes:
    done = subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "f32le", "-ac", "1", "-ar", str(RATE), "-i", "-", "-f", "mp3", "-"],
        input=pcm.tobytes(),
        capture_output=True,
        check=True,
    )
    return done.stdout


def speech(text: str, hz: float) -> tuple[Pcm, list[float]]:
    """Звук абзаца и начало каждого его знака."""
    found = DIRECTION.match(text)
    silent = found.end() if found else 0
    starts, gaps = [], []
    at = 0.0
    for index, char in enumerate(text):
        starts.append(at)
        if index < silent:
            continue
        if char == " " and text[index - 1] in SENTENCE_END:
            gaps.append((at, at + SENTENCE_S))
            at += SENTENCE_S
        else:
            at += CHAR_S
    pcm = tone(at, hz)
    for left, right in gaps:
        pcm[round(left * RATE) : round(right * RATE)] = 0
    return pcm, starts


class FakeService:
    """late_s — насколько граница абзаца опаздывает внутрь речи, как у настоящего сервиса."""

    def __init__(self, left: int = 100_000, late_s: float = 0.1) -> None:
        self.left = left
        self.late_s = late_s
        self.calls: list[tuple[list[Turn], int]] = []
        self.fail_at: int | None = None  # на каком вызове отказать
        self.error: ServiceError | None = None
        self.aligned = True  # отдавать ли время знаков
        self.drain = 0  # сколько знаков между вызовами тратит сосед по квоте

    def dialogue(self, model: str, turns: list[Turn], seed: int) -> Answer:
        if self.error is not None and len(self.calls) == self.fail_at:
            raise self.error
        self.calls.append((turns, seed))
        self.left -= self.drain
        pieces: list[Pcm] = []
        segments = []
        times: list[float] = []
        at = 0.0
        voices = sorted({t.voice for t in turns})
        for index, turn in enumerate(turns):
            if index:
                pieces.append(quiet(GAP_S))
                at += GAP_S
            spoken, starts = speech(turn.text, 200.0 + 60.0 * voices.index(turn.voice))
            times += [at + s for s in starts]
            start = at + (self.late_s if index else 0.0)
            at += len(spoken) / RATE
            segments.append({"dialogue_input_index": index, "start_time_seconds": start, "end_time_seconds": at})
            pieces.append(spoken)
        charged = round(PRICE * sum(len(t.text) for t in turns))
        marks: dict[str, Any] = {"voice_segments": segments, "alignment": None}
        if self.aligned:
            characters = list("".join(t.text for t in turns))
            marks["alignment"] = {"characters": characters, "character_start_times_seconds": times}
        return Answer(mp3(np.concatenate(pieces)), marks, float(charged))

    def remaining(self) -> int:
        return self.left


class FakeRecognizer:
    """Слышит заготовленное по очереди; заготовки кончились — слышит последнее. durations — длины записей в секундах."""

    def __init__(self) -> None:
        self.heard: list[str] = [""]
        self.durations: list[float] = []

    def words(self, pcm: Pcm) -> list[str]:
        answer = self.heard[min(len(self.durations), len(self.heard) - 1)]
        self.durations.append(len(pcm) / HEARING_RATE)
        return answer.split()


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class Project:
    """Проект с делом «c» или, если work = "shorts/c", с загадкой «c»: две сцены, два голоса, подставной сервис."""

    def __init__(self, root: Path, work: str = "cases/c") -> None:
        self.root = root
        self.work = work
        self.folder = root / work
        self.out = root / "out" / ("shorts/c" if work.startswith("shorts/") else "c")
        self.service = FakeService()
        self.recognizer = FakeRecognizer()
        self.said: list[str] = []
        write(root / "tools/config.yaml", (REPO / "tools/config.yaml").read_text(encoding="utf-8"))
        self.voices("{voice: a, name: A}")
        write(self.folder / "voices.yaml", "voices: {BEN: {voice: b, name: B}}")
        self.script(SCRIPT)

    def voices(self, ann: str) -> None:
        write(self.root / "series/voices.yaml", f"model: m\nvoices: {{ANN: {ann}}}")

    def script(self, text: str) -> None:
        """Сценарий и паузы тех ремарок из PAUSES, что в нём есть: пауза чужой ремарки — отказ."""
        write(self.folder / "SCRIPT-EN.md", text)
        pauses = {remark: seconds for remark, seconds in PAUSES.items() if f"*{remark}*" in text}
        self.score({"pauses": pauses})

    def score(self, score: dict[str, Any]) -> None:
        write(self.folder / "sound.yaml", json.dumps(score))

    @property
    def studio(self) -> Studio:
        return Studio(self.root, self.work, lambda _: self.service, lambda _: self.recognizer, self.said.append)

    def sound(self, name: str) -> Pcm:
        return Audio(self.studio.config.voicing.audio).read(self.out / name)

    def seconds(self, name: str) -> float:
        return len(self.sound(name)) / RATE

    @property
    def sent(self) -> list[list[str]]:
        return [[t.text for t in turns] for turns, _ in self.service.calls]


TIMER = "The whole photograph. A timer: ten seconds."
TIMER_END = "Time is up."
CLOCK = {"start": TIMER, "end": TIMER_END}  # таймер загадки в sound.yaml
NUDGE = "Tick-tock."
QUESTION = "Who broke the window?"
SHORT = f"""## 1. The Question

**ANN.** {ANN}

**BEN.** {QUESTION}

*{TIMER}*

**BEN.** {NUDGE}

*{TIMER_END}*

## 2. The Answer

**ANN.** {LAST}
"""


def short(root: Path, script: str = SHORT, **score: Any) -> Project:
    """Загадка «c»; без score — таймер на месте: первая ремарка с паузой до подгонялки, вторая — после неё."""
    project = Project(root, "shorts/c")
    project.script(script)
    project.score(score or {"pauses": {TIMER: 6}, "timer": CLOCK})
    return project
