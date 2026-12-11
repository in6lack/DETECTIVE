"""Клиент ElevenLabs. Транспорт и разбор отказов — копия из проекта MARKETING (`conveyor/smm/elevenlabs.py`).

Разговор — `POST /v1/text-to-dialogue/with-timestamps`, остаток — `GET /v1/user/subscription`. Вид отказа —
по `detail.status`, а не по коду HTTP: квоту сервис отдаёт с кодом 401, как отказ ключа. Ключ нигде не печатается.
"""

from __future__ import annotations

import base64
import binascii
import http.client
import json
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from detective.config import ServiceConfig
from detective.errors import DetectiveError
from detective.voicing.service import Answer, Failure, ServiceError, Turn

ACCESS_STATUSES = frozenset({"invalid_api_key", "missing_permissions"})
QUOTA_STATUSES = frozenset({"quota_exceeded"})
SETTINGS_STATUSES = frozenset({"voice_not_found", "model_not_found"})
TOO_MANY = 429
SERVER = 500
REFUSED = 300  # с этого кода ответ — не успех
COST_HEADER = "character-cost"
DETAIL_CHARS = 300  # сколько знаков ответа показывать в причине отказа
# Отказ, при котором сервис мог исполнить запрос. Забрать запись после него нечем: у ключа нет права на историю.
MAYBE_CHARGED = " — знаки могли быть списаны, повторный запуск запишет отрывок заново"

type Reply = tuple[int, Mapping[str, str], bytes]  # код, заголовки (имена строчными), тело
type Transport = Callable[[str, str, Mapping[str, str], bytes | None, float], Reply]


def https_transport(method: str, url: str, headers: Mapping[str, str], body: bytes | None, timeout_s: float) -> Reply:
    """Вызов по HTTPS. Ответ с кодом ошибки — тоже ответ: вид отказа решает тело."""
    request = urllib.request.Request(url, data=body, headers=dict(headers), method=method)
    try:
        try:
            with urllib.request.urlopen(request, timeout=timeout_s) as response:
                return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read()
    except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:  # TimeoutError — тоже OSError
        raise ServiceError(Failure.TEMPORARY, f"ElevenLabs недоступен по сети: {exc}{MAYBE_CHARGED}") from exc


def refusal(code: int, raw: bytes) -> ServiceError:
    """Отказ по ответу с кодом ошибки: вид — по `detail.status`, без него — по коду."""
    try:
        detail = json.loads(raw).get("detail")
    except (ValueError, AttributeError):
        detail = None
    status = detail.get("status") if isinstance(detail, dict) else None
    message = detail.get("message") if isinstance(detail, dict) else raw[:DETAIL_CHARS].decode("utf-8", "replace")
    text = f"ElevenLabs отказал: HTTP {code}" + (f", {status}" if status else "") + f": {message}"
    if status in ACCESS_STATUSES:
        return ServiceError(Failure.ACCESS, text)
    if status in QUOTA_STATUSES:
        return ServiceError(Failure.QUOTA, text)
    if status in SETTINGS_STATUSES:
        return ServiceError(Failure.SETTINGS, text)
    if code >= SERVER:
        return ServiceError(Failure.TEMPORARY, text + MAYBE_CHARGED)
    if code == TOO_MANY:
        return ServiceError(Failure.TEMPORARY, text)
    if code in (401, 403):
        return ServiceError(Failure.ACCESS, text)
    return ServiceError(Failure.REQUEST, text)


class ElevenLabs:
    def __init__(self, config: ServiceConfig, key: str, transport: Transport = https_transport) -> None:
        self._config = config
        self._key = key
        self._transport = transport

    def dialogue(self, model: str, turns: list[Turn], seed: int) -> Answer:
        body = {"model_id": model, "seed": seed, "inputs": [{"voice_id": t.voice, "text": t.text} for t in turns]}
        path = f"/v1/text-to-dialogue/with-timestamps?output_format={self._config.output_format}"
        headers, raw = self._call("POST", path, json.dumps(body).encode())
        try:
            marks: dict[str, Any] = json.loads(raw)
            audio = base64.b64decode(marks.pop("audio_base64"), validate=True)
        except (ValueError, KeyError, TypeError, AttributeError, binascii.Error) as exc:
            raise ServiceError(Failure.REQUEST, f"ответ ElevenLabs не разобран, знаки списаны: {exc}") from exc
        cost = headers.get(COST_HEADER, "").strip()
        return Answer(audio, marks, float(cost) if cost.isdigit() else None)

    def remaining(self) -> int:
        _, raw = self._call("GET", "/v1/user/subscription", None)
        try:
            found = json.loads(raw)
            return int(found["character_limit"]) - int(found["character_count"])
        except (ValueError, KeyError, TypeError) as exc:
            raise ServiceError(Failure.TEMPORARY, f"остаток подписки не разобран: {exc}") from exc

    def _call(self, method: str, path: str, body: bytes | None) -> tuple[Mapping[str, str], bytes]:
        headers = {"xi-api-key": self._key, "Content-Type": "application/json", "Accept": "application/json"}
        code, found, raw = self._transport(method, self._config.url + path, headers, body, self._config.timeout_s)
        if code >= REFUSED:
            raise refusal(code, raw)
        return found, raw


def read_key(path: Path, name: str) -> str:
    """Ключ из файла доступов; метку порядка байтов, с которой файл сохраняет Windows, снимает."""
    if not path.is_file():
        raise DetectiveError(f"нет файла доступов {path}")
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        left, _, right = line.partition("=")
        if left.strip() == name and right.strip():
            return right.strip().strip("\"'")
    raise DetectiveError(f"в {path} нет {name}")
