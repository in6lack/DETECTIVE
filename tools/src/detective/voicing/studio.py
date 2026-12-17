"""Озвучка дела или загадки: что озвучено, что ещё нет, сколько это стоит, — сборка сцен и целого и проверка записи."""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from detective.config import Config, ShortsConfig, load
from detective.errors import DetectiveError
from detective.files import digest, fingerprint, write
from detective.sound.score import Delivery, Score, load_score
from detective.voicing.audio import Audio, Pcm, level
from detective.voicing.cast import Cast, check_cast, load_cast
from detective.voicing.check import Mismatch, verify
from detective.voicing.comparison import names_of
from detective.voicing.fragments import Fragment, Run, runs
from detective.voicing.montage import Countdown, Montage, SceneSound
from detective.voicing.recognition import Listener, Recognizer
from detective.voicing.script import Line, Scene, parse
from detective.voicing.service import Turn, VoiceService
from detective.voicing.takes import Take, Takes
from detective.voicing.timeline import timeline
from detective.work import find_work

SCRIPT = "SCRIPT-EN.md"
CONFIG = Path("tools/config.yaml")
EPISODE = "episode.mp3"
LOSSLESS = "episode.flac"  # та же серия без потерь: из неё звук чистовика, чтобы видео не сжимало его второй раз
TIMELINE = "timeline.json"
BUILD = "build"  # в файле времени — из чего собрана серия
HEARD = "heard"  # папка услышанного
PREVIEW_CHARS = 50  # сколько знаков первой реплики показывать у отрывка
CLOSING = "\"'”’)»"  # кавычки и скобки после знака вопроса

type Say = Callable[[str], None]


@dataclass(frozen=True)
class Estimate:
    fragments: int
    chars: int
    price: int  # знаков подписки, с запасом


