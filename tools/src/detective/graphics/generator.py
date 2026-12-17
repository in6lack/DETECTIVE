"""Генератор иллюстраций. Настоящий — stable-diffusion.cpp на Windows, в тестах — подставной.

Рисует он только видеокартой (владелец, 16.12.2026): когда её памяти не хватает, программа молча считает на процессоре,
десять минут вместо полуминуты, — такой счёт останавливается отказом.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from detective.config import FileConfig, PictureConfig
from detective.errors import DetectiveError
from detective.files import digest, write
from detective.windows import windows_path

CHECKED = ".checked.json"  # суммы файлов генератора, посчитанные раньше: 11 ГБ считаются минуту
ERROR = "[E]"  # так генератор помечает строку об ошибке
SPILLED = b"Failed to allocate pinned memory"  # видеокарты не хватило, дальше — на процессоре
CHUNK = 4096  # столько вывода генератора читать за раз


class Generator(Protocol):
    def draw(self, prompt: str, seed: int, out: Path) -> None:
        """Нарисовать картинку по описанию в файл out."""

    def like(self, samples: Sequence[Path], prompt: str, seed: int, out: Path) -> None:
        """Нарисовать основу по образцам и описанию в файл out."""

    def coal(self, base: Path, strength: float, prompt: str, seed: int, out: Path) -> None:
        """Пройти углём по основе base в файл out; strength — сколько её перерисовать."""


class StableDiffusion:
    def __init__(self, root: Path, config: PictureConfig) -> None:
        self._folder = root / config.folder
        self._config = config

    def draw(self, prompt: str, seed: int, out: Path) -> None:
        self._run(self._config.files.all, self._ours(self._config.steps), prompt, seed, out)

    def like(self, samples: Sequence[Path], prompt: str, seed: int, out: Path) -> None:
        like = self._config.like
        files = like.files
        args = [
            "--diffusion-model", files.model.name, "--llm", files.text.name, "--vae", files.vae.name,
            "--cfg-scale", str(like.cfg_scale), "--steps", str(like.steps), "--sampling-method", "euler",
            "--offload-to-cpu",  # модель ждёт в памяти, в видеокарте — только то, что сейчас считает
            *(arg for sample in samples for arg in ("-r", windows_path(sample))),
        ]  # fmt: skip
        self._run((self._config.files.program, *files.all), args, prompt, seed, out)

    def coal(self, base: Path, strength: float, prompt: str, seed: int, out: Path) -> None:
        args = [*self._ours(self._config.like.coal.steps), "-i", windows_path(base), "--strength", str(strength)]
        self._run(self._config.files.all, args, prompt, seed, out)

    def _ours(self, steps: int) -> list[str]:
        """Наша модель: она рисует по словам и она же проходит углём."""
        config, files = self._config, self._config.files
        return [
            "--diffusion-model", files.model.name, "--llm", files.text.name, "--vae", files.vae.name,
            "--cfg-scale", str(config.cfg_scale), "--steps", str(steps),
        ]  # fmt: skip

    def _run(self, files: Sequence[FileConfig], args: list[str], prompt: str, seed: int, out: Path) -> None:
        if missing := [file for file in files if not (self._folder / file.name).is_file()]:
            listed = "\n  ".join(f"{file.name} — {file.url}, sha256 {file.sha256}" for file in missing)
            raise DetectiveError(f"генератору не хватает файлов в {self._folder}:\n  {listed}")
        self._check(files)
        config = self._config
        command = [
            str(self._folder / config.files.program.name), *args, "--vae-tiling",
            "-W", str(config.width), "-H", str(config.height), "-s", str(seed), "-p", prompt,
            "-o", rf"{windows_path(out.parent)}\{out.name}",
        ]  # fmt: skip
        code, told = self._watch(command)
        if code or not out.is_file():
            raise DetectiveError(f"генератор: {_complaint(told) or f'код {code}'}")

    def _watch(self, command: list[str]) -> tuple[int, bytes]:
        """Код и вывод генератора; остановить его, как только счёт ушёл с видеокарты или вышло время."""
        try:
            # Имена моделей — от папки генератора: она и есть текущая.
            run = subprocess.Popen(
                command, cwd=self._folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
            )
        except OSError as exc:
            raise DetectiveError(f"генератор не запустился: {exc}") from exc
        late = threading.Event()

        def stop() -> None:
            late.set()
            run.kill()

        timer = threading.Timer(self._config.timeout_s, stop)
        timer.start()
        told = b""
        with run:
            try:
                assert run.stdout is not None
                while SPILLED not in told and (chunk := os.read(run.stdout.fileno(), CHUNK)):
                    told += chunk
                if SPILLED not in told:
                    run.wait()
            finally:
                timer.cancel()
                run.kill()  # закончивший сам этого не заметит
        if SPILLED in told:
            raise DetectiveError(
                "генератору не хватило видеокарты, и он ушёл считать на процессор — остановлен: "
                "уменьшите задачу, например число образцов"
            )
        if late.is_set():
            raise DetectiveError(f"генератор не уложился в {self._config.timeout_s:g} с")
        return run.returncode, told

    def _check(self, files: Sequence[FileConfig]) -> None:
        """Файлы — те, что названы в настройках: запись дубля говорит, из чего он сделан. Сумма считается раз, пока не
        сменились размер и время файла."""
        file = self._folder / CHECKED
        known = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
        now = dict(known)
        for wanted in files:
            path = self._folder / wanted.name
            stat = path.stat()
            seen = [stat.st_size, stat.st_mtime_ns]
            size, changed, found = known.get(wanted.name, (None, None, ""))
            now[wanted.name] = [*seen, found if [size, changed] == seen else digest(path)]
        if now != known:
            write(file, json.dumps(now, indent=1).encode())
        if other := [wanted for wanted in files if now[wanted.name][-1] != wanted.sha256]:
            listed = "\n  ".join(f"{wanted.name} — {wanted.url}, sha256 {wanted.sha256}" for wanted in other)
            raise DetectiveError(f"файлы генератора не те, что в config.yaml:\n  {listed}")


def _complaint(output: bytes) -> str:
    """Что пошло не так: строки об ошибках, а нет их — последняя."""
    lines = [line.strip() for line in output.decode("utf-8", "replace").splitlines() if line.strip()]
    return "; ".join(line for line in lines if line.startswith(ERROR)) or (lines[-1] if lines else "")
