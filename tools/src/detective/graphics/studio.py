"""Картинка дела: проверка раскадровки, иллюстрации, черновик, сверка планов и чистовик."""

from __future__ import annotations

import json
import math
import re
import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from detective.config import GraphicsConfig, PictureConfig, Strict, work_graphics
from detective.errors import DetectiveError
from detective.files import digest, write
from detective.graphics import scenery, video
from detective.graphics.acceptance import Acceptance
from detective.graphics.cover import CoverJob, read_covers
from detective.graphics.draft import assemble, reel
from detective.graphics.episode import find, read_episode, stamp
from detective.graphics.faces import FacesJob, portraits
from detective.graphics.gallery import Gallery, Likeness
from detective.graphics.generator import Generator
from detective.graphics.jobs import CLIP, KEY_CHARS, Artist, Drawing
from detective.graphics.plans import FRAME_EPSILON, Plan, ScenePlans, heard, longest_still, place
from detective.graphics.renderer import Renderer
from detective.graphics.storyboard import Document, Inventory, Picture, Scene, Sheet, Storyboard, load_storyboard
from detective.graphics.subtitles import Title, subrip, titles
from detective.graphics.translation import translate
from detective.lock import exclusive
from detective.sound.layers import Layer, describe, layers
from detective.sound.mixer import Mixed, Mixer
from detective.sound.score import load_library
from detective.voicing.script import RUSSIAN, parse
from detective.voicing.studio import LOSSLESS, TIMELINE, Say, Studio, clock

FILM = "episode.mp4"  # чистовик серии
SUBTITLES = "episode.en.srt"  # английские субтитры серии, рядом с её чистовиком
RUSSIAN_SUBTITLES = "episode.ru.srt"  # русские, docs/ARCHIVE/TZ-subtitles-ru.md
SEAL = "episode.sound.json"  # отпечаток времени реплик, по которому сведён звук чистовика серии
RUSSIAN_SCRIPT = "SCRIPT-RU.md"  # русский текст серии, абзац в абзац с озвученным
COVER = "cover-{}.jpg"  # вариант обложки серии, рядом с её чистовиком
SCENES = "scenes"  # собранные картинки загадки — состояния её сцены — в out/
GPU_LOCK = Path("out/.gpu.lock")  # видеокарта одна на все дела
GPU_BUSY = "видеокарта занята другой работой канала"
PREVIEW_CHARS = 60  # сколько знаков слов показать у плана
STILL, TEMPORARY = "*.jpg", ".*.tmp*"  # кадр черновика; файл, запись которого оборвалась


class Seal(Strict):
    """Отпечаток чистовика серии: по какому времени реплик сведён его звук и с какой секунды серии он начинается.
    По нему субтитры собираются без пересборки ролика (`docs/ARCHIVE/TZ-subtitles-ru.md`, ФТ-5, ФТ-6)."""

    timeline: str
    offset_s: float


@dataclass(frozen=True)
class _Order:
    """Картинка, которую рисует генератор: куда, по какому описанию и, если по образцам, по каким."""

    name: str
    gallery: Gallery
    prompt: str
    likeness: Likeness | None


