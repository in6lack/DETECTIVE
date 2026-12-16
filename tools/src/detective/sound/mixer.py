"""Сведение: голоса серии, шумы и музыка — в один звук без потерь на отрезок черновика или чистовика (ФТ-10).

Громкость каждого звука задана к громкости голоса и выставляется по замеру EBU R128 — тем же, каким меряется
готовый ролик. Музыка под речью уходит ниже голоса на under_speech_db или на своё under и возвращается в паузах;
насколько она оказалась тише на деле, сведение меряет и говорит (US-5.1).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from detective.config import Config
from detective.errors import DetectiveError
from detective.files import digest, fingerprint, write
from detective.graphics.episode import Episode
from detective.loudness import lufs, measure
from detective.sound import synth
from detective.sound.layers import Layer
from detective.sound.score import Library
from detective.voicing.audio import Audio, Pcm

type Floats = np.ndarray[tuple[int], np.dtype[np.float64]]

CACHE = Path("out/loudness.json")  # громкость файлов фонотеки и голоса серии: замер долгий, а файлы те же
REFERENCE_S = 3.0  # столько звучит звук кода, когда меряется его громкость: целый цикл звонка


@dataclass(frozen=True)
class Mixed:
    missing: tuple[str, ...]  # звуки, которых нет в папке звуков: в сведение не вошли
    under_db: float | None  # насколько музыка под речью тише голоса, по замеру; None — под речью музыки нет
    quieter_db: float  # насколько сведение убавлено, чтобы пик не вышел за потолок


class Mixer:
    def __init__(self, root: Path, config: Config, library: Library) -> None:
        self._root = root
        self._config = config
        self._sound = config.sound
        self._library = library
        self._audio = Audio(config.voicing.audio)
        self._rate = config.voicing.audio.rate
        self._cache_file = root / CACHE
        self._cache: dict[str, float] = (
            json.loads(self._cache_file.read_text(encoding="utf-8")) if self._cache_file.is_file() else {}
        )
        self._files: dict[tuple[str, bool], tuple[Pcm, float]] = {}
        self._code: dict[str, float] = {}

    def missing(self, layers: list[Layer]) -> list[str]:
        """Звуки фонотеки, чьих файлов нет в папке звуков; файл не с той суммой — отказ."""
        out: list[str] = []
        for name in sorted({layer.play for layer in layers if layer.play in self._library.root}):
            recording = self._library.root[name]
            file = self.file(name)
            if not file.is_file():
                out.append(name)
            elif digest(file) != recording.sha256:
                raise DetectiveError(f"{file}: сумма не та, что в {self._sound.library} — файл подменён или испорчен")
        return out

    def mix(self, episode: Episode, voice: Path, layers: list[Layer], start: int, stop: int, out: Path) -> Mixed:
        """Свести отсчёты серии [start, stop) в файл out; voice — серия без потерь. Звук без файла пропущен."""
        voiced = self._audio.read(voice, f"atrim=start_sample={start}:end_sample={stop}")
        length = stop - start
        voiced = np.concatenate([voiced, np.zeros(max(0, length - len(voiced)), np.float32)])[:length]
        reference = self._voice_lufs(voice)
        speech = _speech(episode, self._sound.duck_gap_s, self._rate)
        absent = set(self.missing(layers))
        music = np.zeros(length)
        noise = np.zeros(length)
        for layer in layers:
            if layer.play in absent or layer.start >= stop or (layer.stop or layer.limit) <= start:
                continue
            pcm = self._layer(layer, reference, speech)
            target = music if layer.music else noise
            _add(target, layer.start - start, pcm)
        total = voiced.astype(np.float64) + music + noise
        peak, ceiling = float(np.abs(total).max(initial=0.0)), 10 ** (self._sound.ceiling_db / 20)
        quieter = 20 * np.log10(peak / ceiling) if peak > ceiling else 0.0
        self._audio.write(out, (total * 10 ** (-quieter / 20)).astype(np.float32))
        self._save_cache()
        under = self._under(voiced, music, speech, start)
        return Mixed(tuple(sorted(absent)), under, quieter)

    # ------------------------------------------------------------------------------------------------ внутреннее

    def file(self, name: str) -> Path:
        """Где лежит файл звука фонотеки."""
        return self._root / self._sound.folder / self._library.root[name].file

    def _layer(self, layer: Layer, reference: float, speech: list[tuple[int, int]]) -> Floats:
        """Звук слоя от его начала до конца, уже нужной громкости."""
        end = min(layer.stop or layer.limit, layer.limit)
        if layer.play in self._library.root:
            pcm, loudness = self._file(layer.play, layer.record)
            source = pcm[round(layer.from_s * self._rate) :]
            if not len(source):
                long_s = len(pcm) / self._rate
                raise DetectiveError(
                    f"сцена {layer.scene}: {layer.play} играет с {layer.from_s:g} с, а файл длится {long_s:.1f} с"
                )
            if layer.loop:
                source = np.tile(source, -(-(end - layer.start) // len(source)))
            sound = source[: end - layer.start].astype(np.float64)
        else:
            sound = self._synth(layer.play, layer.red, (end - layer.start) / self._rate, layer.start)
            loudness = self._code_lufs(layer.play, layer.red)
            sound = sound[: end - layer.start]
        sound = self._edges(sound, layer, end)
        gain_db = reference + layer.level - loudness
        if not layer.music:
            return sound * 10 ** (gain_db / 20)
        speech_db = layer.under if layer.under is not None else -self._sound.under_speech_db
        under = min(layer.level, speech_db) - layer.level
        return sound * 10 ** ((gain_db + _ducking(layer.start, len(sound), speech, under, self._ramp)) / 20)

    @property
    def _ramp(self) -> int:
        return round(self._sound.duck_ramp_s * self._rate)

    def _edges(self, sound: Floats, layer: Layer, end: int) -> Floats:
        """Нарастание в начале и обрыв или затухание там, где звук оборван: на месте to или в конце сцены."""
        out = sound.copy()
        n = len(out)
        if layer.begin == "fade":
            k = min(n, round(self._sound.fade_s * self._rate))
            out[:k] *= np.linspace(0.0, 1.0, k)
        if layer.start + n >= end and not layer.event:
            seconds = self._sound.fade_s if layer.end == "fade" else self._sound.cut_s
            k = min(n, round(seconds * self._rate))
            if k:
                out[n - k :] *= np.linspace(1.0, 0.0, k)
        return out

    def _synth(self, play: str, red: bool, seconds: float, seed: int) -> Floats:
        rate, period = self._rate, self._sound.clock_period_s
        match play:
            case "flash":
                pcm = synth.flash(rate, seed)
            case "click":
                pcm = synth.click(rate, seed)
            case "lamp":
                pcm = synth.lamp(rate, seed)
            case "pencil":
                pcm = synth.pencil(seconds, rate, seed, red)
            case "clock":
                pcm = synth.clock(seconds, rate, seed, period)
            case "telephone":
                pcm = synth.telephone(seconds, rate)
            case _:
                raise DetectiveError(f"код не умеет звук {play}")
        return pcm.astype(np.float64)

    def _code_lufs(self, play: str, red: bool) -> float:
        """Громкость звука кода: меряется раз на звук, на REFERENCE_S секундах."""
        key = f"{play}{'-red' if red else ''}"
        if key not in self._code:
            pcm = self._synth(play, red, REFERENCE_S, 0).astype(np.float32)
            self._code[key] = lufs(pcm, self._rate, self._sound.timeout_s)
        return self._code[key]

    def _file(self, name: str, record: bool) -> tuple[Pcm, float]:
        """Звук файла фонотеки и его громкость; с пластинки — в узкой полосе и с треском."""
        if (name, record) in self._files:
            return self._files[(name, record)]
        recording, settings = self._library.root[name], self._sound.record
        chain = f"highpass=f={settings.low_hz:g},lowpass=f={settings.high_hz:g}" if record else None
        pcm = self._audio.read(self.file(name), chain)
        key = f"file:{recording.sha256}:{fingerprint(settings.model_dump()) if record else 'plain'}"
        if key not in self._cache:
            self._cache[key] = lufs(pcm, self._rate, self._sound.timeout_s)
        loudness = self._cache[key]
        if record:
            seed = int(recording.sha256[:8], 16)
            noise = synth.crackle(len(pcm) / self._rate, self._rate, seed, settings.crackles_per_s)
            gain = loudness + settings.crackle_db - lufs(noise, self._rate, self._sound.timeout_s)
            pcm = (pcm + noise[: len(pcm)] * 10 ** (gain / 20)).astype(np.float32)
        self._files[(name, record)] = pcm, loudness
        return pcm, loudness

    def _voice_lufs(self, voice: Path) -> float:
        key = f"voice:{digest(voice)}"
        if key not in self._cache:
            self._cache[key] = measure(["-i", str(voice)], "anull", self._sound.timeout_s).lufs
        return self._cache[key]

    def _save_cache(self) -> None:
        self._cache_file.parent.mkdir(parents=True, exist_ok=True)
        write(self._cache_file, json.dumps(self._cache, indent=1, sort_keys=True).encode())

    def _under(self, voiced: Pcm, music: Floats, speech: list[tuple[int, int]], start: int) -> float | None:
        """Насколько музыка тише голоса там, где они звучат вместе: замер по кускам речи, где играет музыка."""
        playing = np.abs(music) > 0
        pieces = []
        for left, right in speech:
            a, b = max(0, left - start), min(len(music), right - start)
            if a < b and playing[a:b].any():
                pieces.append((a, b))
        if not pieces:
            return None
        voice = np.concatenate([voiced[a:b] for a, b in pieces])
        under = np.concatenate([music[a:b] for a, b in pieces]).astype(np.float32)
        timeout = self._sound.timeout_s
        return lufs(voice, self._rate, timeout) - lufs(under, self._rate, timeout)


def _speech(episode: Episode, gap_s: float, rate: int) -> list[tuple[int, int]]:
    """Где звучит речь, в отсчётах серии; паузы короче gap_s речь не прерывают."""
    spans = sorted(
        (round(event.start_s * rate), round(event.end_s * rate))
        for scene in episode.scenes
        for event in scene.events
        if event.kind == "line"
    )
    out: list[tuple[int, int]] = []
    gap = round(gap_s * rate)
    for left, right in spans:
        if out and left - out[-1][1] < gap:
            out[-1] = (out[-1][0], max(out[-1][1], right))
        else:
            out.append((left, right))
    return out


def _ducking(start: int, n: int, speech: list[tuple[int, int]], under_db: float, ramp: int) -> Floats:
    """Сколько дБ убавить у музыки в каждом её отсчёте: under_db под речью, ноль в паузах, переход — за ramp до речи
    и после неё. Паузы короче двух переходов речь уже не прерывают (duck_gap_s), поэтому переходы не сходятся."""
    if not under_db:
        return np.zeros(n)
    xs: list[float] = []
    ys: list[float] = []
    for left, right in speech:
        if right + ramp <= start or left - ramp >= start + n:
            continue
        xs += [left - ramp, left, right, right + ramp]
        ys += [0.0, under_db, under_db, 0.0]
    if not xs:
        return np.zeros(n)
    at = np.arange(start, start + n, dtype=np.float64)
    out: Floats = np.interp(at, np.array(xs, np.float64), np.array(ys), left=0.0, right=0.0)
    return out


def _add(out: Floats, at: int, sound: Floats) -> None:
    """Прибавить звук с отсчёта at отрезка; что за краями — отрезано."""
    left, right = max(0, at), min(len(out), at + len(sound))
    if left < right:
        out[left:right] += sound[left - at : right - at]
