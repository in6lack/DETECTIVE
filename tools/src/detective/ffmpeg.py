"""Вызов ffmpeg."""

from __future__ import annotations

import subprocess

from detective.errors import DetectiveError

COMPLAINT_LINES = 5  # столько последних строк отчёта ffmpeg показать в отказе


def ffmpeg(args: list[str], timeout_s: float, data: bytes | None = None) -> bytes:
    """Что ffmpeg вывел; data — что подать ему на вход."""
    return _run(["-v", "error", *args], timeout_s, data).stdout


def report(args: list[str], timeout_s: float, data: bytes | None = None) -> str:
    """Что ffmpeg рассказал о работе: так отчитываются фильтры, например ebur128; data — что подать ему на вход."""
    return _run(["-hide_banner", "-nostats", "-v", "info", *args], timeout_s, data).stderr.decode("utf-8", "replace")


def _run(args: list[str], timeout_s: float, data: bytes | None) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(
            ["ffmpeg", *args],
            input=data,
            # Без данных ввод закрыт: запущенный из терминала, ffmpeg ловил бы клавиши.
            stdin=subprocess.DEVNULL if data is None else None,
            capture_output=True,
            check=True,
            timeout=timeout_s,
        )
    except FileNotFoundError as exc:
        raise DetectiveError("нет программы ffmpeg: команда работает в WSL") from exc
    except subprocess.TimeoutExpired as exc:
        raise DetectiveError(f"ffmpeg не уложился в {timeout_s:g} с") from exc
    except subprocess.CalledProcessError as exc:
        told = exc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise DetectiveError(f"ffmpeg: {chr(10).join(told[-COMPLAINT_LINES:])}") from exc
