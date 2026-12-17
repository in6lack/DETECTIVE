"""Дубли иллюстрации (ФТ-5): `out/<дело>/pictures/<имя>/` — картинки `N.png`, записи `N.json` и лист `sheet.jpg`.

Дубль рисует генератор — по словам или, если у картинки есть образцы, по ним: основа, снятый цвет, проход углём. Klein
держит людей с образца, но теряет манеру серии, наш Z-Image держит манеру, но образцов не видит. Или дубль приносят со
стороны: трудную картинку — руки, ту же вещь, что на другой картинке, — рисуют в ChatGPT и вносят командой
`picture --from`.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from detective.config import GraphicsConfig
from detective.errors import DetectiveError
from detective.ffmpeg import ffmpeg, report
from detective.files import digest, write
from detective.graphics.generator import Generator
from detective.graphics.tone import Levels, tone

PICTURES = "pictures"
SHEET = "sheet.jpg"
SEED_CHARS = 7  # сид — столько первых знаков хеша: 28 бит, генератору нужно меньше 32
SIZE = re.compile(r"\bs:(\d+)x(\d+)\b")  # размер кадра в отчёте фильтра showinfo


@dataclass(frozen=True)
class Likeness:
    """Картинка по образцам: samples — имя образца и его файл; base — описание основы, prompt — прохода углём,
    strength — его сила."""

    samples: dict[str, Path]
    base: str
    prompt: str
    strength: float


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
        seed = self._seed(take)
        draft = self._folder / f".{take}.tmp.png"
        try:
            generator.draw(prompt, seed, draft)
        except DetectiveError:
            draft.unlink(missing_ok=True)
            raise
        self._keep(take, draft, {"prompt": prompt, "seed": seed, "steps": self._config.pictures.steps})
        return take

    def bases(self, generator: Generator, likeness: Likeness, count: int) -> dict[int, Path]:
        """Нарисовать по образцам основы count дублей: номер дубля — файл основы. Углём по ним проходит coal."""
        self._folder.mkdir(parents=True, exist_ok=True)
        first = self._next()
        bases = {take: self._folder / f".{take}.base.tmp.png" for take in range(first, first + count)}
        for take, base in bases.items():
            generator.like(list(likeness.samples.values()), likeness.base, self._seed(take), base)
        return bases

    def coal(self, generator: Generator, likeness: Likeness, bases: dict[int, Path]) -> Iterator[int]:
        """Снять с основ цвет и пройти по ним углём; номер — как только дубль готов."""
        config, like = self._config.pictures, self._config.pictures.like
        for take, base in bases.items():
            toned, draft = (self._folder / f".{take}.{stage}.tmp.png" for stage in ("tone", "coal"))
            size, levels = (config.width, config.height), Levels(paper=like.white)
            tone(base, toned, size, config.tone, levels, self._config.draft.timeout_s)
            generator.coal(toned, likeness.strength, likeness.prompt, self._seed(take), draft)
            record = {
                "prompt": likeness.prompt, "seed": self._seed(take),
                "steps": like.coal.steps, "strength": likeness.strength,
                "base": {
                    "prompt": likeness.base, "steps": like.steps, "cfg_scale": like.cfg_scale,
                    "samples": {name: digest(file) for name, file in likeness.samples.items()},
                    "files": {file.name: file.sha256 for file in like.files.all},
                    "tone": config.tone.model_dump() | {"white": like.white},
                },
            }  # fmt: skip
            self._keep(take, draft, record)
            yield take

    def clean(self) -> None:
        """Убрать недоделанное: основы и то, что не стало дублем."""
        for file in self._folder.glob(".*.tmp.png"):
            file.unlink()

    def bring(self, source: Path, note: str) -> int:
        """Внести дубль со стороны: source — файл в папке картинки или полный путь; размер и цвет — как у своих."""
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
        if (lost := 1 - min(have, want) / max(have, want)) > config.outside.crop:
            raise DetectiveError(
                f"{source.name}: {width}×{height}, а дубли — {config.width}×{config.height}; обрезка срезала бы "
                f"{lost:.0%} кадра, можно {config.outside.crop:.0%}: нужна картинка шириной 16:9"
            )
        self._folder.mkdir(parents=True, exist_ok=True)
        take = self._next()
        fitted, draft = self._folder / f".{take}.fit.tmp.png", self._folder / f".{take}.tmp.png"
        size, shares = (config.width, config.height), config.outside.model_dump(include={"ink_share", "paper_share"})
        fit = f"scale={config.width}:{config.height}:force_original_aspect_ratio=increase:flags=lanczos"
        picture = [f"{fit},crop={config.width}:{config.height},setsar=1,format=rgb24", "-frames:v", "1"]
        try:
            ffmpeg(["-i", str(source), "-vf", *picture, "-y", str(fitted)], timeout)
            tone(fitted, draft, size, config.tone, Levels(**shares), timeout)
        except DetectiveError:
            draft.unlink(missing_ok=True)
            raise
        finally:
            fitted.unlink(missing_ok=True)
        record = {
            "from": source.name, "sha256": digest(source), "width": width, "height": height, "note": note,
            "tone": config.tone.model_dump() | shares,
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
        }  # fmt: skip
        write(self.file(take).with_suffix(".json"), json.dumps(record, ensure_ascii=False, indent=1).encode())
        draft.replace(self.file(take))
        return take

    def sheet(self) -> Path:
        """Все дубли на одном листе, под номерами; клетка — в пропорциях дубля, иной размер вписан в неё."""
        takes, shape = self.takes(), self._config.pictures
        files = {str(take): self.file(take) for take in takes}
        return tile(files, shape.height / shape.width, self._folder / SHEET, self._config)

    def _seed(self, take: int) -> int:
        """У каждого дубля свой сид: с прежним генератор повторил бы прежнюю картинку."""
        return int(hashlib.sha256(f"{self._name}#{take}".encode()).hexdigest()[:SEED_CHARS], 16)

    def _keep(self, take: int, draft: Path, made: dict[str, Any]) -> None:
        """Картинка генератора — готовый дубль; made — из чего он сделан."""
        if not draft.is_file():
            raise DetectiveError(f"генератор не отдал картинку {self._name}")
        config = self._config.pictures
        record = made | {
            "cfg_scale": config.cfg_scale, "width": config.width, "height": config.height,
            "files": {file.name: file.sha256 for file in config.files.all},
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
        }  # fmt: skip
        write(self.file(take).with_suffix(".json"), json.dumps(record, ensure_ascii=False, indent=1).encode())
        draft.replace(self.file(take))

    def _next(self) -> int:
        stems = (file.stem for file in self._folder.iterdir() if file.suffix in (".png", ".json"))
        return max((int(stem) for stem in stems if stem.isdigit()), default=0) + 1


def tile(files: dict[str, Path], tall: float, out: Path, config: GraphicsConfig, *, below: bool = False) -> Path:
    """Картинки клетками на одном листе out, с подписями; tall — высота клетки в долях её ширины, below — подпись
    внизу клетки, а не вверху."""
    sheet = config.pictures.sheet
    rows = -(-len(files) // sheet.columns)
    pad = sheet.label_px // 3
    width, height = sheet.width, round(sheet.width * tall / 2) * 2
    cell = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:-1:-1"
    label_y = f"h-th-{2 * pad}" if below else f"{2 * pad}"
    tiles = [
        f"[{i}:v]{cell},setsar=1,drawtext=font='{config.draft.label_font}':text={label}:fontsize={sheet.label_px}:"
        f"x={2 * pad}:y={label_y}:fontcolor=white:box=1:boxcolor=black@0.6:boxborderw={pad}[t{i}]"
        for i, label in enumerate(files)
    ]
    joined = "".join(f"[t{i}]" for i in range(len(files)))
    grid = f"{joined}concat=n={len(files)}:v=1:a=0,tile={min(len(files), sheet.columns)}x{rows}[sheet]"
    draft = out.with_name(f".{out.name}.tmp.jpg")
    inputs = [arg for file in files.values() for arg in ("-i", str(file))]
    output = ["-map", "[sheet]", "-frames:v", "1", "-y", str(draft)]
    ffmpeg([*inputs, "-filter_complex", ";".join([*tiles, grid]), *output], config.draft.timeout_s)
    draft.replace(out)
    return out
