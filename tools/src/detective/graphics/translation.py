"""Перевод субтитров: русский текст серии на время озвученного английского (`docs/ARCHIVE/TZ-subtitles-ru.md`,
ФТ-2, ФТ-3).

Русский сценарий абзац в абзац повторяет английский, и каждый русский абзац встаёт на время своего английского. Слов
русского в звуке нет, поэтому их время берётся по английским словам: место в русском тексте по доле знаков переводится
в то же место английского. При равном числе предложений долю считают внутри пары предложений, иначе — внутри абзаца.
Так русские слова получают начало и конец и делятся на титры теми же правилами, что английские (`subtitles.py`).
"""

from __future__ import annotations

from collections.abc import Sequence

from detective.errors import DetectiveError
from detective.graphics.episode import Episode, LineEvent, SceneTime, Word
from detective.graphics.subtitles import SENTENCE
from detective.voicing.script import Line, Scene
from detective.voicing.studio import SCRIPT as ENGLISH

PREVIEW_CHARS = 40  # сколько знаков абзаца показать в отказе


def translate(episode: Episode, english: Sequence[Scene], russian: Sequence[Scene], name: str) -> Episode:
    """Время серии, где у реплик русский текст и русские слова на месте английских; ремарок нет — в субтитры они не
    идут. english — озвученный сценарий, по которому собран episode; name — чем назвать русский файл в отказах."""
    paired = align(english, russian, name)
    scenes = []
    for scene, voiced, ours in zip(episode.scenes, english, paired, strict=True):
        told = [event for event in scene.events if isinstance(event, LineEvent)]
        if [event.text for event in told] != [line.text for line in voiced.lines]:
            raise DetectiveError(f"время реплик сцены {scene.number} — не от нынешнего сценария: сначала voice")
        events = tuple(
            LineEvent(
                kind="line",
                role=line.role,
                text=line.text,
                start_s=event.start_s,
                end_s=event.end_s,
                words=timed(event, line.text),
            )
            for event, line in zip(told, ours, strict=True)
        )
        scenes.append(
            SceneTime(number=scene.number, title=scene.title, start_s=scene.start_s, end_s=scene.end_s, events=events)
        )
    return Episode(duration_s=episode.duration_s, scenes=tuple(scenes))


def align(english: Sequence[Scene], russian: Sequence[Scene], name: str) -> list[list[Line]]:
    """Абзацы русского сценария по сценам, проверенные на соответствие озвученному: столько же абзацев, реплики
    с тех же мест, «вслух» там же, и каждый русский говорящий во всей серии — один английский, и наоборот (ФТ-2)."""
    if len(russian) != len(english):
        raise DetectiveError(f"{name}: сцен {len(russian)}, а в озвученном сценарии {len(english)}")
    theirs: dict[str, str] = {}  # русский говорящий → английский
    ours: dict[str, str] = {}  # английский → русский
    for voiced, scene in zip(english, russian, strict=True):
        for heard, said in zip(voiced.lines, scene.lines, strict=False):  # разное число абзацев — отказ ниже
            if reason := _differs(heard, said, theirs, ours):
                raise DetectiveError(
                    f"сцена {scene.number}, {name} строка {said.at}: «{_preview(said.text)}» не сходится с озвученным "
                    f"«{_preview(heard.text)}» ({ENGLISH} строка {heard.at}): {reason}"
                )
            theirs.setdefault(said.role, heard.role)
            ours.setdefault(heard.role, said.role)
        if len(scene.lines) > len(voiced.lines):
            extra = scene.lines[len(voiced.lines)]
            raise DetectiveError(
                f"сцена {scene.number}, {name} строка {extra.at}: «{_preview(extra.text)}» — лишний абзац: "
                f"в озвученном сцена кончается раньше"
            )
        if len(scene.lines) < len(voiced.lines):
            missing = voiced.lines[len(scene.lines)]
            raise DetectiveError(
                f"сцена {scene.number}: в {name} нет абзаца «{_preview(missing.text)}» ({ENGLISH} строка {missing.at})"
            )
    return [scene.lines for scene in russian]