class Graphics:
    def __init__(
        self,
        studio: Studio,
        renderer: Callable[[GraphicsConfig], Renderer],
        generator: Callable[[PictureConfig], Generator],
        say: Say,
    ) -> None:
        self._studio = studio
        self._config = work_graphics(studio.config, studio.work.short)
        self._make_renderer = renderer
        self._make_generator = generator
        self._say = say
        self._film = studio.out / "film"
        self._acceptance = Acceptance(studio.folder)
        self._library = load_library(studio.root / studio.config.sound.library)
        self._mixer = Mixer(studio.root, studio.config, self._library)
        self._built: dict[str, tuple[Path, scenery.Assembled]] = {}  # собранные этой командой картинки загадки
        self._writing = False  # собранное пишут на диск только draft и film: они идут под замком работы
        self._book: scenery.Book | None = None  # сцена загадки

    # ------------------------------------------------------------------------------------------------- команды

    def shots(self, number: int | None) -> None:
        """Планы со временем: раскадровка проверена, ничего не нарисовано."""
        scenes, artist = self._plans(number)
        sounds = self._layers(scenes)
        for scene in scenes:
            self._report(scene, artist.drawings(scene))
            self._report_sounds([layer for layer in sounds if layer.scene == scene.time.number])
        if missing := self._mixer.missing(sounds):
            self._say(f"нет файлов звуков: {self._files(missing)}")

    def picture(self, names: list[str], takes: int | None) -> list[Path]:
        """Дубли иллюстраций — по словам или по образцам: прежние остаются, все вместе — на листе картинки. Сначала все
        основы по образцам, потом всё, что рисует наша модель: смена модели — минуты чтения с диска."""
        board, count = self._board_with(*names), takes or self._config.pictures.takes
        orders = [self._order(board, name) for name in dict.fromkeys(names)]
        sheets = []
        with exclusive(self._studio.root / GPU_LOCK, GPU_BUSY):
            generator = self._make_generator(self._config.pictures)
            try:
                bases = {}
                for order in orders:
                    if order.likeness is not None:
                        bases[order.name] = order.gallery.bases(generator, order.likeness, count)
                        self._say(f"{order.name} — основ {count}")
                for order in orders:
                    made: Iterator[int]
                    if order.likeness is None:
                        made = (order.gallery.add(generator, order.prompt) for _ in range(count))
                    else:
                        made = order.gallery.coal(generator, order.likeness, bases[order.name])
                    for take in made:
                        self._say(f"{order.name} — дубль {take}")
                    sheets.append(order.gallery.sheet())
                    self._say(f"лист дублей: {sheets[-1]}")
            finally:
                for order in orders:
                    order.gallery.clean()
        return sheets

    def _order(self, board: Storyboard, name: str) -> _Order:
        """Что нарисовать для картинки: описание и, если она по образцам, чем и по каким."""
        entry = board.pictures[name]
        if entry.draw is None:
            raise DetectiveError(f"у картинки {name} нет описания draw")
        prompt, likeness = board.look.prompt(entry.draw), None
        if entry.like:
            base = board.look.like_prompt(list(entry.like.values()), entry.draw)
            strength = self._config.pictures.like.coal.strength if entry.coal is None else entry.coal
            likeness = Likeness(self._samples(name, list(entry.like)), base, prompt, strength)
        return _Order(name, Gallery(self._studio.out, name, self._config), prompt, likeness)

    def _samples(self, name: str, samples: list[str]) -> dict[str, Path]:
        """Файлы образцов картинки: дубль этого дела или, с его именем впереди, другого."""
        if len(samples) > (most := self._config.pictures.like.samples_max):
            raise DetectiveError(
                f"у картинки {name} образцов {len(samples)}, а в видеокарту помещается {most}: "
                "нескольких людей соберите на одном листе без шва"
            )
        files = {}
        for sample in samples:
            *case, picture, take = sample.split("/")
            out = self._studio.out.with_name(case[0]) if case else self._studio.out
            files[sample] = Gallery(out, picture, self._config).file(int(take))
            if not files[sample].is_file():
                raise DetectiveError(f"у картинки {name} нет образца {sample}: {files[sample]}")
        return files

    def bring(self, name: str, source: Path, note: str) -> Path:
        """Дубль со стороны: файл в папке картинки или полный путь; встаёт следующим номером, как нарисованный."""
        self._board_with(name)
        gallery = Gallery(self._studio.out, name, self._config)
        self._say(f"{name} — дубль {gallery.bring(source, note)} из {source.name}")
        sheet = gallery.sheet()
        self._say(f"лист дублей: {sheet}")
        return sheet

    def faces(self, names: list[str]) -> list[Path]:
        """Листы лиц выбранных дублей: каждый овал крупно, до угля и после. Без имён — у всех картинок с овалами;
        рисуются только те, чей дубль или овалы сменились."""
        board = self._board_with(*names)
        jobs = []
        for name in names or sorted(board.pictures):
            entry = board.pictures[name]
            file = None if entry.take is None else Gallery(self._studio.out, name, self._config).file(entry.take)
            why = None
            if file is None or not file.is_file():
                why = "не выбран дубль — впишите take" if file is None else f"нет дубля {entry.take}: {file}"
            elif not isinstance(entry.faces, tuple):
                why = "не отмечены лица — впишите овалы в faces"
            if why is None:
                assert file is not None and isinstance(entry.faces, tuple)
                ovals = [face.model_dump(mode="json") for face in entry.faces]
                jobs.append(FacesJob(self._studio.root, file, ovals, self._config))
            elif names:
                raise DetectiveError(f"у картинки {name} {why}")
        if not jobs:
            raise DetectiveError("ни у одной картинки нет выбранного дубля с овалами лиц")
        if stale := [made for made in jobs if not made.sheet.is_file()]:
            for made in stale:
                write(made.file, json.dumps(made.job(), ensure_ascii=False, indent=1).encode())
            with exclusive(self._studio.root / GPU_LOCK, GPU_BUSY):
                self._make_renderer(self._config).draw([made.file for made in stale])
            for made in stale:
                made.assemble()
        for made in jobs:
            count = len(made.view["faces"])
            self._say(f"{made.name} — лиц {count}{'' if made in stale else ', лист прежний'}: {made.sheet}")
        return [made.sheet for made in jobs]

    def accept(self, name: str) -> None:
        """Отметить план сверенным: name — сцена и номер или имя плана, «4.3» или «4.hall»."""
        number, _, wanted = name.partition(".")
        if not number.isdigit() or not wanted:
            raise DetectiveError(f"{name} — не план: нужны сцена и номер или имя, 4.3 или 4.hall")
        (scene,), artist = self._plans(int(number))
        drawings = artist.drawings(scene)
        # Имя бывает и числом: «4.2» — сначала второй план, как его зовёт черновик, и только потом план по имени «2».
        found = [d for d in drawings if wanted == str(d.plan.number)]
        found = found or [d for d in drawings if wanted == d.plan.shot.name]
        if not found:
            raise DetectiveError(f"плана {wanted} в сцене {number} нет, есть: {', '.join(map(_title, drawings))}")
        drawing = found[0]
        plan, words = drawing.plan, heard(scene, drawing.plan, self._config.frame.fps)
        if not drawing.complete:
            raise DetectiveError(f"план {_title(drawing)} ещё не нарисован: сверять нечего")
        if not all(file.is_file() for file in drawing.files):
            raise DetectiveError(f"у плана {_title(drawing)} нет свежих кадров: сначала draft")
        if unseen := self._unseen(drawing):
            raise DetectiveError(
                f"у плана {_title(drawing)} лица не проверены крупно, {', '.join(unseen)}: сначала faces"
            )
        self._acceptance.mark(drawing, words)
        self._say(f"сверен план {_title(drawing)}")
        self._say(f"  звучит: {words or '—'}")
        self._say(f"  обязано быть: {'; '.join(plan.shot.must) or '—'}")
        self._say(f"  быть не может: {'; '.join(plan.shot.never) or '—'}")
        for file in sorted(drawing.checked):
            self._say(f"  {file}")

    def draft(self, number: int | None) -> Path:
        """Черновик: неподвижные кадры с номерами под звук."""
        self._writing = True
        scenes, artist = self._plans(number)
        drawings = [artist.drawings(scene) for scene in scenes]
        mixed, sound = self._mix(scenes, self._layers(scenes), number)
        self._draw(scenes, drawings, artist)
        renewed = sum(
            self._acceptance.renew(drawing, heard(scene, drawing.plan, self._config.frame.fps))
            for scene, made in zip(scenes, drawings, strict=True)
            for drawing in made
        )
        out = self._film / ("draft.mp4" if number is None else f"draft-scene-{number:02d}.mp4")
        assemble(reel(scenes, drawings, self._config.frame.fps), sound, out, self._config)
        cards = sum(not drawing.complete for scene in drawings for drawing in scene)
        accepted = sum(
            self._accepted(scene, drawing) for scene, made in zip(scenes, drawings, strict=True) for drawing in made
        )
        self._say(f"черновик — планов {sum(map(len, drawings))}, без картинки {cards}, сверено {accepted}: {out}")
        if renewed:
            self._say(f"  нарисованы другим кодом, а кадры те же — отметка осталась: планов {renewed}")
        self._report_mix(mixed)
        return out

    def film(self, number: int | None) -> Path:
        """Чистовик сцены или серии: ролики планов со звуком без потерь и громкостью для YouTube. Вместе с чистовиком
        всей серии — её английские субтитры и отпечаток времени реплик, по которому сведён звук (ФТ-4; ФТ-6
        `docs/ARCHIVE/TZ-subtitles-ru.md`); у сцены и у загадки их нет. Русские собирает subtitles."""
        self._writing = True
        scenes, artist = self._plans(number)
        drawings = [artist.drawings(scene) for scene in scenes]
        sounds = self._layers(scenes)
        self._check_ready(scenes, drawings, sounds)
        if self._studio.work.short and number is None:
            self._check_length(scenes)
        shown = self._titles(scenes) if number is None and not self._studio.work.short else None
        mixed, sound = self._mix(scenes, sounds, number)
        self._check_music(mixed)
        self._draw(scenes, drawings, artist, film=True)
        out = self._film / (FILM if number is None else f"scene-{number:02d}.mp4")
        clips = [drawing.clip for made in drawings for drawing in made]
        length = sum(scene.length for scene in scenes)
        made = video.assemble(clips, sound, length, out, self._config)
        self._say(
            f"чистовик — планов {len(clips)}, {clock(length / self._config.frame.fps)}, "
            f"громкость {made.lufs:.1f} LUFS, пик {made.peak_db:.1f} дБ: {out}"
        )
        self._report_mix(mixed)
        if shown is not None:
            subtitles = self._film / SUBTITLES
            write(subtitles, subrip(shown))
            self._say(f"субтитры — титров {len(shown)}: {subtitles}")
            self._seal(scenes)
        return out

    def subtitles(self) -> list[Path]:
        """Английские и русские субтитры серии по времени реплик, с которым собран её чистовик, — без пересборки ролика
        (`docs/ARCHIVE/TZ-subtitles-ru.md`, US-1). Файлы пишутся, только когда собраны оба: отказ не оставляет
        ни одного."""
        if self._studio.work.short:
            raise DetectiveError("субтитры — только у серии")
        sealed = _sealed(self._film / SEAL)
        if sealed is None or not (self._film / FILM).is_file():
            raise DetectiveError("у серии нет чистовика с отпечатком звука: сначала film")
        told = self._studio.episode()
        if digest(self._studio.out / TIMELINE) != sealed.timeline:
            raise DetectiveError("чистовик собран по другому звуку: сначала film")
        episode, config = read_episode(told), self._studio.config.release.subtitles
        english = titles(episode, config.en, sealed.offset_s)
        script = self._studio.folder / RUSSIAN_SCRIPT
        russian = None
        if script.is_file():
            scenes = parse(script.read_text(encoding="utf-8"), RUSSIAN_SCRIPT, RUSSIAN)
            russian = titles(
                translate(episode, self._studio.scenes, scenes, RUSSIAN_SCRIPT), config.ru, sealed.offset_s
            )
        made = [self._film / SUBTITLES]
        write(made[0], subrip(english))
        self._say(f"английские субтитры — титров {len(english)}: {made[0]}")
        if russian is None:
            self._say(f"русского текста нет: {script}")
            (self._film / RUSSIAN_SUBTITLES).unlink(missing_ok=True)  # без текста прежние русские титры ни к чему
            return made
        made.append(self._film / RUSSIAN_SUBTITLES)
        write(made[1], subrip(russian))
        self._say(f"русские субтитры — титров {len(russian)}: {made[1]}")
        self._say("самые плотные русские титры, знаков в секунду:")
        for title in sorted(russian, key=_density, reverse=True)[: config.dense]:
            self._say(f"  {stamp(title.start_s)}  {_density(title):.0f}  {' / '.join(title.lines)}")
        return made

    def cover(self) -> list[Path]:
        """Три варианта обложки серии, названные в cover.yaml дела, и заголовок к каждому (US-2)."""
        if self._studio.work.short:
            raise DetectiveError("обложка — только у серии: Shorts в ленте обложку не показывают")
        board = load_storyboard(self._studio.root, self._studio.folder, [])
        covers = read_covers(self._studio.folder, board.pictures)
        limits = self._studio.config.release.cover
        made = {
            variant: CoverJob(
                self._studio.root,
                self._studio.out,
                variant,
                cover,
                board.pictures[cover.picture],
                self._config,
                limits,
            )
            for variant, cover in covers.items()
        }
        folder = self._film / "cover"
        if shots := [cover.shot() for cover in made.values() if not cover.still.is_file()]:
            folder.mkdir(parents=True, exist_ok=True)
            job = folder / "cover.json"
            told = {"frame": self._config.frame.model_dump(), "encode": [], "shots": shots}
            write(job, json.dumps(told, ensure_ascii=False, indent=1).encode())
            with exclusive(self._studio.root / GPU_LOCK, GPU_BUSY):
                self._make_renderer(self._config).draw([job])
        stills = {cover.still for cover in made.values()}
        for old in folder.glob(STILL):
            if old not in stills:
                old.unlink()
        outs = []
        for variant, cover in covers.items():
            out = self._film / COVER.format(variant)
            write(out, made[variant].still.read_bytes())
            self._say(f"обложка {variant} — {cover.picture}; заголовок «{cover.title}»: {out}")
            outs.append(out)
        return outs

    # ------------------------------------------------------------------------------------------------ внутреннее

    def _unseen(self, drawing: Drawing) -> list[str]:
        """Картинки плана с овалами, для которых нет листа лиц: овалы не проверены или остались от другого дубля."""
        root = self._studio.root
        jobs = [FacesJob(root, root / image, faces, self._config) for image, faces in portraits(drawing.view)]
        return sorted({job.name for job in jobs if not job.sheet.is_file()})

    def _board_with(self, *names: str) -> Storyboard:
        """Раскадровка с иллюстрациями names. У загадки иллюстраций генератора нет: её картинки рисует код."""
        if self._studio.work.short:
            raise DetectiveError("картинки загадки рисует код, а не генератор: picture и faces — только для дела")
        board = load_storyboard(self._studio.root, self._studio.folder, [])
        for name in names:
            if name not in board.pictures:
                raise DetectiveError(f"нет картинки {name}, есть: {', '.join(sorted(board.pictures)) or 'ни одной'}")
        return board

    def _plans(self, number: int | None) -> tuple[list[ScenePlans], Artist]:
        """Планы сцены или всей серии. Отказ, если раскадровка не сходится со сценарием или звук устарел."""
        episode = read_episode(self._studio.episode())
        known = [scene.number for scene in episode.scenes]
        if number is not None and number not in known:
            raise DetectiveError(f"сцены {number} нет, в сценарии их {len(known)}")
        wanted = known if number is None else [number]
        short = self._studio.work.short
        # Загадка проверяется вся, какую бы сцену ни рисовали: сводке нужен ответ всех сцен, и где она стоит, видно
        # только по всей загадке (US-4) — план сводки с --scene тот же, что в черновике всей загадки.
        board = load_storyboard(self._studio.root, self._studio.folder, known if short else wanted, short)
        shorts = self._studio.config.shorts if short else None
        timer = self._studio.score.timer
        placed = place(episode, board, self._config, shorts, timer)
        scenes = [scene for scene in placed if scene.time.number in wanted]
        self._book = board.scene
        return scenes, Artist(
            self._studio.root,
            self._studio.out,
            board,
            self._config,
            self._assemble,
            tick_s=self._studio.config.sound.clock_period_s,
            shorts=shorts,
        )

    def _assemble(self, name: str, state: str) -> tuple[Path, scenery.Assembled]:
        """Картинка загадки — состояние её сцены, собранное для страницы: силуэты подставлены, красное проверено
        (ФТ-3, ФТ-5). В имени — отпечаток содержимого. shots идёт без замка и ничего не пишет; draft и film пишут под
        замком работы и убирают прежние версии."""
        if name not in self._built:
            shorts = self._studio.config.shorts
            assert self._book is not None  # иначе раскадровка не прошла бы проверку
            made = scenery.assemble(self._book, state, self._studio.root / shorts.parts, shorts)
            file = self._studio.out / SCENES / f"{name}-{made.digest[:KEY_CHARS]}.json"
            self._built[name] = (file, made)
        file, made = self._built[name]
        if self._writing and not file.is_file():
            file.parent.mkdir(parents=True, exist_ok=True)
            write(file, made.data)
        return file, made

    def _tidy_built(self) -> None:
        """Убрать прежние версии собранных картинок: их отпечатки уже не нужны ни одному плану."""
        for name, (file, _) in self._built.items():
            version = re.compile(rf"{re.escape(name)}-[0-9a-f]{{{KEY_CHARS}}}\.json")
            for old in file.parent.glob(f"{name}-*.json"):
                if old != file and version.fullmatch(old.name):
                    old.unlink()

    def _check_length(self, scenes: list[ScenePlans]) -> None:
        """Загадка целиком — не длиннее предела Shorts (КУ-2): проверяется до рисования роликов."""
        fps, limit = self._config.frame.fps, self._studio.config.shorts.max_s
        length = sum(scene.length for scene in scenes)
        if length > math.floor(limit * fps + FRAME_EPSILON):
            raise DetectiveError(f"загадка длится {length / fps:.2f} с — дольше предела Shorts {limit:g} с")

    def _check_music(self, mixed: Mixed) -> None:
        """Музыка под речью не тише голоса на положенное — слов не разобрать (US-5.1). Меряется сведение целиком: два
        слоя музыки, каждый по правилу, вместе бывают громче."""
        least = self._studio.config.sound.min_under_db
        if mixed.under_db is not None and mixed.under_db < least:
            raise DetectiveError(
                f"музыка под речью тише голоса на {mixed.under_db:.1f} дБ, нужно хотя бы {least:g}: убавьте under или "
                "level в sound.yaml"
            )

    def _check_ready(self, scenes: list[ScenePlans], drawings: list[list[Drawing]], sounds: list[Layer]) -> None:
        """В чистовик идут только нарисованные и сверенные планы (ФТ-11) и только со всеми звуками."""
        problems = []
        if missing := self._mixer.missing(sounds):
            problems.append(f"нет файлов звуков: {self._files(missing)}")
        for scene, made in zip(scenes, drawings, strict=True):
            for drawing in made:
                if drawing.missing:
                    problems.append(f"план {_title(drawing)}: нет картинки {', '.join(drawing.missing)}")
                elif not self._accepted(scene, drawing):
                    problems.append(f"план {_title(drawing)}: не сверен — draft, затем accept")
        if problems:
            raise DetectiveError("чистовик не собрать:\n  " + "\n  ".join(problems))

    def _draw(
        self, scenes: list[ScenePlans], drawings: list[list[Drawing]], artist: Artist, film: bool = False
    ) -> None:
        """Нарисовать недостающее — кадры черновика или ролики чистовика — и убрать то, что уже ни к чему."""
        jobs: list[Path] = []
        self._film.mkdir(parents=True, exist_ok=True)
        for scene, made in zip(scenes, drawings, strict=True):
            folder = artist.folder(scene.time.number)
            file = self._film / f"{folder.name}{'.film' if film else ''}.json"
            job = artist.clips(made) if film else artist.job(made)
            write(file, json.dumps(job, ensure_ascii=False, indent=1).encode())
            if not all(path.is_file() for path in _wanted(made, film)):
                jobs.append(file)
        if jobs:
            with exclusive(self._studio.root / GPU_LOCK, GPU_BUSY):
                self._make_renderer(self._config).draw(jobs)
        for scene, made in zip(scenes, drawings, strict=True):
            _keep(artist.folder(scene.time.number), _wanted(made, film), f"{CLIP}*.mp4" if film else STILL)
        self._tidy_built()

    def _titles(self, scenes: list[ScenePlans]) -> list[Title]:
        """Титры серии от начала ролика. Собираются до роликов планов: реплика, не влезающая в титры, остановит film
        сразу, а не после получаса рисования."""
        episode = read_episode(self._studio.episode())
        return titles(episode, self._studio.config.release.subtitles.en, self._offset(scenes))

    def _offset(self, scenes: list[ScenePlans]) -> float:
        """С какой секунды серии начинается ролик."""
        return scenes[0].start / self._config.frame.fps

    def _seal(self, scenes: list[ScenePlans]) -> None:
        """Отпечаток звука чистовика серии. Русские субтитры от другого звука разошлись бы с роликом — они убираются,
        пока subtitles не соберёт их заново."""
        seal = Seal(timeline=digest(self._studio.out / TIMELINE), offset_s=self._offset(scenes))
        file, russian = self._film / SEAL, self._film / RUSSIAN_SUBTITLES
        changed = _sealed(file) != seal
        write(file, seal.model_dump_json().encode())
        if changed and russian.is_file():
            russian.unlink()
            self._say("русские субтитры — от прежнего звука, убраны: собрать заново — subtitles")

    def _layers(self, scenes: list[ScenePlans]) -> list[Layer]:
        """Звуки сцен на своих местах; отказ, если sound.yaml не сходится со сценарием."""
        episode = read_episode(self._studio.episode())
        config = self._studio.config
        rate, fps = config.voicing.audio.rate, self._config.frame.fps
        return layers(episode, scenes, self._studio.score, self._library, config.sound, rate, fps)

    def _mix(self, scenes: list[ScenePlans], sounds: list[Layer], number: int | None) -> tuple[Mixed, Path]:
        """Свести звук ровно на кадры сцен: голоса, шумы и музыку."""
        rate, fps = self._studio.config.voicing.audio.rate, self._config.frame.fps
        start, stop = scenes[0].start, scenes[-1].start + scenes[-1].length
        out = self._film / ("sound.flac" if number is None else f"sound-scene-{number:02d}.flac")
        episode = read_episode(self._studio.episode())
        first, last = (round(frame * rate / fps) for frame in (start, stop))
        return self._mixer.mix(episode, self._studio.out / LOSSLESS, sounds, first, last, out), out

    def _files(self, names: list[str]) -> str:
        return ", ".join(f"{name} ({self._mixer.file(name).relative_to(self._studio.root)})" for name in names)

    def _report_sounds(self, sounds: list[Layer]) -> None:
        rate = self._studio.config.voicing.audio.rate
        for layer in sounds:
            if not layer.event:
                self._say(f"  звук {describe(layer, rate)}")

    def _report_mix(self, mixed: Mixed) -> None:
        sound = self._studio.config.sound
        if mixed.missing:
            self._say(f"  без звуков, их файлов нет: {self._files(list(mixed.missing))}")
        if mixed.under_db is not None:
            low = "" if mixed.under_db >= sound.min_under_db else f" — меньше {sound.min_under_db:g}"
            self._say(f"  музыка под речью тише голоса на {mixed.under_db:.1f} дБ{low}")
        if round(mixed.quieter_db, 1):
            self._say(f"  сведение убавлено на {mixed.quieter_db:.1f} дБ: пик выходил за {sound.ceiling_db:g} дБ")

    def _accepted(self, scene: ScenePlans, drawing: Drawing) -> bool:
        return self._acceptance.has(drawing, heard(scene, drawing.plan, self._config.frame.fps))

    def _report(self, scene: ScenePlans, drawings: list[Drawing]) -> None:
        fps = self._config.frame.fps
        title = f"сцена {scene.time.number} «{scene.time.title}»"
        self._say(f"{title} — {stamp(scene.start / fps)}, планов {len(drawings)}")
        for drawing in drawings:
            plan, begin = drawing.plan, drawing.plan.start / fps
            lack = f"  [нет картинки {', '.join(drawing.missing)}]" if drawing.missing else ""
            if drawing.complete and not self._accepted(scene, drawing):
                lack += "  [не сверен]"
            self._say(
                f"  {plan.label:<6}{stamp(begin):>7} {plan.length / fps:5.1f} с  {what(plan)}{lack}  "
                f"{heard(scene, plan, fps)[:PREVIEW_CHARS]}"
            )
            show = plan.shot.show
            if isinstance(show, Sheet) and show.threads:
                self._say(f"        {'с начала':>7}  нити к {', '.join(show.threads)}  КРАСНОЕ")
            for event in plan.events:
                kind, value = event.cue.action
                red = "  КРАСНОЕ" if event.red else ""
                told = kind if value is True else f"{kind} {value}"
                until = "" if event.cue.to is None else f" – {event.cue.to}"
                if kind == "circle" and isinstance(show, Scene):  # КУ-4: насколько обводка позже слова
                    word = find(scene.time, event.cue.at).start_s - event.cue.at.plus_s
                    until += f", через {(plan.start + event.start) / fps - word:.2f} с после слова"
                self._say(f"        {stamp(begin + event.start / fps):>7}  {told} — {event.cue.at}{until}{red}")
            cut = drawing.view.get("summary", {}).get("section")
            for line in [] if cut is None else cut["sights"]:  # разрез сводки: линии взгляда по очереди
                start, end = (begin + line[edge] / fps for edge in ("start", "end"))
                ended = "проходит" if line["stop"] is None else f"обрывается у {line['stop']}"
                self._say(f"        {stamp(start):>7}  линия взгляда {line['who']} — {ended}, до {stamp(end)}")
            if plan.summary is not None and plan.summary[1] > plan.summary[0]:
                start, end = (begin + frame / fps for frame in plan.summary)
                self._say(f"        {stamp(start):>7}  обводки сводки — до {stamp(end)}  КРАСНОЕ")
        self._remarks(scene, drawings)

    def _remarks(self, scene: ScenePlans, drawings: list[Drawing]) -> None:
        """Что измеряет КУ-3: самый долгий кадр без перемен и сдвиг событий от слов."""
        fps, limits = self._config.frame.fps, self._config.shots
        frames, at = longest_still(scene)
        longest = frames / fps
        late = "" if longest <= limits.max_still_s else f" — дольше {limits.max_still_s:g} с"
        self._say(f"  самый долгий кадр без перемен — {longest:.1f} с на {stamp(at / fps)}{late}")
        for plan in scene.plans:
            for event in plan.events:  # бумага сводки — не улика: её время — когда встала камера, а не слово
                if event.cue.paper is None and abs(event.cue.at.plus_s) > limits.max_shift_s:
                    self._say(f"  план {plan.label}: событие {event.cue.at} дальше {limits.max_shift_s:g} с от слов")


