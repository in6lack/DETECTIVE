"""Подставной фильм: дело с раскадровкой, озвученное и готовое к черновику; отрисовщик и генератор — подставные."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
import yaml

from detective.errors import DetectiveError
from detective.graphics.storyboard import LIMITS
from detective.graphics.studio import Graphics
from fakes import NEXT, REPO, SCRIPT, Project, write

ABOUT = "Тёмная комната"
LONG = "Second scene begins right now, and it goes on for quite a while, longer than anybody here expected."
TEXT = SCRIPT.replace(NEXT, LONG)
BOARDS: dict[int, list[dict[str, Any]]] = {
    1: [
        {"name": "ann", "at": "start", "show": {"view": "title", "title": "One"}},
        {"name": "room", "at": {"remark": "A pause."}, "show": {"view": "picture", "picture": "room"}},
    ],
    2: [
        {
            "name": "list",
            "at": "start",
            "show": {"view": "inventory"},
            "cues": [{"at": "scene begins", "write": 1}],
            "must": ["стекло"],
        }
    ],
}


class FakeRenderer:
    """Каждый кадр и каждый ролик — ровного серого цвета, своего у каждого задания: то же задание с теми же картинками
    рисуется тем же цветом, в какой бы файл ни легло. ink сменили — тот же план рисуется иначе, как от правки кода.
    fail — отказать сразу, fail_after — после стольких роликов."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.drawn: list[str] = []  # подписи планов, чьи кадры или ролики нарисованы
        self.ink = "тушь"
        self.still: set[int] | None = None  # на этих кадрах от начала плана ink прежний: поправили только движение
        self.looks: list[str] = []  # что уже рисовали: место в списке — цвет
        self.calls = 0
        self.fail = False
        self.fail_after: int | None = None

    def draw(self, jobs: list[Path]) -> None:
        self.calls += 1
        if self.fail:
            raise DetectiveError("отрисовщик: видеокарта отказала")
        for job in (json.loads(file.read_text(encoding="utf-8")) for file in jobs):
            for shot in job["shots"]:
                missing = [still for still in shot["stills"] if not (self.root / still["file"]).is_file()]
                clip = shot["clip"] if shot["clip"] and not (self.root / shot["clip"]).is_file() else None
                if missing or clip:
                    self.drawn.append(shot["label"])
                for still in missing:
                    self._paint(still["file"], self._look(shot, still["frame"]), job, ["-frames:v", "1"])
                if clip:
                    if self.fail_after is not None and self.fail_after <= 0:
                        raise DetectiveError("отрисовщик: видеокарта отказала")
                    frames = ["-frames:v", str(shot["view"]["length"]), *job["encode"]]
                    self._paint(clip, self._look(shot, None), job, ["-r", str(job["frame"]["fps"]), *frames])
                    if self.fail_after is not None:
                        self.fail_after -= 1

    def _look(self, shot: dict[str, Any], frame: int | None) -> str:
        image = shot["view"].get("image")
        picture = None if image is None else (self.root / image).read_bytes().hex()
        ink = "тушь" if self.still is not None and frame in self.still else self.ink
        return json.dumps([ink, shot["label"], shot["view"], frame, picture])

    def _paint(self, name: str, look: str, job: dict[str, Any], args: list[str]) -> None:
        file = self.root / name
        if look not in self.looks:
            self.looks.append(look)
        shade = 30 + 35 * (self.looks.index(look) % 6)
        file.parent.mkdir(parents=True, exist_ok=True)
        size = f"{job['frame']['width']}x{job['frame']['height']}"
        color = f"color=c=0x{shade:02x}{shade:02x}{shade:02x}:s={size}"
        ffmpeg("-f", "lavfi", "-i", color, *args, "-y", str(file))


