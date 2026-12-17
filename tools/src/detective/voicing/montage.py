"""Сборка: дубли отрывков — в звук сцены, сцены — в серию. Заодно — когда звучит каждая реплика и слово (ФТ-7)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np

from detective.config import PauseConfig, VoicingConfig
from detective.errors import DetectiveError
from detective.sound.score import Delivery
from detective.voicing.audio import Audio, Cut, Pcm, quiet_cut, sounding, widened
from detective.voicing.cast import Cast
from detective.voicing.fragments import Fragment, Run
from detective.voicing.script import Line, Scene
from detective.voicing.takes import Take
from detective.voicing.timing import WORD, Mark, SpokenLine, Stretch, Timing

NEXT_SENTENCE = re.compile(r"[.?!…][\"'”’)]*\s+(?=[\"'“‘(]?[A-Z0-9])")  # конец фразы внутри абзаца
FIRST_LETTER = re.compile(r"\w")  # кавычка перед словом не звучит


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
    """Кусок записи: с какого отсчёта, сколько тишины перед ним, какой темп, на сколько громче записи, за стеной ли."""

    at: int
    silence_s: float
    tempo: float
    gain_db: float
    wall: bool = False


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
        aloud_s: float | None = None,
        deliveries: Mapping[str, Delivery] | None = None,
    ) -> None:
        """remarks — ремарки со своей паузой, в секундах: действуют и на краю сцены; countdown — таймер загадки;
        aloud_s — тишина между рассказом и репликой того же рассказчика вслух; deliveries — реплики, которые звучат
        не как остальные у своей роли, по тексту."""
        self._config = config
        self._audio = audio
        self._cast = cast
        self._remarks = remarks
        self._countdown = countdown
        self._aloud_s = aloud_s
        self._deliveries = deliveries or {}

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
        previous: Span | None = None
        for index, run in enumerate(runs):
            if countdown is not None and countdown.start in run.remarks:
                since = lines[-1].end_s if lines else 0.0  # ремарка — от конца прежней реплики, как в timeline.json
            if countdown is not None and countdown.end in run.remarks:
                pause = _rest(countdown, since, reel.length / rate)
            else:
                pause = _before(run, index == 0, pauses, self._remarks)
                if previous is not None and _own_pause(run.remarks, self._remarks) is None:
                    pause = max(pause, self._aside(previous, spans(run)[0]) or 0.0)
            reel.add(self._audio.silence(pause))
            for position, span in enumerate(spans(run)):
                fragment = span.fragment
                if position and previous is not None:
                    aside = self._aside(previous, span)
                    usual = _between(previous.fragment, fragment, pauses)
                    reel.add(self._audio.silence(usual if aside is None else aside))
                take = takes[fragment.number]
                if span.first == 0:
                    placed.append(Placed(fragment, take.number, reel.length / rate))
                pcm, made, spoken = self._span(span, take, sounds[fragment.number])
                lines += [line.later(reel.length / rate) for line in spoken]
                reel.add(pcm)
                cuts += made
                previous = span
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

    def _aside(self, left: Span, right: Span) -> float | None:
        """Тишина между рассказом и репликой вслух, если обе — одной роли; None — переход не такой."""
        told, said = left.fragment.narration is not None, right.fragment.narration is not None
        same = left.fragment.lines[left.last].role == right.fragment.lines[right.first].role
        return self._aloud_s if same and told is not said else None

    def _span(self, span: Span, take: Take, pcm: Pcm) -> tuple[Pcm, list[Cut], list[SpokenLine]]:
        """Звук абзацев: темп и громкость ролей и паузы рассказа внесены, тишина по краям убрана; и время слов в нём."""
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
        pieces = [Piece(start, 0.0, *self._manner(lines[span.first]))]
        for index in range(span.first + 1, span.last + 1):
            manner, held = self._manner(lines[index]), pieces[-1]
            if narration is not None or manner != (held.tempo, held.gain_db, held.wall):
                pieces.append(Piece(line_cut(index), narration.paragraph_s if narration else 0.0, *manner))
                marks.append(Mark(index, 0, pieces[-1].at))
            elif pause := self._pause(fragment, take, pcm, index):
                marks.append(Mark(index, 0, pause.at))  # резать незачем, но тишина точнее границы сервиса
        for before, after in zip(pieces, [*pieces[1:], Piece(end, 0.0, 1.0, 0.0)], strict=True):
            if after.at <= before.at:  # границы абзацев сошлись в одной тишине: абзац между ними пропал бы
                raise self._no_silence(fragment, take, span.first)
        if narration is not None and narration.sentence_s:
            taken = {piece.at for piece in pieces}
            for index, char, cut in self._sentences(span, take, pcm):
                if start < cut.at < end and cut.at not in taken:
                    taken.add(cut.at)
                    cuts.append(cut)
                    pieces.append(Piece(cut.at, narration.sentence_s, *self._manner(lines[index])))
                    marks.append(Mark(index, char, cut.at))
            pieces.sort(key=lambda piece: piece.at)
        reel = Reel()
        stretches: list[Stretch] = []
        ends = [piece.at for piece in pieces[1:]] + [end]
        pcm = self._leveled(fragment, take, pcm, list(zip(pieces, ends, strict=True)))
        for piece, until in zip(pieces, ends, strict=True):
            reel.add(self._audio.silence(piece.silence_s))
            piece_pcm = self._audio.tempo(pcm[piece.at : until], piece.tempo)
            stretches.append(Stretch(piece.at, until, reel.length, len(piece_pcm)))
            reel.add(self._audio.muffled(piece_pcm, self._config.wall) if piece.wall else piece_pcm)
        sound = sounding(reel.pcm, self._audio.rate, self._config.cut)
        first, last = widened(sound, reel.length, round(self._config.pauses.margin_s * self._audio.rate))
        timing = Timing(pcm, self._audio.rate, self._config.cut, [Mark(span.first, 0, start), *marks], end)
        spoken = timing.lines(fragment, span.first, take.chars[span.first : span.last + 1], stretches, sound, first)
        return reel.pcm[first:last], cuts, spoken

    def _gain(self, line: Line) -> float:
        own = self._deliveries.get(line.text)
        return self._cast.gain(line) if own is None or own.gain_db is None else own.gain_db

    def _manner(self, line: Line) -> tuple[float, float, bool]:
        """Темп, громкость и стена."""
        own = self._deliveries.get(line.text)
        return self._cast.tempo(line), self._gain(line), own is not None and own.wall

    def _leveled(self, fragment: Fragment, take: Take, pcm: Pcm, pieces: list[tuple[Piece, int]]) -> Pcm:
        """Запись, где у каждого куска — громкость его роли или реплики. Края реплик и слов ищутся уже в ней: у тихо
        записанного голоса конец слова иначе сошёл бы за тишину."""
        if not any(piece.gain_db for piece, _ in pieces):
            return pcm
        out = pcm.copy()
        for piece, until in pieces:
            if not piece.gain_db:
                continue
            out[piece.at : until] *= 10 ** (piece.gain_db / 20)
            if (peak := float(np.abs(out[piece.at : until]).max(initial=0.0))) > 1:
                loud = [line for line in fragment.lines if self._gain(line) == piece.gain_db]
                roles = sorted({line.role for line in loud})
                where = "sound.yaml, lines" if any(line.text in self._deliveries for line in loud) else "voices.yaml"
                raise DetectiveError(
                    f"отрывок {fragment.scene}.{fragment.number}, дубль {take.number}: {', '.join(roles)} громче "
                    f"предела на {20 * np.log10(peak):.1f} дБ — убавьте gain_db в {where}"
                )
        return out

    def _sentences(self, span: Span, take: Take, pcm: Pcm) -> list[tuple[int, int, Cut]]:
        """Разрезы между фразами абзацев: номер абзаца, первый знак фразы, разрез. Где рассказчик сказал две фразы
        слитно, паузы не будет."""
        found = []
        for index in range(span.first, span.last + 1):
            line = span.fragment.lines[index]
            silent = len(self._cast.turn(line).text) - len(line.text)  # ремарка актёру: точка в ней — не конец фразы
            for match in NEXT_SENTENCE.finditer(line.text):
                char = silent + match.end()
                cut = self._pause(span.fragment, take, pcm, index, char)
                if cut is not None:
                    found.append((index, char, cut))
        return found

    def _pause(self, fragment: Fragment, take: Take, pcm: Pcm, index: int, char: int = 0) -> Cut | None:
        """Тишина перед абзацем или, если дан знак, — перед фразой внутри него. Порог — для громкости, с которой роли
        по обе стороны прозвучат: тихое слово тихо записанного голоса — не тишина."""
        at = take.chars[index][char] if char else take.starts[index]
        before = index if char else index - 1
        speech = None if char else self._speech(fragment.lines[index], take.chars[index])
        text = self._cast.turn(fragment.lines[before]).text[: char or None]
        *_, word = WORD.finditer(text)
        gain = max(self._gain(line) for line in fragment.lines[before : index + 1])
        config = self._config.cut
        if gain:
            config = config.model_copy(update={"quiet_db": config.quiet_db - gain})
        return quiet_cut(pcm, self._audio.rate, at, config, take.chars[before][word.start()], speech)

    def _speech(self, line: Line, chars: tuple[float, ...]) -> float | None:
        """Где по меткам сервиса начинается первое слово за ремаркой актёру; None — ремарки нет."""
        silent = len(self._cast.turn(line).text) - len(line.text)
        word = FIRST_LETTER.search(line.text)
        return chars[silent + word.start()] if silent and word else None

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
    """Пауза, заданная самим ремаркам: у стоящих подряд они идут друг за другом, как и в файле времени."""
    own = [pauses[remark] for remark in remarks if remark in pauses]
    return sum(own) if own else None