def what(plan: Plan) -> str:
    """План одной строкой."""
    show = plan.shot.show
    match show:
        case Picture() | Scene():
            detail: str | None = show.picture
        case Inventory():
            detail = show.full
        case Document():
            detail = show.document
        case Sheet():
            detail = None if show.close is None else f"крупно {show.close}"
        case _:
            detail = None
    return f"{plan.shot.name}: {show.view}{f' {detail}' if detail else ''}"


def _title(drawing: Drawing) -> str:
    return f"{drawing.plan.label} {drawing.plan.shot.name}"


def _wanted(drawings: list[Drawing], film: bool) -> set[Path]:
    """Что нарисовать: ролики чистовика или кадры черновика."""
    return {drawing.clip for drawing in drawings} if film else {file for drawing in drawings for file in drawing.files}


def _keep(folder: Path, files: set[Path], kind: str) -> None:
    """Оставить в папке сцены только нужное: папки нужных планов, а в них — нужные файлы вида kind и ни одного
    оборванного. Кадры черновика и ролики чистовика лежат в одних папках, и каждая команда чистит только своё."""
    wanted = {file.parent for file in files}
    for stale in folder.iterdir():
        if stale in wanted:
            continue
        if stale.is_dir():
            shutil.rmtree(stale)
        else:
            stale.unlink()  # Windows кладёт сюда свои Thumbs.db
    for plan in wanted:
        for stale in [*plan.glob(kind), *plan.glob(TEMPORARY)]:
            if stale not in files:
                stale.unlink()


def _sealed(file: Path) -> Seal | None:
    """Отпечаток чистовика; None — его нет или он не читается: тогда чистовик не годится в основу субтитров."""
    try:
        return Seal.model_validate_json(file.read_bytes())
    except (FileNotFoundError, ValidationError):
        return None


def _density(title: Title) -> float:
    """Знаков в секунду: чем больше, тем труднее успеть прочесть."""
    return len(" ".join(title.lines)) / (title.end_s - title.start_s)
