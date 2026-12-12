"""Дубли иллюстрации (ФТ-5): `out/<дело>/pictures/<имя>/` — картинки `N.png`, записи `N.json` и лист `sheet.jpg`.

Дубль рисует генератор или приносят со стороны: трудную картинку — руки, ту же вещь, что на другой картинке, —
рисуют по образцу в ChatGPT и вносят командой `picture --from`.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from detective.config import GraphicsConfig
from detective.errors import DetectiveError
from detective.ffmpeg import ffmpeg, report
from detective.files import digest, write
from detective.graphics.generator import Generator

PICTURES = "pictures"
SHEET = "sheet.jpg"
SEED_CHARS = 7  # сид — столько первых знаков хеша: 28 бит, генератору нужно меньше 32
SIZE = re.compile(r"\bs:(\d+)x(\d+)\b")  # размер кадра в отчёте фильтра showinfo


class Gallery:
    def __init__(self, out: Path, name: str, config: GraphicsConfig) -> None:
        self._name = name
        self._folder = out / PICTURES / name
        self._config = config

    def file(self, take: int) -> Path:
        return self._folder / f"{take}.png"

    def takes(self) -> list[int]:
        return sorted(int(file.stem) for file in self._folder.glob("*.png") if file.stem.isdigit())

    def add(self, generator: Generator, prompt: str) -> int:
        """Нарисовать ещё один дубль. Картинка встаёт на место последней: есть она — есть и запись, из чего сделана."""
        self._folder.mkdir(parents=True, exist_ok=True)
        take = self._next()
        # У каждого дубля свой сид: с прежним генератор повторил бы прежнюю картинку.
        seed = int(hashlib.sha256(f"{self._name}#{take}".encode()).hexdigest()[:SEED_CHARS], 16)
        draft = self._folder / f".{take}.tmp.png"
        try:
            generator.draw(prompt, seed, draft)
        except DetectiveError:
            draft.unlink(missing_ok=True)
            raise
        if not draft.is_file():
            raise DetectiveError(f"генератор не отдал картинку {self._name}")
        config = self._config.pictures
        record = {
            "prompt": prompt, "seed": seed, "steps": config.steps, "cfg_scale": config.cfg_scale,
            "width": config.width, "height": config.height,
            "files": {file.name: file.sha256 for file in config.files.all},
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
        }  # fmt: skip
        write(self.file(take).with_suffix(".json"), json.dumps(record, ensure_ascii=False, indent=1).encode())
        draft.replace(self.file(take))
        return take

    def bring(self, source: Path, note: str) -> int:
        """Внести дубль со стороны: source — файл в папке картинки или полный путь; размер — как у своих дублей."""
        source = self._folder / source
        if not source.is_file():
            raise DetectiveError(f"нет файла {source}")
        config, timeout = self._config.pictures, self._config.draft.timeout_s
        try:
            told = report(["-i", str(source), "-frames:v", "1", "-vf", "showinfo", "-f", "null", "-"], timeout)
        except DetectiveError as exc:
            raise DetectiveError(f"{source.name} — не картинка") from exc
        if (found := SIZE.search(told)) is None:
            raise DetectiveError(f"{source.name} — не картинка")
        width, height = int(found[1]), int(found[2])
        have, want = width / height, config.width / config.height
        if (lost := 1 - min(have, want) / max(have, want)) > config.outside_crop:
            raise DetectiveError(
                f"{source.name}: {width}×{height}, а дубли — {config.width}×{config.height}; обрезка срезала бы "
                f"{lost:.0%} кадра, можно {config.outside_crop:.0%}: нужна картинка шириной 16:9"
            )
        self._folder.mkdir(parents=True, exist_ok=True)
        take = self._next()
        draft = self._folder / f".{take}.tmp.png"
        fit = f"scale={config.width}:{config.height}:force_original_aspect_ratio=increase:flags=lanczos"
        picture = [f"{fit},crop={config.width}:{config.height},setsar=1,format=rgb24", "-frames:v", "1"]
        try:
            ffmpeg(["-i", str(source), "-vf", *picture, "-y", str(draft)], timeout)
        except DetectiveError:
            draft.unlink(missing_ok=True)
            raise
        record = {
            "from": source.name, "sha256": digest(source), "width": width, "height": height, "note": note,
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
        }  # fmt: skip
        write(self.file(take).with_suffix(".json"), json.dumps(record, ensure_ascii=False, indent=1).encode())
        draft.replace(self.file(take))
        return take

    def sheet(self) -> Path:
        """Все дубли на одном листе, под номерами; клетка — в пропорциях дубля, иной размер вписан в неё."""
        takes, config, font = self.takes(), self._config.pictures.sheet, self._config.draft.label_font
        rows = -(-len(takes) // config.columns)
        pad = config.label_px // 3
        width = config.width
        height = round(width * self._config.pictures.height / self._config.pictures.width / 2) * 2
        cell = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:-1:-1"
        tiles = [
            f"[{i}:v]{cell},setsar=1,drawtext=font='{font}':text={take}:fontsize={config.label_px}:"
            f"x={2 * pad}:y={2 * pad}:fontcolor=white:box=1:boxcolor=black@0.6:boxborderw={pad}[t{i}]"
            for i, take in enumerate(takes)
        ]
        joined = "".join(f"[t{i}]" for i in range(len(takes)))
        grid = f"{joined}concat=n={len(takes)}:v=1:a=0,tile={min(len(takes), config.columns)}x{rows}[sheet]"
        out = self._folder / SHEET
        draft = self._folder / f".{SHEET}.tmp.jpg"
        inputs = [arg for take in takes for arg in ("-i", str(self.file(take)))]
        graph = ";".join([*tiles, grid])
        output = ["-map", "[sheet]", "-frames:v", "1", "-y", str(draft)]
        ffmpeg([*inputs, "-filter_complex", graph, *output], self._config.draft.timeout_s)
        draft.replace(out)
        return out

    def _next(self) -> int:
        stems = (file.stem for file in self._folder.iterdir() if file.suffix in (".png", ".json"))
        return max((int(stem) for stem in stems if stem.isdigit()), default=0) + 1