class Studio:
    def __init__(
        self,
        root: Path,
        work: str,
        service: Callable[[Config], VoiceService],
        recognizer: Callable[[Config], Recognizer],
        say: Say,
    ) -> None:
        """work — дело или загадка, как их называют в командах: `01-london`, `shorts/01-broken-window`."""
        self.root = root
        self.work = find_work(root, work)
        self.folder = folder = self.work.folder
        script = folder / SCRIPT
        if not script.is_file():
            raise DetectiveError(f"нет сценария {script}")
        self.config = load(root / CONFIG, Config)
        self.scenes = parse(script.read_text(encoding="utf-8"), SCRIPT)
        self.cast = load_cast(root / "series", folder)
        check_cast(self.scenes, self.cast)
        self.score = load_score(folder)
        check_pauses(self.scenes, self.score.pauses)
        check_deliveries(self.scenes, self.score.lines)
        shorts = self.config.shorts if self.work.short else None
        check_timer(self.scenes, self.score, shorts)
        timer = self.score.timer
        countdown = Countdown(timer.start, timer.end, shorts.timer_s) if shorts and timer else None
        self.out = self.work.out
        self.takes = Takes(self.out / "takes", self.cast.model)
        self._audio = Audio(self.config.voicing.audio)
        self._montage = Montage(
            self.config.voicing,
            self._audio,
            self.cast,
            self.score.pauses,
            countdown,
            self.score.aloud_s,
            self.score.lines,
        )
        self._countdown = countdown
        self._make_service = service
        self._make_recognizer = recognizer
        self._service: VoiceService | None = None
        self._say = say

    # ------------------------------------------------------------------------------------------------- команды

    def voice(self, number: int | None) -> None:
        """Озвучить недостающее и собрать: сцену или, без номера, всю серию или загадку."""
        scenes = self._scenes(number)
        self._record(self._missing(scenes))
        sounds = [self._assemble(scene) for scene in scenes]
        for scene, sound in zip(scenes, sounds, strict=True):
            self._report(scene, sound)
        if number is not None:
            return
        starts = self._episode(sounds)
        length = clock(starts[-1] + len(sounds[-1].pcm) / self._audio.rate)
        self._say(f"{self.work.whole} — {length}, {self.out / EPISODE}")
        for scene, start in zip(scenes, starts, strict=True):
            self._say(f"  {clock(start)}  {scene.number}. {scene.title}")

    def check(self, number: int | None) -> None:
        """Реплики, где сказано не то, что написано (ФТ-6). Минуты — по файлу сцены или, без номера, по файлу серии."""
        scenes = self._scenes(number)
        if missing := self._missing(scenes):
            raise DetectiveError(f"озвучено не всё, нет отрывков {places(missing)}: сначала voice")
        sounds = [self._assemble(scene) for scene in scenes]
        starts = self._episode(sounds) if number is None else [0.0]
        recognizer, config = self._make_recognizer(self.config), self.config.voicing
        names = names_of(line.text for scene in self.scenes for line in scene.lines)
        lines = wrong = 0
        for scene, sound, start in zip(scenes, sounds, starts, strict=True):
            self._say(f"сцена {scene.number} «{scene.title}»")
            file = self.out / HEARD / f"scene-{scene.number:02d}.json"
            listener = Listener(recognizer, self._audio, config.recognition, file)
            found = verify(sound, self._audio.rate, listener, config.check, names)
            listener.save()
            for mismatch in found:
                self._tell(scene, mismatch, start)
            lines, wrong = lines + len(sound.lines), wrong + len(found)
        self._say(f"проверено реплик: {lines}, расхождений: {wrong}")

    def estimate(self, number: int | None) -> Estimate:
        """Сколько знаков уйдёт на недостающее."""
        return self._estimate(self._missing(self._scenes(number)))

    def remaining(self) -> int:
        return self._live().remaining()

    def retake(self, scene: int, number: int) -> None:
        """Другой дубль отрывка; прежние остаются."""
        self._record([self._fragment(scene, number)])
        self._reassemble(self._scene(scene))

    def choose(self, scene: int, number: int, take: int) -> None:
        """Вернуться к другому дублю отрывка."""
        self.takes.choose(self._turns(self._fragment(scene, number)), take)
        self._reassemble(self._scene(scene))

    def episode(self) -> dict[str, Any]:
        """Файл времени серии. Отказ, если он или звук — не от нынешних сценария, голосов, настроек и дублей: время
        и звук разошлись бы."""
        file = self.out / TIMELINE
        if not all(path.is_file() for path in (file, self.out / EPISODE, self.out / LOSSLESS)):
            raise DetectiveError(f"{self.work.whole} не собрана: сначала voice")
        told: dict[str, Any] = json.loads(file.read_text(encoding="utf-8"))
        if told.get(BUILD) != self._build():
            raise DetectiveError("звук и время реплик — не от нынешних сценария, голосов и дублей: сначала voice")
        return told

    # ------------------------------------------------------------------------------------------------ внутреннее

    def _record(self, wanted: list[Fragment]) -> None:
        """Записать отрывки. До первого платного запроса — оценка и запас (ФТ-5)."""
        if not wanted:
            return
        estimate = self._estimate(wanted)
        self._say(
            f"озвучиваю отрывков: {estimate.fragments}, знаков текста {estimate.chars}, уйдёт до {estimate.price} "
            f"знаков подписки"
        )
        spent = 0.0
        for index, fragment in enumerate(wanted):
            self._check_quota(wanted[index:])
            turns = self._turns(fragment)
            seed = self.takes.next_seed(turns)
            answer = self._live().dialogue(self.cast.model, turns, seed)
            take = self.takes.save(turns, answer, seed)
            spent += answer.charged or 0.0
            self._say(f"  {fragment.scene}.{fragment.number}  дубль {take}, списано {answer.charged or 0:g}")
        self._say(f"списано знаков: {spent:g}")

    def _check_quota(self, wanted: list[Fragment]) -> None:
        """Хватит ли знаков на оставшееся. Перед каждым вызовом: квоту тратит и MARKETING."""
        price, left = self._estimate(wanted).price, self.remaining()
        reserve = self.config.voicing.service.reserve
        if left - price < reserve:
            raise DetectiveError(f"не хватает знаков подписки: нужно до {price}, осталось {left}, а {reserve} — запас")

    def _reassemble(self, scene: Scene) -> None:
        """Собрать сцену после смены дубля; недостающее не докупать."""
        if missing := self._missing([scene]):
            self._say(f"сцена {scene.number} озвучена не вся (нет {places(missing)}), не собираю: сначала voice")
            return
        self._report(scene, self._assemble(scene))

    def _assemble(self, scene: Scene) -> SceneSound:
        takes: dict[int, Take] = {}
        for fragment in self._fragments(scene):
            take = self.takes.chosen(self._turns(fragment))
            if take is None:
                raise DetectiveError(f"отрывок {fragment.scene}.{fragment.number} не озвучен")
            takes[fragment.number] = take
        sound = self._montage.scene(scene, self._runs(scene), takes)
        self._audio.write(self._file(scene), sound.pcm)
        return sound

    def _episode(self, sounds: list[SceneSound]) -> list[float]:
        """Собрать серию и её файл времени; вернуть начало каждой сцены в секундах."""
        pcm, starts = self._montage.episode(sounds)
        rate = self._audio.rate
        self._audio.write(self.out / EPISODE, pcm)
        self._audio.write(self.out / LOSSLESS, pcm)
        length, pauses = len(pcm) / rate, self.score.pauses
        told = timeline(EPISODE, length, self.scenes, sounds, starts, rate, pauses) | {BUILD: self._build()}
        write(self.out / TIMELINE, json.dumps(told, ensure_ascii=False, indent=1).encode())
        return starts

    def _build(self) -> dict[str, str]:
        """Из чего собрана серия: отпечатки источников и самого звука."""
        voicing = self.config.voicing
        source = {
            "scenes": [source_of(scene) for scene in self.scenes],
            "cast": cast_of(self.cast),
            "settings": [
                voicing.audio.rate,
                voicing.audio.bitrate,
                voicing.cut.model_dump(),
                voicing.pauses.model_dump(),
                self.score.pauses,
                *([{"aloud_s": self.score.aloud_s}] if self.score.aloud_s is not None else []),
                *self._deliveries(),
                *([asdict(self._countdown)] if self._countdown else []),  # у дела серии его нет: её отпечаток прежний
            ],
            "takes": [
                [self.takes.folder(turns).name, self.takes.chosen_number(turns)]
                for turns in (self._turns(f) for scene in self.scenes for f in self._fragments(scene))
            ],
        }
        return {
            "source": fingerprint(source),
            "audio": digest(self.out / EPISODE),
            "lossless": digest(self.out / LOSSLESS),
        }

    def _deliveries(self) -> list[dict[str, Any]]:
        """Реплики со своим звуком — для отпечатка серии; нет их — нет и поля: отпечатки прежних серий те же."""
        lines = self.score.lines
        if not lines:
            return []
        wall = {"wall": self.config.voicing.wall.model_dump()} if any(own.wall for own in lines.values()) else {}
        return [{"lines": {text: own.model_dump() for text, own in lines.items()}} | wall]

    def _report(self, scene: Scene, sound: SceneSound) -> None:
        length = clock(len(sound.pcm) / self._audio.rate)
        self._say(f"сцена {scene.number} «{scene.title}» — {length}, {self._file(scene)}")
        for placed in sound.placed:
            first = placed.fragment.lines[0]
            self._say(
                f"  {scene.number}.{placed.fragment.number}  {clock(placed.start_s)}  дубль {placed.take}  "
                f"{'рассказ' if placed.fragment.narration else 'диалог'}  {first.role}: {first.text[:PREVIEW_CHARS]}"
            )
        told = ", ".join(f"{role} {db:.0f}" for role, db in self._levels(sound).items())
        self._say(f"  громкость ролей, дБ: {told}")
        if sound.cuts:
            self._say(f"  разрезов {len(sound.cuts)}, самый громкий {max(c.db for c in sound.cuts):.0f} дБ")

    def _levels(self, sound: SceneSound) -> dict[str, float]:
        """Громкость речи каждой роли сцены, от тихой к громкой: по ней ставят gain_db в voices.yaml. Реплики со своим
        звуком — мимо: крик за стеной о громкости роли не говорит."""
        rate, said = self._audio.rate, dict[str, list[Pcm]]()
        for line in (line for line in sound.lines if line.line.text not in self.score.lines):
            said.setdefault(line.line.role, []).append(sound.pcm[round(line.start_s * rate) : round(line.end_s * rate)])
        cut = self.config.voicing.cut
        levels = {role: level(np.concatenate(parts), rate, cut) for role, parts in said.items()}
        return dict(sorted(levels.items(), key=lambda told: told[1]))

    def _tell(self, scene: Scene, mismatch: Mismatch, start_s: float) -> None:
        spoken, line = mismatch.spoken, mismatch.spoken.line
        at = clock(start_s + spoken.start_s)
        self._say(f"  {at}  отрывок {scene.number}.{spoken.fragment}  {line.role}, строка сценария {line.at}")
        self._say(f"    написано: {line.text}")
        self._say(f"    услышано: {mismatch.heard}")
        self._say(f"    не сошлось: {', '.join(mismatch.words) or 'лишние слова'}")

    def _file(self, scene: Scene) -> Path:
        return self.out / f"scene-{scene.number:02d}.mp3"

    def _estimate(self, wanted: list[Fragment]) -> Estimate:
        chars = sum(len(turn.text) for f in wanted for turn in self._turns(f))
        return Estimate(len(wanted), chars, math.ceil(chars * self.config.voicing.service.char_price))

    def _missing(self, scenes: list[Scene]) -> list[Fragment]:
        """Отрывки без записи; одинаковые — один раз."""
        wanted: dict[Path, Fragment] = {}
        for fragment in (f for scene in scenes for f in self._fragments(scene)):
            turns = self._turns(fragment)
            if not self.takes.numbers(turns):
                wanted.setdefault(self.takes.folder(turns), fragment)
        return list(wanted.values())

    def _fragments(self, scene: Scene) -> list[Fragment]:
        return [fragment for run in self._runs(scene) for fragment in run.fragments]

    def _runs(self, scene: Scene) -> list[Run]:
        return runs(scene, self.cast, self.config.voicing.service.max_chars)

    def _fragment(self, scene: int, number: int) -> Fragment:
        found = self._fragments(self._scene(scene))
        if not 1 <= number <= len(found):
            raise DetectiveError(f"в сцене {scene} отрывков {len(found)}, отрывка {number} нет")
        return found[number - 1]

    def _scenes(self, number: int | None) -> list[Scene]:
        return self.scenes if number is None else [self._scene(number)]

    def _scene(self, number: int) -> Scene:
        if not 1 <= number <= len(self.scenes):
            raise DetectiveError(f"сцены {number} нет, в сценарии их {len(self.scenes)}")
        return self.scenes[number - 1]

    def _turns(self, fragment: Fragment) -> list[Turn]:
        return [self.cast.turn(line) for line in fragment.lines]

    def _live(self) -> VoiceService:
        if self._service is None:
            self._service = self._make_service(self.config)
        return self._service


