"""Сервис голоса: что озвучке нужно от него. Настоящий — ElevenLabs (`elevenlabs.py`), в тестах — подставной."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from detective.errors import DetectiveError


class Failure(StrEnum):
    TEMPORARY = "temporary"  # сеть, 429, 5xx: повторить позже
    QUOTA = "quota"  # кончились знаки подписки
    ACCESS = "access"  # ключ отозван или у него нет прав
    SETTINGS = "settings"  # голоса или модели нет в сервисе
    REQUEST = "request"  # отказ по самому запросу


class ServiceError(DetectiveError):
    def __init__(self, failure: Failure, message: str) -> None:
        super().__init__(message)
        self.failure = failure


@dataclass(frozen=True)
class Turn:
    """Абзац разговора: голос и что он говорит."""

    voice: str
    text: str


@dataclass(frozen=True)
class Answer:
    audio: bytes
    marks: dict[str, Any]  # остальной ответ сервиса: границы абзацев и время знаков
    charged: float | None  # списано знаков; None — сервис цены не назвал


class VoiceService(Protocol):
    def dialogue(self, model: str, turns: list[Turn], seed: int) -> Answer:
        """Разговор одной записью."""

    def remaining(self) -> int:
        """Остаток знаков подписки."""