class FakeGenerator:
    """Каждая картинка — ровного цвета; fail — оборваться на половине, fail_coal — так же, но на проходе углём с этим
    номером."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, int]] = []  # описание и сид
        self.fail = False
        self.fail_coal: int | None = None
        self.steps: list[tuple[str, list[Path], str, int]] = []  # рисование по образцам: шаг, что подали, описание, сид
        self.strengths: list[float] = []  # с какой силой проходили углём

    def draw(self, prompt: str, seed: int, out: Path) -> None:
        self.asked.append((prompt, seed))
        self._paint(out, self.fail)

    def like(self, samples: Sequence[Path], prompt: str, seed: int, out: Path) -> None:
        self.steps.append(("like", list(samples), prompt, seed))
        self._paint(out, self.fail)

    def coal(self, base: Path, strength: float, prompt: str, seed: int, out: Path) -> None:
        assert base.is_file()
        self.strengths.append(strength)
        self.steps.append(("coal", [base], prompt, seed))
        passes = sum(step == "coal" for step, *_ in self.steps)
        self._paint(out, self.fail or passes == self.fail_coal)

    def _paint(self, out: Path, fail: bool) -> None:
        if fail:
            out.write_bytes(b"half")
            raise DetectiveError("генератор: видеокарта отказала")
        color = f"color=c=0x{40 * (len(self.asked) + len(self.steps)):02x}0000:s=64x32"
        ffmpeg("-f", "lavfi", "-i", color, "-frames:v", "1", "-y", str(out))


class Film(Project):
    """Проект с раскадровкой: озвучен и готов к черновику."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.renderer = FakeRenderer(root)
        self.generator = FakeGenerator()
        settings = yaml.safe_load((root / "tools/config.yaml").read_text(encoding="utf-8"))
        settings["graphics"]["frame"] |= {"width": 320, "height": 180}  # мельче — быстрее
        settings["graphics"]["draft"] |= {"height": 90, "preset": "ultrafast", "label_px": 6}
        settings["graphics"]["film"] |= {"preset": "ultrafast"}
        settings["graphics"]["shots"]["min_s"] = 0.4  # подставные реплики коротки
        write(root / "tools/config.yaml", yaml.safe_dump(settings, allow_unicode=True))
        for file in ("tools/graphics/page/page.js", "tools/graphics/page/views/inventory.js"):
            write(root / file, f"// {file}")
        self.evidence("glass", "// стекло")
        write(root / LIMITS, (REPO / LIMITS).read_text(encoding="utf-8"))
        write(root / "series/look.yaml", "{style: Ink., like: Same people., people: {lazar: a detective}}")
        self.pictures(room={"about": ABOUT})
        self.case("inventory.yaml", {1: {"text": "Glass", "evidence": "glass"}})
        for scene, shots in BOARDS.items():
            self.board(scene, shots)
        self.script(TEXT)
        self.studio.voice(None)

    def evidence(self, name: str, code: str, view: str = "{}") -> None:
        """Улика, которую рисует код: модуль и запись о виде."""
        items = self.root / "tools/graphics/page/evidence/items"
        write(items / f"{name}.json", view)
        write(items / f"{name}.js", f"import view from './{name}.json' with {{ type: 'json' }};\n{code}")

    def case(self, name: str, value: Any) -> None:
        write(self.root / "cases/c" / name, yaml.safe_dump(value, allow_unicode=True, sort_keys=False))

    def pictures(self, **entries: dict[str, Any]) -> None:
        self.case("pictures.yaml", entries)

    def board(self, scene: int, shots: list[dict[str, Any]]) -> None:
        self.case(f"shots/scene-{scene:02d}.yaml", shots)

    @property
    def graphics(self) -> Graphics:
        return Graphics(self.studio, lambda _: self.renderer, lambda _: self.generator, self.said.append)

    def job(self, scene: int) -> list[dict[str, Any]]:
        told = json.loads((self.root / f"out/c/film/scene-{scene:02d}.json").read_text(encoding="utf-8"))
        shots: list[dict[str, Any]] = told["shots"]
        return shots

    def redrawn(self) -> list[str]:
        """Планы, нарисованные следующим черновиком."""
        self.renderer.drawn.clear()
        self.graphics.draft(None)
        return self.renderer.drawn


def ffmpeg(*args: str) -> bytes:
    done = subprocess.run(["ffmpeg", "-v", "error", *args], stdin=subprocess.DEVNULL, capture_output=True, check=True)
    return done.stdout


def programs(root: Path, monkeypatch: pytest.MonkeyPatch, **bodies: str) -> None:
    """Подставные программы: каждая делает то, что велено."""
    for name, body in bodies.items():
        write(root / "bin" / name, f"#!/bin/sh\n{body}\n")
        (root / "bin" / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{root / 'bin'}:/usr/bin:/bin")