def source_of(scene: Scene) -> dict[str, Any]:
    """Сцена для отпечатка серии. Пометок, как сказать, в ней нет: они уходят в сервис и уже вошли в имена папок
    дублей, а лишнее поле отняло бы отпечаток у серий, собранных до пометок."""
    told = asdict(scene)
    for line in told["lines"]:
        del line["direction"]
    return told


def cast_of(cast: Cast) -> dict[str, Any]:
    """Голоса для отпечатка серии. Громкость — только у ролей, которым она задана: серии, собранные до неё, остаются
    своими."""
    told = cast.model_dump()
    for voice in told["voices"].values():
        if not voice["gain_db"]:
            del voice["gain_db"]
    return told


def check_pauses(scenes: list[Scene], pauses: dict[str, float]) -> None:
    """Пауза в sound.yaml — только у ремарки сценария: опечатка иначе молча оставила бы ремарку без паузы."""
    remarks = {r for scene in scenes for r in (*scene.tail, *(r for line in scene.lines for r in line.remarks))}
    if unknown := sorted(set(pauses) - remarks):
        raise DetectiveError(f"в sound.yaml паузы у ремарок, которых нет в сценарии: {'; '.join(unknown)}")


def check_deliveries(scenes: list[Scene], lines: Mapping[str, Delivery]) -> None:
    """Свой звук — ровно у одной реплики: опечатка иначе молча оставила бы её как есть, а повтор задел бы чужую."""
    said = Counter(line.text for scene in scenes for line in scene.lines)
    for text in lines:
        if said[text] != 1:
            told = "такой реплики нет в сценарии" if not said[text] else "такая реплика в сценарии не одна"
            raise DetectiveError(f"в sound.yaml, lines: {told}: {text}")


