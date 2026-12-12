"""Звуки, которые делает код: вспышка, карандаш, часы, звонок, щелчок трубки, гаснущий фонарь. Вспышка и карандаш —
из пробы (`var/theatre/sfx.cjs`). Всё — шум в полосе частот и тоны под огибающей; громкость здесь любая, к голосу её
подгоняет сведение по замеру.

Числа ниже — тембр, как цвета в шейдере, а не пороги: они задают, на что похож звук.
"""

from __future__ import annotations

import numpy as np

from detective.voicing.audio import Pcm

type Floats = np.ndarray[tuple[int], np.dtype[np.float64]]

EDGE_S = 0.02  # карандаш не обрывается щелчком
RING_ON = ((0.0, 0.4), (0.6, 1.0))  # британский двойной звонок: 0,4 с звонит, 0,2 молчит, 0,4 звонит, 2 молчит
RING_CYCLE_S = 3.0
HAMMER_HZ = 18.0  # молоточек бьёт по двум чашкам по очереди
BELLS_HZ = (1150.0, 1310.0)
BELL_PARTIALS = ((1.0, 1.0), (2.32, 0.5), (4.25, 0.25), (6.63, 0.12))  # обертоны маленькой чашки: доля частоты, сила


def flash(rate: int, seed: int) -> Pcm:
    """Магниевая вспышка: хлопок, удар и затихающий свист заряда."""
    rng = np.random.default_rng(seed)
    out = _zeros(1.4, rate)
    t = _time(0.5, rate)
    _add(out, 0, _band(len(t), 300, 7000, rate, rng) * np.exp(-t * 16))
    t = _time(0.35, rate)
    _add(out, 0, 0.5 * np.sin(2 * np.pi * (90 - 60 * t) * t) * np.exp(-t * 18))
    t = _time(1.3, rate)
    whine = _band(len(t), 3500, 9000, rate, rng) * 0.10 * np.exp(-t * 3) * (0.6 + 0.4 * np.sin(t * 60))
    _add(out, round(0.05 * rate), whine)
    return _pcm(out)


def pencil(seconds: float, rate: int, seed: int, red: bool = False) -> Pcm:
    """Карандаш по бумаге: штрихи; красный обводит — штрихи длиннее и реже."""
    rng = np.random.default_rng(seed)
    t = _time(seconds, rate)
    strokes, wobble = (2.2, 1.3) if red else (4.3, 2.1)
    phase = np.sin(2 * np.pi * strokes * t + wobble * np.sin(t * 5.7))
    envelope = np.maximum(0.0, phase) ** 0.7 * (0.6 + 0.4 * np.sin(t * 31))
    return _pcm(_edges(_band(len(t), 1500, 6000, rate, rng) * envelope, rate))


def clock(seconds: float, rate: int, seed: int, period_s: float) -> Pcm:
    """Часы: тик и так по очереди, раз в period_s."""
    rng = np.random.default_rng(seed)
    out = _zeros(seconds, rate)
    t = _time(0.06, rate)
    noise = _band(len(t), 2000, 7000, rate, rng) * np.exp(-t / 0.004)
    ticks = [noise + 0.6 * np.sin(2 * np.pi * hz * t) * np.exp(-t / 0.012) for hz in (2800.0, 2200.0)]
    for k, at in enumerate(np.arange(0.0, seconds, period_s)):
        _add(out, round(at * rate), ticks[k % 2])
    return _pcm(out)


def telephone(seconds: float, rate: int) -> Pcm:
    """Звонок телефона: две чашки под молоточком, британский двойной звонок."""
    out = _zeros(seconds, rate)
    t = _time(0.4, rate)
    strikes = [_bell(bell, t) for bell in BELLS_HZ]
    k = 0
    for cycle in np.arange(0.0, seconds, RING_CYCLE_S):
        for on, off in RING_ON:
            for at in np.arange(cycle + on, cycle + off, 1 / HAMMER_HZ):
                if at < seconds:
                    _add(out, round(at * rate), strikes[k % 2])
                    k += 1
    return _pcm(out)


