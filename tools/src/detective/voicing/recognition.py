"""Распознавание речи: что слышно в записи. Настоящее — faster-whisper на процессоре, в тестах — подставное.

Распознавание серии идёт минуты, поэтому услышанное хранится рядом со звуком: неизменившийся звук второй раз не
распознаётся.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Protocol

from detective.config import RecognitionConfig
from detective.voicing.audio import Audio, Pcm
from detective.voicing.takes import write

KEY_CHARS = 16


class Recognizer(Protocol):
    def words(self, pcm: Pcm) -> list[str]:
        """Слова записи по порядку; звук — с частотой `RecognitionConfig.rate`."""


class Whisper:
    def __init__(self, config: RecognitionConfig) -> None:
        self._config = config
        self._model: Any = None

    def words(self, pcm: Pcm) -> list[str]:
        from faster_whisper import WhisperModel  # грузится секунды: только когда есть что распознавать

        config = self._config
        if self._model is None:
            self._model = WhisperModel(
                config.model, device="cpu", compute_type=config.compute, cpu_threads=config.threads
            )
        segments, _ = self._model.transcribe(
            pcm, language=config.language, word_timestamps=True, vad_filter=False,
            condition_on_previous_text=False, beam_size=config.beam,
        )  # fmt: skip
        return spoken(segments, config)


def spoken(segments: Iterable[Any], config: RecognitionConfig) -> list[str]:
    """Слова отрезков, кроме выдуманных: в тишине Whisper «слышит» титры — окно почти без речи, а слов больше, чем
    можно произнести за это время."""
    out: list[str] = []
    for segment in segments:
        found = [w for w in segment.words or [] if str(w.word).strip()]
        if not found:
            continue
        span = float(found[-1].end) - float(found[0].start)
        if segment.no_speech_prob >= config.min_no_speech and len(found) > span * config.max_words_per_s:
            continue
        out += [str(w.word).strip() for w in found]
    return out


class Listener:
    """Распознавание с памятью; у каждой сцены — свой файл услышанного, в нём только то, что пригодилось сейчас."""

    def __init__(self, recognizer: Recognizer, audio: Audio, config: RecognitionConfig, file: Path) -> None:
        self._recognizer = recognizer
        self._audio = audio
        self._config = config
        self._file = file
        self._known = _read(file)
        self._used: dict[str, list[str]] = {}

    def words(self, pcm: Pcm) -> list[str]:
        settings = self._config.model_dump_json(exclude={"threads"})  # число потоков услышанного не меняет
        key = hashlib.sha256(settings.encode() + pcm.tobytes()).hexdigest()[:KEY_CHARS]
        if key not in self._known:
            self._known[key] = self._recognizer.words(self._audio.resampled(pcm, self._config.rate))
        self._used[key] = self._known[key]
        return self._known[key]

    def save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        write(self._file, json.dumps(self._used, ensure_ascii=False).encode())


def _read(file: Path) -> dict[str, list[str]]:
    try:
        return dict(json.loads(file.read_text(encoding="utf-8")))
    except (FileNotFoundError, ValueError):  # испорченный файл — то же, что его нет: услышим заново
        return {}