def check_timer(scenes: list[Scene], score: Score, shorts: ShortsConfig | None) -> None:
    """Таймер загадки (US-1.2, ФТ-4): первая ремарка — после вопроса, её пауза — timer_s − nudge_s; за ней подгонялка
    сыщика и вторая ремарка в той же сцене, без других ремарок между ними; паузу второй досчитывает voice; после неё —
    ответ. shorts None — работа без таймера, дело серии."""
    if shorts is None:
        if score.timer is not None:
            raise DetectiveError("таймер в sound.yaml бывает только у короткой загадки")
        return
    timer = score.timer
    if timer is None:
        raise DetectiveError(
            "у загадки нет таймера: в sound.yaml нужен timer — start, ремарка после вопроса, и end, после подгонялки"
        )
    places = _remark_places(scenes)
    start, end = _only(places, timer.start), _only(places, timer.end)
    if not any(map(_is_question, start.asked)):
        said = f"«{start.asked[-1].text}» (строка {start.asked[-1].at})" if start.asked else "ни одной реплики"
        raise DetectiveError(f"таймер — не после вопроса: в его сцене до него вопроса нет, перед ним — {said}")
    if end.scene != start.scene or end.slot <= start.slot:
        raise DetectiveError(f"вторая ремарка таймера — не после подгонялки в той же сцене, что первая: {timer.end}")
    lines = scenes[start.scene].lines[start.slot : end.slot]
    if any(line.remarks for line in lines[1:]):
        raise DetectiveError("между ремарками таймера — другие ремарки: голос внутри таймера — только подгонялка")
    if len(lines) != 1:
        raise DetectiveError(f"голос внутри таймера — только подгонялка, а реплик {len(lines)}")
    if not end.answered:
        raise DetectiveError("после таймера нет ответа: вторая ремарка таймера — в конце сценария")
    wanted = shorts.timer_s - shorts.nudge_s
    pause = score.pauses.get(timer.start)
    if pause is None or not math.isclose(pause, wanted):
        told = "нет паузы" if pause is None else f"пауза {pause:g} с"
        raise DetectiveError(
            f"у первой ремарки таймера {told}, а нужна {wanted:g} с: таймер {shorts.timer_s:g} с, "
            f"подгонялка — за {shorts.nudge_s:g} с до конца"
        )
    if timer.end in score.pauses:
        raise DetectiveError(f"у второй ремарки таймера своя пауза в sound.yaml, а её досчитывает voice: {timer.end}")
    if rivals := [r for r in (*start.remarks, *end.remarks) if r not in (timer.start, timer.end) and r in score.pauses]:
        raise DetectiveError(f"у ремарок рядом с таймером своя пауза, она спорит с ним: {'; '.join(rivals)}")