def timed(line: LineEvent, text: str) -> tuple[Word, ...]:
    """Слова русского текста со временем по английским словам реплики line (ФТ-3)."""
    if not line.words:
        raise DetectiveError(f"реплика {line.role} — без слов, соберите серию заново (voice)")
    heard = list(line.words)
    said = text.split()
    theirs, ours = _sentences([word.text for word in heard]), _sentences(said)
    anchors = list(zip(theirs, ours, strict=True)) if len(theirs) == len(ours) else [((0, len(heard)), (0, len(said)))]
    out: list[Word] = []
    for (a, b), (c, d) in anchors:
        out.extend(_spread(heard[a:b], said[c:d]))
    return tuple(out)


# ---------------------------------------------------------------------------------------------------- внутреннее


def _differs(heard: Line, said: Line, theirs: dict[str, str], ours: dict[str, str]) -> str | None:
    """Чем русский абзац не сходится с английским на том же месте; None — сходится."""
    if said.cue != heard.cue:
        return f"у русского это реплика {said.cue} сцены, а у озвученного — реплика {heard.cue}"
    if said.aloud != heard.aloud:
        return "«вслух» не совпадает: " + ("у русского есть, у озвученного нет" if said.aloud else "у русского нет")
    if theirs.get(said.role, heard.role) != heard.role:
        return f"{said.role} — это {theirs[said.role]}, а здесь говорит {heard.role}"
    if ours.get(heard.role, said.role) != said.role:
        return f"{heard.role} — это {ours[heard.role]}, а здесь {said.role}"
    return None


def _sentences(texts: Sequence[str]) -> list[tuple[int, int]]:
    """Предложения: начало и конец по номерам слов. Хвост без знака в конце — тоже предложение."""
    edges = [i + 1 for i, text in enumerate(texts) if SENTENCE.search(text)]
    if not edges or edges[-1] != len(texts):
        edges.append(len(texts))
    return list(zip([0, *edges[:-1]], edges, strict=True))


def _spread(heard: Sequence[Word], said: Sequence[str]) -> list[Word]:
    """Русские слова said на время английских heard: место в тексте по доле знаков — в то же место английского."""
    theirs, ours = _spans([word.text for word in heard]), _spans(said)
    scale = theirs[-1][1] / ours[-1][1]
    out = []
    for text, (start, end) in zip(said, ours, strict=True):
        start_s = _start(heard, theirs, start * scale)
        out.append(Word(text=text, start_s=start_s, end_s=max(_end(heard, theirs, end * scale), start_s)))
    return out


def _spans(texts: Sequence[str]) -> list[tuple[int, int]]:
    """Где в тексте, сложенном через пробел, начинается и кончается каждое слово — номера знаков."""
    out, at = [], 0
    for text in texts:
        out.append((at, at + len(text)))
        at += len(text) + 1
    return out


def _start(heard: Sequence[Word], spans: Sequence[tuple[int, int]], at: float) -> float:
    """Время места at английского текста как начала слова: в паузе между словами — начало следующего."""
    for word, (a, b) in zip(heard, spans, strict=True):
        if at < b:
            return word.start_s + max(at - a, 0.0) / (b - a) * (word.end_s - word.start_s)
    return heard[-1].end_s


def _end(heard: Sequence[Word], spans: Sequence[tuple[int, int]], at: float) -> float:
    """Время места at английского текста как конца слова: в паузе между словами — конец предыдущего."""
    for word, (a, b) in zip(reversed(heard), reversed(spans), strict=True):
        if at > a:
            return word.start_s + (min(at, b) - a) / (b - a) * (word.end_s - word.start_s)
    return heard[0].start_s


def _preview(text: str) -> str:
    return text if len(text) <= PREVIEW_CHARS else text[:PREVIEW_CHARS] + "…"
