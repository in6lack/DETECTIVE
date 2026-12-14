"""Звуки сцен на своих местах: записи `sound.yaml` и события раскадровки — в отсчёты серии (US-5.1).

Вспышка, карандаш и часы звучат там, где их рисует раскадровка: звук берётся из самого события, поэтому от картинки
не отходит и дважды не пишется; карандаш сводки загадки — на кадрах её обводок. Звук не переживает своей сцены:
отдельная сцена — вырезка из серии и по звуку тоже. Кадры планов переводятся в отсчёты по частоте кадра работы: у
загадки она своя (`shorts.frame`).
"""

from __future__ import annotations

from dataclasses import dataclass

from detective.config import SoundConfig
from detective.errors import DetectiveError
from detective.graphics.episode import Episode, PlaceError, SceneTime, find, stamp
from detective.graphics.plans import Plan, ScenePlans
from detective.sound.score import CODE, LASTING, Edge, Library, Score, Sound

# Событие раскадровки — какой звук кода и красный ли карандаш.
EVENT_SOUNDS: dict[str, tuple[str, bool]] = {
    "flash": ("flash", False),
    "write": ("pencil", False),
    "note": ("pencil", False),
    "tick": ("pencil", False),
    "circle": ("pencil", True),
    "thread": ("pencil", True),
    "clock": ("clock", False),
    "timer": ("clock", False),  # секундомер загадки тикает весь отсчёт
}


@dataclass(frozen=True)
class Layer:
    """Звук в серии; места — отсчёты от её начала."""

    scene: int
    play: str  # имя файла фонотеки или звук кода
    start: int
    stop: int | None  # где кончается по to или по событию; None — когда кончится сам
    limit: int  # конец сцены
    level: float  # громкость к голосу, дБ
    music: bool
    begin: Edge
    end: Edge
    loop: bool = False
    from_s: float = 0.0
    record: bool = False
    red: bool = False
    event: bool = False  # из события раскадровки
    under: float | None = None  # громкость музыки под речью, если не общая


def layers(
    episode: Episode,
    scenes: list[ScenePlans],
    score: Score,
    library: Library,
    sound: SoundConfig,
    rate: int,
    fps: int,
) -> list[Layer]:
    """Звуки сцен по порядку начала: rate — отсчётов звука в секунде, fps — кадров в секунде у картинки работы. Всё,
    что в sound.yaml не так, — одним отказом."""
    known = {scene.number for scene in episode.scenes}
    problems = [f"в sound.yaml звуки сцены {n}, а в сценарии её нет" for n in sorted(set(score.scenes) - known)]
    out: list[Layer] = []
    for scene in scenes:
        start, limit = (round(frame * rate / fps) for frame in (scene.start, scene.start + scene.length))
        number = scene.time.number
        for k, entry in enumerate(score.scenes.get(number, ()), start=1):
            found = _layer(scene.time, entry, library, sound, rate, start, limit)
            if isinstance(found, str):
                problems.append(f"сцена {number}, звук {k} ({entry.play}): {found}")
            else:
                out.append(found)
        out += _events(scene, sound, rate, fps, limit)
    if problems:
        raise DetectiveError("звук не сходится:\n  " + "\n  ".join(problems))
    return sorted(out, key=lambda layer: layer.start)


def describe(layer: Layer, rate: int) -> str:
    """Звук одной строкой: что, откуда и докуда."""
    until = "" if layer.stop is None else f"–{stamp(layer.stop / rate)}"
    how = [f"{layer.level:g} дБ" + ("" if layer.under is None else f", под речью {layer.under:g}")]
    if layer.loop:
        how.append("по кругу")
    if layer.record:
        how.append("с пластинки")
    if layer.stop is not None:
        how.append("обрыв" if layer.end == "cut" else "затухает")
    name = "красный карандаш" if layer.red else layer.play
    return f"{stamp(layer.start / rate)}{until}  {name}  {', '.join(how)}"


def _layer(
    scene: SceneTime, sound: Sound, library: Library, config: SoundConfig, rate: int, first: int, limit: int
) -> Layer | str:
    """Звук из sound.yaml или причина, почему его не поставить."""
    recording = library.root.get(sound.play)
    if recording is None and sound.play not in CODE:
        return f"такого звука нет ни в {config.library}, ни у кода ({', '.join(CODE)})"
    if recording is not None and sound.level is None:
        return "у файла фонотеки нужна громкость level"
    if sound.record and not (recording and recording.music):
        return "как с пластинки звучит только музыка"
    if sound.under is not None and not (recording and recording.music):
        return "громкость под речью under — только у музыки"
    if sound.under is not None and sound.under > -config.min_under_db:
        return f"под речью музыка тише голоса хотя бы на {config.min_under_db:g} дБ, а under — {sound.under:g}"
    try:
        # Сцена начинается на кадре, ближайшем к её началу, — бывает и на полкадра позже: звук не раньше сцены.
        start = max(first, round(find(scene, sound.at).start_s * rate))
        stop = None if sound.to is None else round(find(scene, sound.to).start_s * rate)
    except PlaceError as exc:
        return str(exc)
    if start >= limit:
        return f"{sound.at} — вне сцены"
    if stop is not None and stop <= start:
        return f"{sound.to} — не позже {sound.at}"
    level = sound.level if sound.level is not None else getattr(config.code, sound.play)
    return Layer(
        scene=scene.number,
        play=sound.play,
        start=start,
        stop=None if stop is None else min(stop, limit),
        limit=limit,
        level=level,
        music=bool(recording and recording.music),
        begin=sound.begin,
        end=sound.end,
        loop=sound.loop,
        from_s=sound.from_s,
        record=sound.record,
        under=sound.under,
    )


def _events(scene: ScenePlans, config: SoundConfig, rate: int, fps: int, limit: int) -> list[Layer]:
    """Звуки событий раскадровки: вспышка, карандаш, часы — и красный карандаш обводок сводки загадки."""
    number = scene.time.number
    out = []
    for plan in scene.plans:
        out += _summary(plan, number, config, rate, fps, limit)
        for event in plan.events:
            kind = event.cue.action[0]
            if kind not in EVENT_SOUNDS:
                continue
            play, red = EVENT_SOUNDS[kind]
            start = round((plan.start + event.start) * rate / fps)
            stop = round((plan.start + event.end) * rate / fps) if play in LASTING else None
            if stop is not None and stop <= start:
                continue
            level = config.code.red if red else getattr(config.code, play)
            out.append(Layer(number, play, start, stop, limit, level, False, "cut", "cut", red=red, event=True))
    return out


def _summary(plan: Plan, number: int, config: SoundConfig, rate: int, fps: int, limit: int) -> list[Layer]:
    """Красный карандаш сводки загадки: обводит улики ответа с конца бумаги; обводить нечего — тишина."""
    if plan.summary is None or plan.summary[1] <= plan.summary[0]:
        return []
    start, stop = (round((plan.start + frame) * rate / fps) for frame in plan.summary)
    return [Layer(number, "pencil", start, stop, limit, config.code.red, False, "cut", "cut", red=True, event=True)]
