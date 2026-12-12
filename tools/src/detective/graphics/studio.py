"""Картинка дела: проверка раскадровки и черновик."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path

from detective.config import GraphicsConfig
from detective.errors import DetectiveError
from detective.files import write
from detective.graphics.draft import assemble, reel
from detective.graphics.episode import read_episode, said, stamp
from detective.graphics.jobs import Artist, Drawing
from detective.graphics.plans import Plan, ScenePlans, place
from detective.graphics.renderer import Renderer
from detective.graphics.storyboard import Inventory, Picture, load_storyboard
from detective.lock import exclusive
from detective.voicing.studio import EPISODE, Say, Studio

GPU_LOCK = Path("out/.gpu.lock")  # видеокарта одна на все дела
GPU_BUSY = "видеокарта занята другой работой канала"
PREVIEW_CHARS = 60  # сколько знаков слов показать у плана


class Graphics:
    def __init__(self, studio: Studio, renderer: Callable[[GraphicsConfig], Renderer], say: Say) -> None:
        self._studio = studio
        self._config = studio.config.graphics
        self._make_renderer = renderer
        self._say = say
        self._film = studio.out / "film"

    # ------------------------------------------------------------------------------------------------- команды

    def shots(self, number: int | None) -> None:
        """Планы со временем: раскадровка проверена, ничего не нарисовано."""
        scenes, artist = self._plans(number)
        for scene in scenes:
            self._report(scene, artist.drawings(scene))

    def draft(self, number: int | None) -> Path:
        """Черновик: неподвижные кадры с номерами под звук."""
        scenes, artist = self._plans(number)
        drawings = [artist.drawings(scene) for scene in scenes]
        self._draw(scenes, drawings, artist)
        out = self._film / ("draft.mp4" if number is None else f"draft-scene-{number:02d}.mp4")
        assemble(reel(scenes, drawings, self._config.frame.fps), self._studio.out / EPISODE, out, self._config)
        cards = sum(not drawing.complete for scene in drawings for drawing in scene)
        self._say(f"черновик — планов {sum(map(len, drawings))}, без картинки {cards}: {out}")
        return out

    # ------------------------------------------------------------------------------------------------ внутреннее

    def _plans(self, number: int | None) -> tuple[list[ScenePlans], Artist]:
        """Планы сцены или всей серии. Отказ, если раскадровка не сходится со сценарием или звук устарел."""
        episode = read_episode(self._studio.episode())
        known = [scene.number for scene in episode.scenes]
        if number is not None and number not in known:
            raise DetectiveError(f"сцены {number} нет, в сценарии их {len(known)}")
        wanted = known if number is None else [number]
        board = load_storyboard(self._studio.root, self._studio.folder, wanted)
        scenes = place(episode, board, self._config)
        return scenes, Artist(self._studio.root, self._studio.out, board, self._config)

    def _draw(self, scenes: list[ScenePlans], drawings: list[list[Drawing]], artist: Artist) -> None:
        """Нарисовать недостающие кадры и убрать те, что уже ни к чему."""
        jobs: list[Path] = []
        for scene, made in zip(scenes, drawings, strict=True):
            wanted = {still.file for drawing in made for still in drawing.stills}
            folder = artist.folder(scene.time.number)
            file = self._film / f"{folder.name}.json"
            self._film.mkdir(parents=True, exist_ok=True)
            write(file, json.dumps(artist.job(made), ensure_ascii=False, indent=1).encode())
            if not all(still.is_file() for still in wanted):
                jobs.append(file)
        if jobs:
            with exclusive(self._studio.root / GPU_LOCK, GPU_BUSY):
                self._make_renderer(self._config).draw(jobs)
        for scene, made in zip(scenes, drawings, strict=True):
            _keep(artist.folder(scene.time.number), {still.file for drawing in made for still in drawing.stills})

    def _report(self, scene: ScenePlans, drawings: list[Drawing]) -> None:
        fps = self._config.frame.fps
        half = 0.5 / fps  # граница плана — кадр, ближайший к слову: он бывает и чуть позже начала слова
        title = f"сцена {scene.time.number} «{scene.time.title}»"
        self._say(f"{title} — {stamp(scene.start / fps)}, планов {len(drawings)}")
        for drawing in drawings:
            plan, begin = drawing.plan, drawing.plan.start / fps
            lack = f"  [нет картинки {', '.join(drawing.missing)}]" if drawing.missing else ""
            self._say(
                f"  {plan.label:<6}{stamp(begin):>7} {plan.length / fps:5.1f} с  {what(plan)}{lack}  "
                f"{said(scene.time, begin - half, begin - half + plan.length / fps)[:PREVIEW_CHARS]}"
            )
            for event in plan.events:
                kind, value = event.cue.action
                red = "  КРАСНОЕ" if event.red else ""
                self._say(f"        {stamp(begin + event.start / fps):>7}  {kind} {value} — {event.cue.at}{red}")
        self._remarks(scene, drawings)

    def _remarks(self, scene: ScenePlans, drawings: list[Drawing]) -> None:
        """Что измеряет КУ-3: самый долгий кадр без перемен и сдвиг событий от слов."""
        fps, limits = self._config.frame.fps, self._config.shots
        changes = [plan.start + event.start for plan in scene.plans for event in plan.events]
        marks = sorted({*(plan.start for plan in scene.plans), *changes, scene.start + scene.length})
        longest, at = max(((after - before) / fps, before) for before, after in pairwise(marks))
        late = "" if longest <= limits.max_still_s else f" — дольше {limits.max_still_s:g} с"
        self._say(f"  самый долгий кадр без перемен — {longest:.1f} с на {stamp(at / fps)}{late}")
        for plan in scene.plans:
            for event in plan.events:
                if abs(event.cue.at.plus_s) > limits.max_shift_s:
                    self._say(f"  план {plan.label}: событие {event.cue.at} дальше {limits.max_shift_s:g} с от слов")


def what(plan: Plan) -> str:
    """План одной строкой."""
    show = plan.shot.show
    detail = show.picture if isinstance(show, Picture) else show.full if isinstance(show, Inventory) else None
    return f"{plan.shot.name}: {show.view}{f' {detail}' if detail else ''}"


def _keep(folder: Path, files: set[Path]) -> None:
    """Оставить в папке кадров только нужное."""
    wanted = {file.parent for file in files}
    for stale in folder.iterdir():
        if stale not in wanted:
            shutil.rmtree(stale)
