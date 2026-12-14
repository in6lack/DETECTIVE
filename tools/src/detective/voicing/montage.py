"""Сборка: дубли отрывков — в звук сцены, сцены — в серию. Заодно — когда звучит каждая реплика и слово (ФТ-7)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np

from detective.config import PauseConfig, VoicingConfig
from detective.errors import DetectiveError
from detective.voicing.audio import Audio, Cut, Pcm, quiet_cut, sounding, widened
from detective.voicing.cast import Cast
from detective.voicing.fragments import Fragment, Run
from detective.voicing.script import Scene
from detective.voicing.takes import Take
from detective.voicing.timing import WORD, Mark, SpokenLine, Stretch, Timing

NEXT_SENTENCE = re.compile(r"[.?!…][\"'”’)]*\s+(?=[\"'“‘(]?[A-Z0-9])")  # конец фразы внутри абзаца


@dataclass(frozen=True)
class Placed:
    """Отрывок в собранной сцене."""

    fragment: Fragment
    take: int
    start_s: float


@dataclass
class SceneSound:
    pcm: Pcm
    placed: list[Placed] = field(default_factory=list)
    cuts: list[Cut] = field(default_factory=list)
    lines: list[SpokenLine] = field(default_factory=list)


@dataclass(frozen=True)
class Countdown:
    """Таймер загадки: отсчёт идёт от начала ремарки start ровно seconds; паузу ремарки end сборка досчитывает так,
    чтобы на её конце отсчёт кончился (`docs/TZ/shorts.md`, ФТ-4)."""

    start: str
    end: str
    seconds: float


@dataclass(frozen=True)
class Span:
    """Абзацы отрывка, которые в заходе стоят подряд: с first по last включительно."""

    fragment: Fragment
    first: int
    last: int


@dataclass(frozen=True)
class Piece:
    """Кусок записи: с какого отсчёта, сколько тишины перед ним, какой темп."""

    at: int
    silence_s: float
    tempo: float


class Reel:
    """Лента: куски звука подряд."""

    def __init__(self) -> None:
        self._pieces: list[Pcm] = [np.zeros(0, np.float32)]
        self.length = 0

    def add(self, pcm: Pcm) -> None:
        self._pieces.append(pcm)
        self.length += len(pcm)

    @property
    def pcm(self) -> Pcm:
        return np.concatenate(self._pieces)


class Montage:
    def __init__(
        self,
        config: VoicingConfig,
        audio: Audio,
        cast: Cast,
        remarks: Mapping[str, float],
        countdown: Countdown | None = None,
    ) -> None:
        """remarks — ремарки со своей паузой, в секундах: действуют и на краю сцены; countdown — таймер загадки."""
        self._config = config
        self._audio = audio
        self._cast = cast
        self._remarks = remarks
        self._countdown = countdown

    def scene(self, scene: Scene, runs: list[Run], takes: Mapping[int, Take]) -> SceneSound:
        """takes — дубль каждого отрывка по его номеру."""
        pauses, rate = self._config.pauses, self._audio.rate
        reel = Reel()
        placed: list[Placed] = []
        cuts: list[Cut] = []
        lines: list[SpokenLine] = []
        sounds = {number: self._audio.read(take.audio) for number, take in takes.items()}
        countdown = self._countdown
        since: float | None = None  # где в сцене начался отсчёт таймера, с
        for index, run in enumerate(runs):
            if countdown is not None and countdown.start in run.remarks:
                since = lines[-1].end_s if lines else 0.0  # ремарка — от конца прежней реплики, как в timeline.json
            if countdown is not None and countdown.end in run.remarks:
                pause = _rest(countdown, since, reel.length / rate)
            else:
                pause = _before(run, index == 0, pauses, self._remarks)
            reel.add(self._audio.silence(pause))
            previous: Fragment | None = None
            for span in spans(run):
                fragment = span.fragment
                if previous is not None:
                    reel.add(self._audio.silence(_between(previous, fragment, pauses)))
                take = takes[fragment.number]
                if span.first == 0:
                    placed.append(Placed(fragment, take.number, reel.length / rate))
                pcm, made, spoken = self._span(span, take, sounds[fragment.number])
                lines += [line.later(reel.length / rate) for line in spoken]
                reel.add(pcm)
                cuts += made
                previous = fragment
        if countdown is not None and countdown.end in scene.tail:
            tail = _rest(countdown, since, reel.length / rate)
        else:
            tail = _own_pause(scene.tail, self._remarks) or 0.0
        reel.add(self._audio.silence(tail))
        return SceneSound(reel.pcm, placed, cuts, lines)

    def episode(self, scenes: list[SceneSound]) -> tuple[Pcm, list[float]]:
        """Звук серии и начало каждой сцены в секундах."""
        reel = Reel()
        starts: list[float] = []
        for index, sound in enumerate(scenes):
            if index:
                reel.add(self._audio.silence(self._config.pauses.scene_s))
            starts.append(reel.length / self._audio.rate)
            reel.add(sound.pcm)
        return reel.pcm, starts

    def _span(self, span: Span, take: Take, pcm: Pcm) -> tuple[Pcm, list[Cut], list[SpokenLine]]:
        """Звук абзацев: темп ролей и паузы рассказа внесены, тишина по краям убрана; и время слов в этом звуке."""
        fragment, narration = span.fragment, span.fragment.narration
        lines = fragment.lines
        cuts: list[Cut] = []
        marks: list[Mark] = []

        def line_cut(index: int) -> int:
            cut = self._pause(fragment, take, pcm, index)
            if cut is None:
                raise self._no_silence(fragment, take, index)
            cuts.append(cut)
            return cut.at

        start = line_cut(span.first) if span.first else 0
        end = line_cut(span.last + 1) if span.last + 1 < len(lines) else len(pcm)
        pieces = [Piece(start, 0.0, self._cast.tempo(lines[span.first]))]
        for index in range(span.first + 1, span.last + 1):
            tempo = self._cast.tempo(lines[index])
            if narration is not None or tempo != pieces[-1].tempo:
                pieces.append(Piece(line_cut(index), narration.paragraph_s if narration else 0.0, tempo))
                marks.append(Mark(index, 0, pieces[-1].at))
            elif pause := self._pause(fragment, take, pcm, index):
                marks.append(Mark(index, 0, pause.at))  # резать незачем, но тишина точнее границы сервиса
        for before, after in zip(pieces, [*pieces[1:], Piece(end, 0.0, 1.0)], strict=True):
            if after.at <= before.at:  # границы абзацев сошлись в одной тишине: абзац между ними пропал бы
                raise self._no_silence(fragment, take, span.first)
        if narration is not None and narration.sentence_s:
            taken = {piece.at for piece in pieces}
            for index, char, cut in self._sentences(span, take, pcm):
                if start < cut.at < end and cut.at not in taken:
                    taken.add(cut.at)
                    cuts.append(cut)
                    pieces.append(Piece(cut.at, narration.sentence_s, narration.tempo))
                    marks.append(Mark(index, char, cut.at))
            pieces.sort(key=lambda piece: piece.at)
        reel = Reel()
        stretches: list[Stretch] = []
        ends = [piece.at for piece in pieces[1:]] + [end]
        for piece, until in zip(pieces, ends, strict=True):
            reel.add(self._audio.silence(piece.silence_s))
            piece_pcm = self._audio.tempo(pcm[piece.at : until], piece.tempo)
            stretches.append(Stretch(piece.at, until, reel.length, len(piece_pcm)))
            reel.add(piece_pcm)
        sound = sounding(reel.pcm, self._audio.rate, self._config.cut)
        first, last = widened(sound, reel.length, round(self._config.pauses.margin_s * self._audio.rate))
        timing = Timing(pcm, self._audio.rate, self._config.cut, [Mark(span.first, 0, start), *marks], end)
        spoken = timing.lines(fragment, span.first, take.chars[span.first : span.last + 1], stretches, sound, first)
        return reel.pcm[first:last], cuts, spoken

    def _sentences(self, span: Span, take: Take, pcm: Pcm) -> list[tuple[int, int, Cut]]:
        """Разрезы между фразами абзацев: номер абзаца, первый знак фразы, разрез. Где рассказчик сказал две фразы
        слитно, паузы не будет."""
        found = []
        for index in range(span.first, span.last + 1):
            text = self._cast.turn(span.fragment.lines[index]).text
            for match in NEXT_SENTENCE.finditer(text):
                cut = self._pause(span.fragment, take, pcm, index, match.end())
                if cut is not None:
                    found.append((index, match.end(), cut))
        return found

    def _pause(self, fragment: Fragment, take: Take, pcm: Pcm, index: int, char: int = 0) -> Cut | None:
        """Тишина перед абзацем или, если дан знак, — перед фразой внутри него."""
        at = take.chars[index][char] if char else take.starts[index]
        before = index if char else index - 1
        text = self._cast.turn(fragment.lines[before]).text[: char or None]
        *_, word = WORD.finditer(text)
        return quiet_cut(pcm, self._audio.rate, at, self._config.cut, take.chars[before][word.start()])

    @staticmethod
    def _no_silence(fragment: Fragment, take: Take, index: int) -> DetectiveError:
        line = fragment.lines[index]
        return DetectiveError(
            f"отрывок {fragment.scene}.{fragment.number}, дубль {take.number}: перед репликой {line.role} "
            f"(строка {line.at}) нет тишины, резать негде — сделайте другой дубль"
        )


def spans(run: Run) -> list[Span]:
    """Заход как чередование отрывков: рассказ, диалог, снова рассказ."""
    place = {line.at: (f, i) for f in run.fragments for i, line in enumerate(f.lines)}
    out: list[Span] = []
    for line in run.lines:
        fragment, index = place[line.at]
        if out and out[-1].fragment is fragment:
            out[-1] = Span(fragment, out[-1].first, index)
        else:
            out.append(Span(fragment, index, index))
    return out


def _before(run: Run, first: bool, pauses: PauseConfig, remarks: Mapping[str, float]) -> float:
    """Пауза перед заходом."""
    own = _own_pause(run.remarks, remarks)
    if own is not None:
        return own
    return 0.0 if first else pauses.remark_s


def _between(left: Fragment, right: Fragment, pauses: PauseConfig) -> float:
    """Пауза между отрывками одного захода."""
    if left.narration is not None and right.narration is not None:
        return right.narration.paragraph_s
    narration = left.narration or right.narration
    return narration.turn_s if narration is not None else pauses.fragment_s


def _rest(countdown: Countdown, since: float | None, now: float) -> float:
    """Пауза второй ремарки таймера: остаток отсчёта после подгонялки. Не помещается подгонялка или доходит до самого
    нуля, не оставив паузы, — отказ."""
    if since is None:
        raise DetectiveError(f"вторая ремарка таймера раньше первой: {countdown.end}")
    rest = countdown.seconds - (now - since)
    if rest <= 0:
        raise DetectiveError(
            f"подгонялка не помещается в таймер: от начала отсчёта до её конца {now - since:.2f} с, "
            f"а таймер — {countdown.seconds:g} с; нужен дубль короче — retake"
        )
    return rest


def _own_pause(remarks: tuple[str, ...], pauses: Mapping[str, float]) -> float | None:
    """Пауза, заданная самой ремарке."""
    return max((pauses[r] for r in remarks if r in pauses), default=None)