@dataclass(frozen=True)
class RemarkPlace:
    """Ремарки, стоящие вместе: в какой сцене (номер по порядку) и перед какой её репликой — slot; slot, равный числу
    реплик, — конец сцены. asked — реплики перед ними в их сцене, у первых ремарок сцены — последняя реплика прежней;
    answered — есть ли реплика после них: её нет только после ремарок конца последней сцены."""

    scene: int
    slot: int
    remarks: tuple[str, ...]
    asked: tuple[Line, ...]
    answered: bool


def _remark_places(scenes: list[Scene]) -> list[RemarkPlace]:
    places: list[RemarkPlace] = []
    last: tuple[Line, ...] = ()
    for index, scene in enumerate(scenes):
        for number, line in enumerate(scene.lines):
            places.append(RemarkPlace(index, number, line.remarks, tuple(scene.lines[:number]) or last, True))
        last = tuple(scene.lines[-1:]) or last
        places.append(
            RemarkPlace(index, len(scene.lines), scene.tail, tuple(scene.lines) or last, index + 1 < len(scenes))
        )
    return places


def _only(places: list[RemarkPlace], remark: str) -> RemarkPlace:
    """Место ремарки таймера: она в сценарии ровно раз."""
    found = [place for place in places if remark in place.remarks]
    if not found:
        raise DetectiveError(f"ремарки таймера нет в сценарии: {remark}")
    if len(found) > 1 or found[0].remarks.count(remark) > 1:
        raise DetectiveError(f"ремарка таймера в сценарии не одна: {remark}")
    return found[0]


def _is_question(line: Line) -> bool:
    return line.text.rstrip(CLOSING).endswith("?")


def places(fragments: list[Fragment]) -> str:
    return ", ".join(f"{f.scene}.{f.number}" for f in fragments)


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"