def _bell(hz: float, t: Floats) -> Floats:
    """Удар молоточка по чашке: обертоны затихают тем быстрее, чем они выше."""
    out = np.zeros(len(t))
    for ratio, share in BELL_PARTIALS:
        out += share * np.sin(2 * np.pi * hz * ratio * t) * np.exp(-t * 9 * ratio)
    return out


def click(rate: int, seed: int) -> Pcm:
    """Трубка: щелчок рычага и, чуть позже, второй, тише."""
    rng = np.random.default_rng(seed)
    out = _zeros(0.2, rate)
    t = _time(0.05, rate)
    snap = _band(len(t), 300, 4000, rate, rng) * np.exp(-t / 0.006) + 0.5 * np.sin(2 * np.pi * 140 * t) * np.exp(
        -t / 0.01
    )
    _add(out, 0, snap)
    _add(out, round(0.07 * rate), 0.4 * snap)
    return _pcm(out)


def lamp(rate: int, seed: int) -> Pcm:
    """Гаснет уличный фонарь: глухой удар реле и затихающий гул."""
    rng = np.random.default_rng(seed)
    out = _zeros(0.6, rate)
    t = _time(0.15, rate)
    _add(out, 0, 0.8 * np.sin(2 * np.pi * 70 * t) * np.exp(-t / 0.04))
    t = _time(0.03, rate)
    _add(out, 0, 0.5 * _band(len(t), 500, 2500, rate, rng) * np.exp(-t / 0.008))
    t = _time(0.6, rate)
    _add(out, 0, 0.15 * np.sin(2 * np.pi * 100 * t) * np.clip(1 - t / 0.6, 0, 1) ** 2)
    return _pcm(out)


def crackle(seconds: float, rate: int, seed: int, per_s: float) -> Pcm:
    """Треск пластинки: редкие щелчки и тихое шипение."""
    rng = np.random.default_rng(seed)
    out = _zeros(seconds, rate)
    t = _time(0.004, rate)
    for at in rng.uniform(0.0, seconds, rng.poisson(per_s * seconds)):
        pop = rng.exponential(0.5) * _band(len(t), 1000, 6000, rate, rng) * np.exp(-t / 0.0008)
        _add(out, round(at * rate), pop)
    hiss = 0.03 * _band(len(out), 3000, 9000, rate, rng)
    return _pcm(out + hiss)


def _band(n: int, low_hz: float, high_hz: float, rate: int, rng: np.random.Generator) -> Floats:
    """Белый шум, оставленный только в полосе частот; размах — около единицы."""
    if n == 0:
        return np.zeros(0)
    spectrum = np.fft.rfft(rng.standard_normal(n))
    hz = np.fft.rfftfreq(n, 1 / rate)
    spectrum[(hz < low_hz) | (hz > high_hz)] = 0
    out: Floats = np.fft.irfft(spectrum, n)
    peak = np.abs(out).max()
    return out / peak if peak else out


def _edges(pcm: Floats, rate: int) -> Floats:
    """Короткое нарастание и затухание по краям."""
    k = min(len(pcm) // 2, round(EDGE_S * rate))
    if k:
        ramp = np.linspace(0.0, 1.0, k)
        pcm[:k] *= ramp
        pcm[-k:] *= ramp[::-1]
    return pcm


def _add(out: Floats, at: int, sound: Floats) -> None:
    """Прибавить звук с отсчёта at; что не влезло — отрезано."""
    end = min(len(out), at + len(sound))
    if at < end:
        out[at:end] += sound[: end - at]


def _time(seconds: float, rate: int) -> Floats:
    return np.arange(round(seconds * rate)) / rate


def _zeros(seconds: float, rate: int) -> Floats:
    return np.zeros(round(seconds * rate))


def _pcm(out: Floats) -> Pcm:
    return out.astype(np.float32)
