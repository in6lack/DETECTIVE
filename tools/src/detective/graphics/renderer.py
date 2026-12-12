"""Отрисовщик: рисует кадры по заданиям. Настоящий — Chrome на Windows под управлением node, в тестах — подставной."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from detective.config import ChromeConfig
from detective.errors import DetectiveError

GRAPHICS = Path("tools/graphics")


class Renderer(Protocol):
    def draw(self, jobs: list[Path]) -> None:
        """Нарисовать недостающие кадры заданий."""


class Chrome:
    def __init__(self, root: Path, config: ChromeConfig, say: Callable[[str], None]) -> None:
        self._root = root
        self._config = config
        self._say = say

    def draw(self, jobs: list[Path]) -> None:
        config = self._config
        if not (self._root / GRAPHICS / "node_modules").is_dir():
            raise DetectiveError(f"отрисовщик не установлен: npm ci в {GRAPHICS}")
        command = [
            "node", str(self._root / GRAPHICS / "src/render.js"),
            "--root", str(self._root), "--chrome", config.program, "--port", str(config.port),
            "--profile", self._windows(self._root / "out/.chrome"),
            "--start-s", str(config.start_s), "--frame-s", str(config.frame_s),
            *map(str, jobs),
        ]  # fmt: skip
        try:
            with subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8"
            ) as process:
                assert process.stdout is not None and process.stderr is not None
                for line in process.stdout:
                    self._say(f"  {line.rstrip()}")
                complaint = process.stderr.read().strip()
        except FileNotFoundError as exc:
            raise DetectiveError("нет программы node: команда работает в WSL") from exc
        if process.returncode:
            raise DetectiveError(f"отрисовщик: {complaint or f'код {process.returncode}'}")

    @staticmethod
    def _windows(path: Path) -> str:
        """Путь так, как его видит Windows."""
        path.mkdir(parents=True, exist_ok=True)
        try:
            done = subprocess.run(["wslpath", "-w", str(path)], capture_output=True, check=True, encoding="utf-8")
        except (FileNotFoundError, subprocess.CalledProcessError) as exc:
            raise DetectiveError("нет программы wslpath: команда работает в WSL") from exc
        return done.stdout.strip()
