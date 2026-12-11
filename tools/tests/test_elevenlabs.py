"""Клиент ElevenLabs: запрос разговора, разбор ответа, вид отказа — на подставном HTTP. Виды отказов — по живым
запросам проекта MARKETING 23.11.2026, отказ квоты — по документации сервиса."""

from __future__ import annotations

import base64
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from detective.config import ServiceConfig
from detective.errors import DetectiveError
from detective.voicing.elevenlabs import ElevenLabs, Reply, read_key
from detective.voicing.service import Failure, ServiceError, Turn

KEY = "sk-test-key"
CONFIG = ServiceConfig(
    url="https://api.test",
    key_file="k",
    key_var="K",
    output_format="mp3_44100_192",
    timeout_s=9,
    max_chars=2000,
    char_price=0.5,
    reserve=0,
)
TURNS = [Turn("v1", "Hello."), Turn("v2", "Goodbye.")]


class Http:
    def __init__(self, code: int, body: Any, headers: Mapping[str, str] | None = None) -> None:
        self.reply: Reply = (code, headers or {}, body if isinstance(body, bytes) else json.dumps(body).encode())
        self.calls: list[tuple[str, str, Mapping[str, str], bytes | None, float]] = []

    def __call__(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None, timeout: float) -> Reply:
        self.calls.append((method, url, headers, body, timeout))
        return self.reply


def refused(http: Http) -> ServiceError:
    with pytest.raises(ServiceError) as caught:
        ElevenLabs(CONFIG, KEY, http).dialogue("m", TURNS, 1)
    return caught.value


def test_dialogue_sends_the_turns_and_reads_sound_marks_and_cost() -> None:
    segments = [{"dialogue_input_index": 0, "start_time_seconds": 0.0, "end_time_seconds": 1.0}]
    body = {"audio_base64": base64.b64encode(b"ID3").decode(), "voice_segments": segments}
    http = Http(200, body, {"character-cost": "21"})

    answer = ElevenLabs(CONFIG, KEY, http).dialogue("eleven_v4", TURNS, 7)

    [(method, url, headers, sent, timeout)] = http.calls
    assert (method, timeout) == ("POST", 9)
    assert url == "https://api.test/v1/text-to-dialogue/with-timestamps?output_format=mp3_44100_192"
    assert headers["xi-api-key"] == KEY
    assert json.loads(sent or b"") == {
        "model_id": "eleven_v4",
        "seed": 7,
        "inputs": [{"voice_id": "v1", "text": "Hello."}, {"voice_id": "v2", "text": "Goodbye."}],
    }
    assert answer.audio == b"ID3" and answer.charged == 21.0 and answer.marks == {"voice_segments": segments}


def test_answer_without_cost_is_read_as_such() -> None:
    http = Http(200, {"audio_base64": base64.b64encode(b"ID3").decode()})
    assert ElevenLabs(CONFIG, KEY, http).dialogue("m", TURNS, 1).charged is None


@pytest.mark.parametrize(
    ("code", "status", "failure"),
    [
        (404, "voice_not_found", Failure.SETTINGS),
        (400, "model_not_found", Failure.SETTINGS),
        (401, "invalid_api_key", Failure.ACCESS),
        (401, "missing_permissions", Failure.ACCESS),
        (401, "quota_exceeded", Failure.QUOTA),
    ],
)
def test_refusal_kind_comes_from_the_status_not_the_code(code: int, status: str, failure: Failure) -> None:
    found = refused(Http(code, {"detail": {"status": status, "message": "no"}}))
    assert found.failure is failure and status in str(found)
    assert KEY not in str(found)


@pytest.mark.parametrize(
    ("code", "failure"),
    [(429, Failure.TEMPORARY), (503, Failure.TEMPORARY), (403, Failure.ACCESS), (422, Failure.REQUEST)],
)
def test_refusal_without_status_goes_by_the_code(code: int, failure: Failure) -> None:
    assert refused(Http(code, {"detail": "busy"})).failure is failure


@pytest.mark.parametrize("body", [b"not json", {"voice_segments": []}, [], {"audio_base64": "%%%"}])
def test_unreadable_answer_is_a_refusal(body: Any) -> None:
    assert refused(Http(200, body)).failure is Failure.REQUEST


@pytest.mark.parametrize(("code", "warned"), [(503, True), (429, False), (422, False)])
def test_refusal_says_when_the_letters_might_be_charged(code: int, warned: bool) -> None:
    """Забрать оплаченную запись после сбоя нечем: у ключа нет права на историю. Владелец должен об этом знать."""
    assert ("могли быть списаны" in str(refused(Http(code, {"detail": "busy"})))) is warned


def test_lost_connection_says_the_letters_might_be_charged(monkeypatch: pytest.MonkeyPatch) -> None:
    def lost(*_: object, **__: object) -> None:
        raise TimeoutError("timed out")

    monkeypatch.setattr("urllib.request.urlopen", lost)
    with pytest.raises(ServiceError, match="могли быть списаны") as caught:
        ElevenLabs(CONFIG, KEY).dialogue("m", TURNS, 1)
    assert caught.value.failure is Failure.TEMPORARY


def test_remaining_is_limit_minus_used() -> None:
    http = Http(200, {"character_count": 20926, "character_limit": 122065})
    assert ElevenLabs(CONFIG, KEY, http).remaining() == 101139


def test_key_is_read_past_the_byte_order_mark(tmp_path: Path) -> None:
    file = tmp_path / "k.env"
    file.write_bytes(b"\xef\xbb\xbfK=secret\r\n")
    assert read_key(file, "K") == "secret"
    with pytest.raises(DetectiveError, match="нет OTHER"):
        read_key(file, "OTHER")
    with pytest.raises(DetectiveError, match="нет файла"):
        read_key(tmp_path / "none", "K")
