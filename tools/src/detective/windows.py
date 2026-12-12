"""Программы Windows, которые зовём из WSL."""

from __future__ import annotations

import subprocess
from pathlib import Path

from detective.errors import DetectiveError


def windows_path(path: Path) -> str:
    """Путь к тому, что уже есть, — так, как его видит Windows."""
    try:
        done = subprocess.run(["wslpath", "-w", str(path)], capture_output=True, check=True, encoding="utf-8")
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        raise DetectiveError("нет программы wslpath: команда работает в WSL") from exc
    return done.stdout.strip()
