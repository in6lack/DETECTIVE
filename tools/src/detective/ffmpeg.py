"""Вызов ffmpeg."""

from __future__ import annotations

import subprocess

from detective.errors import DetectiveError


def ffmpeg(args: list[str], timeout_s: float, data: bytes | None = None) -> bytes:
    """Что ffmpeg вывел; data — что подать ему на вход."""
    try:
        done = subprocess.run(
            ["ffmpeg", "-v", "error", *args],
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
        raise DetectiveError(f"ffmpeg: {exc.stderr.decode('utf-8', 'replace').strip()}") from exc
    return done.stdout
