"""Генератор иллюстраций. Настоящий — stable-diffusion.cpp на Windows, в тестах — подставной."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Protocol

from detective.config import PictureConfig
from detective.errors import DetectiveError
from detective.files import digest, write
from detective.windows import windows_path

CHECKED = ".checked.json"  # суммы файлов генератора, посчитанные раньше: 11 ГБ считаются минуту
ERROR = "[E]"  # так генератор помечает строку об ошибке


class Generator(Protocol):
    def draw(self, prompt: str, seed: int, out: Path) -> None:
        """Нарисовать картинку по описанию в файл out."""


class StableDiffusion:
    def __init__(self, root: Path, config: PictureConfig) -> None:
        self._folder = root / config.folder
        self._config = config

    def draw(self, prompt: str, seed: int, out: Path) -> None:
        config, files = self._config, self._config.files
        if missing := [file for file in files.all if not (self._folder / file.name).is_file()]:
            listed = "\n  ".join(f"{file.name} — {file.url}, sha256 {file.sha256}" for file in missing)
            raise DetectiveError(f"генератору не хватает файлов в {self._folder}:\n  {listed}")
        self._check()
        command = [
            str(self._folder / files.program.name),
            "--diffusion-model", files.model.name, "--llm", files.text.name, "--vae", files.vae.name, "--vae-tiling",
            "--cfg-scale", str(config.cfg_scale), "--steps", str(config.steps),
            "-W", str(config.width), "-H", str(config.height), "-s", str(seed), "-p", prompt,
            "-o", rf"{windows_path(out.parent)}\{out.name}",
        ]  # fmt: skip
        try:
            # Имена моделей — от папки генератора: она и есть текущая.
            done = subprocess.run(
                command, cwd=self._folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=config.timeout_s
            )
        except OSError as exc:
            raise DetectiveError(f"генератор не запустился: {exc}") from exc
        except subprocess.TimeoutExpired as exc:
            raise DetectiveError(f"генератор не уложился в {config.timeout_s:g} с") from exc
        if done.returncode or not out.is_file():
            raise DetectiveError(f"генератор: {_complaint(done.stdout + done.stderr) or f'код {done.returncode}'}")

    def _check(self) -> None:
        """Файлы — те, что названы в настройках: запись дубля говорит, из чего он сделан. Сумма считается раз, пока не
        сменились размер и время файла."""
        file = self._folder / CHECKED
        known = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
        now = {}
        for wanted in self._config.files.all:
            path = self._folder / wanted.name
            stat = path.stat()
            seen = [stat.st_size, stat.st_mtime_ns]
            size, changed, found = known.get(wanted.name, (None, None, ""))
            now[wanted.name] = [*seen, found if [size, changed] == seen else digest(path)]
        if now != known:
            write(file, json.dumps(now, indent=1).encode())
        if other := [wanted for wanted in self._config.files.all if now[wanted.name][-1] != wanted.sha256]:
            listed = "\n  ".join(f"{wanted.name} — {wanted.url}, sha256 {wanted.sha256}" for wanted in other)
            raise DetectiveError(f"файлы генератора не те, что в config.yaml:\n  {listed}")


def _complaint(output: bytes) -> str:
    """Что пошло не так: строки об ошибках, а нет их — последняя."""
    lines = [line.strip() for line in output.decode("utf-8", "replace").splitlines() if line.strip()]
    return "; ".join(line for line in lines if line.startswith(ERROR)) or (lines[-1] if lines else "")
