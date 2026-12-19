"""Настройки инструментов (`tools/config.yaml`)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, ValidationError, model_validator

from detective.errors import DetectiveError


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)  # бесконечная пауза уронила бы сборку


class ServiceConfig(Strict):
    url: str
    key_file: str  # от корня проекта
    key_var: str
    output_format: str
    timeout_s: float = Field(gt=0)
    max_chars: int = Field(gt=0)
    char_price: float = Field(gt=0)
    reserve: int = Field(ge=0)


class AudioConfig(Strict):
    rate: int = Field(gt=0)
    bitrate: str
    timeout_s: float = Field(gt=0)


class CutConfig(Strict):
    before_s: float = Field(gt=0)
    after_s: float = Field(ge=0)
    scan_s: float = Field(gt=0)
    window_s: float = Field(gt=0)
    min_s: float = Field(gt=0)
    quiet_db: float = Field(lt=0)
    word_s: float = Field(ge=0)


class PauseConfig(Strict):
    margin_s: float = Field(ge=0)
    fragment_s: float = Field(ge=0)
    remark_s: float = Field(ge=0)
    scene_s: float = Field(ge=0)


class WallConfig(Strict):
    """Голос через стену: верхов нет, низ подобран, вслед — короткий отзвук комнаты."""

    low_hz: float = Field(gt=0)
    high_hz: float = Field(gt=0)
    dull_hz: float = Field(gt=0)
    direct: float = Field(gt=0, le=1)
    echo: dict[float, float] = Field(min_length=1)  # отзвуки: через сколько мс — с какой долей силы
    tail_s: float = Field(gt=0)

    @model_validator(mode="after")
    def _within(self) -> Self:
        if self.direct * (1 + sum(self.echo.values())) > 1:
            raise ValueError("голос с отзвуками громче записи: direct × (1 + сумма echo) — не больше 1")
        return self


class RecognitionConfig(Strict):
    model: str
    compute: str
    threads: int = Field(gt=0)
    language: str
    beam: int = Field(gt=0)
    rate: int = Field(gt=0)
    min_no_speech: float = Field(ge=0, le=1)
    max_words_per_s: float = Field(gt=0)


class CheckConfig(Strict):
    min_name_similarity: float = Field(gt=0, le=1)
    spelling: dict[str, str]
    margin_s: float = Field(ge=0)


class VoicingConfig(Strict):
    service: ServiceConfig
    audio: AudioConfig
    cut: CutConfig
    pauses: PauseConfig
    wall: WallConfig
    recognition: RecognitionConfig
    check: CheckConfig


class FrameConfig(Strict):
    width: int = Field(gt=0, multiple_of=2)
    height: int = Field(gt=0, multiple_of=2)
    fps: int = Field(gt=0)
    quality: float = Field(gt=0, le=1)


class ShotConfig(Strict):
    min_s: float = Field(gt=0)
    max_still_s: float = Field(gt=0)
    max_shift_s: float = Field(ge=0)


class EffectConfig(Strict):
    reveal_s: float = Field(gt=0)
    circle_s: float = Field(gt=0)
    tick_s: float = Field(gt=0)
    flash_s: float = Field(gt=0)
    fade_s: float = Field(gt=0)
    pin_s: float = Field(gt=0)
    thread_s: float = Field(gt=0)
    snap_s: float = Field(gt=0)
    turn_s: float = Field(gt=0)
    underline_s: float = Field(gt=0)
    underline_fade_s: float = Field(gt=0)


class TextConfig(Strict):
    min_px: float = Field(gt=0)  # надписи листа и документов не мельче, в точках кадра


class DraftConfig(Strict):
    height: int = Field(gt=0, multiple_of=2)
    preset: str
    crf: int = Field(ge=0)
    audio_bitrate: str
    label_font: str
    label_px: int = Field(gt=0)
    timeout_s: float = Field(gt=0)


class ChromeConfig(Strict):
    program: str
    port: int = Field(gt=0)
    start_s: float = Field(gt=0)
    frame_s: float = Field(gt=0)


class FileConfig(Strict):
    """Файл, который лежит не в git: как называется, где взять и как проверить."""

    name: str
    url: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class GeneratorFiles(Strict):
    program: FileConfig
    model: FileConfig
    text: FileConfig
    vae: FileConfig

    @property
    def all(self) -> tuple[FileConfig, ...]:
        return (self.program, self.model, self.text, self.vae)


class LikeFiles(Strict):
    """Модель, которая рисует по образцам; программа у неё та же."""

    model: FileConfig
    text: FileConfig
    vae: FileConfig

    @property
    def all(self) -> tuple[FileConfig, ...]:
        return (self.model, self.text, self.vae)


type Byte = Annotated[int, Field(ge=0, le=255)]
type Rgb = tuple[Byte, Byte, Byte]


class TieConfig(Strict):
    """Какая точка картинки — красная, как галстук Лазара. Доли — от её красного: галстук бывает и ярким, и тёмным."""

    over_green: Byte  # красного больше, чем зелёного, хотя бы на столько: у почти чёрной точки доли случайны
    over_green_share: float = Field(gt=0, lt=1)  # и хотя бы на такую долю
    green_blue_share: float = Field(gt=0, lt=1)  # зелёное и синее расходятся не больше: рыжее и бурое — не красное


class ToneConfig(Strict):
    """Картинка без чужого цвета: от туши к бумаге по яркости, красное — как есть."""

    ink: Rgb
    paper: Rgb
    red: TieConfig


class OutsideConfig(Strict):
    """Картинка со стороны, из ChatGPT."""

    crop: float = Field(ge=0, lt=1)  # сколько кадра можно срезать
    paper_share: float = Field(gt=0, lt=1)  # её бумага — яркость, которой не ярче такая доля точек
    ink_share: float = Field(gt=0, lt=1)  # её тушь — то же, для самого тёмного


type Strength = Annotated[float, Field(gt=0, lt=1)]  # проход углём: сколько основы перерисовать


class CoalConfig(Strict):
    strength: Strength
    steps: int = Field(gt=0)


class LikeConfig(Strict):
    files: LikeFiles
    steps: int = Field(gt=0)
    cfg_scale: float = Field(gt=0)
    samples_max: int = Field(gt=0)
    white: float = Field(gt=0, le=1)  # такая яркость основы и выше — чистая бумага
    coal: CoalConfig


class SheetConfig(Strict):
    columns: int = Field(gt=0)
    width: int = Field(gt=0, multiple_of=2)
    label_px: int = Field(gt=0)


class CompressorConfig(Strict):
    threshold_db: float = Field(lt=0)
    ratio: float = Field(ge=1)
    attack_ms: float = Field(gt=0)
    release_ms: float = Field(gt=0)
    knee_db: float = Field(ge=1)


class LimiterConfig(Strict):
    ceiling_db: float = Field(lt=0)
    attack_ms: float = Field(gt=0)
    release_ms: float = Field(gt=0)
    rate: int = Field(gt=0)  # на какой частоте ловить пики


class LoudnessConfig(Strict):
    target_lufs: float = Field(lt=0)
    tolerance_lu: float = Field(gt=0)
    peak_max_db: float = Field(le=0)  # истинный пик готового файла
    compressor: CompressorConfig
    limiter: LimiterConfig


class CodecConfig(Strict):
    click: float = Field(gt=0, lt=1)  # доля полной шкалы: сжатое разошлось с поданным больше — сбой кодера
    window_ms: float = Field(gt=0)


class FilmConfig(Strict):
    quality: float = Field(gt=0, le=1)
    preset: str
    crf: int = Field(ge=0)
    audio_bitrate: str
    loudness: LoudnessConfig
    timeout_s: float = Field(gt=0)


class PictureConfig(Strict):
    folder: str  # от корня проекта
    files: GeneratorFiles
    width: int = Field(gt=0, multiple_of=16)
    height: int = Field(gt=0, multiple_of=16)
    steps: int = Field(gt=0)
    cfg_scale: float = Field(gt=0)
    timeout_s: float = Field(gt=0)
    takes: int = Field(gt=0)
    tone: ToneConfig
    outside: OutsideConfig
    like: LikeConfig
    sheet: SheetConfig


class GraphicsConfig(Strict):
    frame: FrameConfig
    shots: ShotConfig
    effects: EffectConfig
    text: TextConfig
    draft: DraftConfig
    film: FilmConfig
    codec: CodecConfig
    chrome: ChromeConfig
    pictures: PictureConfig


type Level = Annotated[float, Field(le=0)]  # громкость к голосу, дБ


class RecordConfig(Strict):
    low_hz: float = Field(gt=0)
    high_hz: float = Field(gt=0)
    crackle_db: Level
    crackles_per_s: float = Field(gt=0)


class CodeLevels(Strict):
    """Громкость звуков, которые делает код."""

    flash: Level
    pencil: Level
    red: Level
    clock: Level
    telephone: Level
    click: Level
    lamp: Level


class SoundConfig(Strict):
    folder: str  # от корня проекта
    library: str  # от корня проекта
    under_speech_db: float = Field(gt=0)
    min_under_db: float = Field(gt=0)
    duck_ramp_s: float = Field(gt=0)
    duck_gap_s: float = Field(gt=0)
    fade_s: float = Field(gt=0)
    cut_s: float = Field(gt=0)
    ceiling_db: float = Field(le=0)
    record: RecordConfig
    code: CodeLevels
    clock_period_s: float = Field(gt=0)
    timeout_s: float = Field(gt=0)

    @model_validator(mode="after")
    def _sane(self) -> Self:
        if self.under_speech_db < self.min_under_db:
            raise ValueError("under_speech_db не может быть меньше min_under_db")
        if self.duck_gap_s < 2 * self.duck_ramp_s:
            raise ValueError("duck_gap_s не короче двух duck_ramp_s: иначе музыка не успела бы подняться и уйти")
        if self.record.low_hz >= self.record.high_hz:
            raise ValueError("у пластинки low_hz ниже high_hz")
        return self


class RedConfig(Strict):
    """Красное на картинке загадки раньше слов выдаёт разгадку (ФТ-5)."""

    delta_e: float = Field(gt=0)  # цвет ближе этого к красному канала (ΔE в Lab) — красный
    allowed: tuple[str, ...]  # символы деталей, в которых красное можно: галстук Лазара


class FigureConfig(Strict):
    """Фигурка из силуэта: ширина к росту — для габарита, по которому проверяется камера; толщина, м."""

    width: float = Field(gt=0)
    depth: float = Field(gt=0)


class SceneConfig(Strict):
    """Сцена загадки в объёме: цвет огней и фигурки из силуэтов."""

    warm: str  # цвет огней: фонарь, окна, дверь
    figure: FigureConfig


class ComicConfig(Strict):
    """Вид комикса: панель на весь кадр, контур тушью и плоские пятна тона, подписи и пузыри со словами плана."""

    margin_px: int = Field(ge=0)  # поля бумаги вокруг панели
    border_px: int = Field(gt=0)  # рамка панели тушью
    line_px: int = Field(gt=0)  # толщина контура
    crease: float = Field(gt=0, lt=180)  # грань, повёрнутая круче, обводится контуром, градусы
    soften_px: int = Field(ge=0)  # свет смягчается до порогов: края пятен — кривой, а не по дрожи света
    black: float = Field(ge=0, le=1)  # темнее этого — сплошная тушь
    white: float = Field(ge=0, le=1)  # светлее этого — чистая бумага
    grey: float = Field(gt=0, lt=1)  # между ними — ровная заливка, доля туши
    ink: str
    paper: str
    text_px: float = Field(gt=0)  # кегль подписей и пузырей
    box: float = Field(gt=0, le=1)  # ширина подписи и пузыря, доля панели
    bottom: float = Field(gt=0, le=1)  # низ стопки подписей, доля высоты кадра
    head: float = Field(gt=0, le=1)  # хвост пузыря — к этой доле роста фигурки

    @model_validator(mode="after")
    def _tones(self) -> ComicConfig:
        if not self.black < self.white:
            raise ValueError(f"порог туши {self.black} не темнее порога бумаги {self.white}")
        return self


FRAME_TOLERANCE = 1e-6  # доля кадра: сбой округления, а не настройка
SHORTS_RATIO = (9, 16)  # кадр Shorts — ширина к высоте (ФТ-2): это формат площадки, а не настройка
type Share = Annotated[float, Field(ge=0, le=1)]  # доля кадра


class StopwatchConfig(Strict):
    """Секундомер таймера загадки (`docs/TZ/shorts.md`, «Таймер»): где стоит и как нарисован."""

    at: tuple[Share, Share]  # середина циферблата, доли кадра по ширине и высоте
    radius_px: float = Field(gt=0)
    ink: str
    paper: str
    grey: str  # сектор оставшегося времени


class CameraConfig(Strict):
    clear_m: float = Field(gt=0)  # ближе к предмету камера не подходит: он резался бы кадром


class ZonesConfig(Strict):
    """Что закрывает интерфейс Shorts — доли кадра от каждого края (ФТ-7): надписи и обводки лежат между ними."""

    top: Share
    bottom: Share
    left: Share
    right: Share

    @model_validator(mode="after")
    def _room(self) -> Self:
        if self.top + self.bottom >= 1 or self.left + self.right >= 1:
            raise ValueError("зоны Shorts закрывают весь кадр: надписям не остаётся места")
        return self


class CircleConfig(Strict):
    """Красный карандаш загадки (`docs/TZ/shorts.md`, «Обводка»): когда, каким овалом и что значит «закрыто»."""

    late_s: float = Field(ge=0)  # обводка — на своём слове и не позже стольких секунд после него (КУ-4)
    pad: float = Field(ge=1)  # полуоси овала к половине охвата цели в кадре
    min_px: float = Field(gt=0)  # и не меньше: короткий след обводят видным кольцом
    step_m: float = Field(gt=0)  # точки цели для проверки видимости — через столько метров
    samples: int = Field(ge=2)  # и не больше стольких вдоль одной стороны части предмета
    hidden: Share  # закрыто другими предметами больше этой доли точек — отказ
    depth_m: float = Field(gt=0)  # точка закрыта, если чужая поверхность ближе неё больше чем на столько


class SummaryConfig(Strict):
    """Сводка улик загадки (`docs/TZ/shorts.md`, «Вид summary»): бумага, время на чтение и вид схемы."""

    paper_s: float = Field(gt=0)  # за столько макет бледнеет до бумаги и проступает схема
    read_s: float = Field(gt=0)  # готовая схема стоит неподвижно не меньше стольких секунд до конца плана
    text_px: float = Field(gt=0)  # кегль подписей схемы
    label_px: float = Field(gt=0)  # подпись шире — переносится на строки
    trail_px: float = Field(gt=0)  # полоса тона под цепочкой следов
    tones: Annotated[tuple[Share, ...], Field(min_length=1)]  # доли туши полос цепочек по порядку trails сводки
    line_px: float = Field(gt=0)  # выноски и пунктир версии
    dash_px: tuple[PositiveFloat, PositiveFloat]  # пунктир версии: штрих и пробел
    sight_s: float = Field(gt=0)  # разрез: одна линия взгляда растёт от глаз за столько (docs/ARCHIVE/TZ-sightlines.md)
    sight_px: float = Field(gt=0)  # толщина линии взгляда
    stop_px: float = Field(gt=0)  # поперечный штрих, на котором линия обрывается у преграды


class PinsConfig(Strict):
    """Метки мест на картинке загадки (`docs/ARCHIVE/TZ-pins.md`): подпись машинкой в рамке и выноска с точкой."""

    text_px: float = Field(gt=0)  # кегль подписи
    label_px: float = Field(gt=0)  # подпись шире — переносится на строки
    line_px: float = Field(gt=0)  # выноска


class WetConfig(Strict):
    """Мокрая земля (`docs/ARCHIVE/TZ-rain.md`, ФТ-1): та же мостовая, тротуар и бордюр, но темнее и с бликами огней."""

    darken: float = Field(gt=0, le=1)  # тон мокрого камня — доля тона сухого
    shine: float = Field(ge=0, le=1)  # блеск: от матового 0


class RainConfig(Strict):
    """Дождь (`docs/ARCHIVE/TZ-rain.md`, ФТ-3): косые струи бумагой поверх кадра. Струи лежат кусками мира — квадратными
    столбами cell — вокруг камеры на reach; в каждом куске они от его зерна, поэтому при ходе камеры не едут с ней и
    одинаковы при каждом прогоне."""

    density: float = Field(gt=0)  # струй на кубический метр
    length: float = Field(gt=0)  # длина струи, м
    width_px: float = Field(gt=0)  # толщина струи на кадре, точек: перо одной толщины, близкая струя или далёкая
    speed: float = Field(gt=0)  # скорость падения, м/с
    slant: float = Field(ge=0, lt=90)  # наклон от отвеса, градусы; ветер — к +x
    cell: float = Field(gt=0)  # сторона куска дождя, м
    reach: float = Field(gt=0)  # куски — на столько вокруг камеры, м
    clear: float = Field(ge=0)  # ближе к камере струй нет: в упор струя легла бы на кадр толстой полосой, м
    height: float = Field(gt=0)  # дождь — от низа сцены на такую высоту, м
    tone: float = Field(ge=0, le=1)  # тон струи в свете сцены; в комиксе струя — бумага


class WeatherConfig(Strict):
    """Погода картинки загадки, кроме снега. Свой раздел, а не shorts.scene: его целиком помнит отпечаток каждого плана
    загадки, а погода доходит до плана собранной сценой — и только там, где она есть."""

    wet: WetConfig
    rain: RainConfig


class LampConfig(Strict):
    """Настольная лампа комнаты (`docs/TZ/room.md`, ФТ-3): точечный свет из лампочки с картой теней. Свой раздел, как
    погода: доходит до плана собранной сценой, и только там, где лампа есть."""

    power: float = Field(gt=0)  # сила света, кд
    reach: float = Field(gt=0)  # дальше света нет, м
    decay: float = Field(ge=0)  # как гаснет с расстоянием: 2 — как в жизни
    map: int = Field(gt=0)  # сторона карты теней, точек: чем больше, тем чётче край тени
    bias: float  # сдвиг глубины тени в единицах карты теней (перспективная глубина), не в метрах
    near: float = Field(gt=0)  # ближе к лампочке тени не бросает ничто, м: колпак над ней ещё ближе обычного
    glow: float = Field(gt=0)  # как светится сама горящая лампочка


class RoomConfig(Strict):
    """Комната загадки (`docs/TZ/room.md`)."""

    lamp: LampConfig
    blind: float = Field(ge=0, le=1)  # тон шторы: светлое полотно


class ShortsConfig(Strict):
    """Короткие загадки (`docs/TZ/shorts.md`)."""

    max_s: float = Field(gt=0)  # предел длины Shorts: длиннее загадка не выходит (КУ-2)
    timer_s: float = Field(gt=0)  # таймер после вопроса: от начала первой его ремарки до конца отсчёта
    nudge_s: float = Field(gt=0)  # подгонялка сыщика — за столько до конца таймера
    frame: FrameConfig  # вертикальный кадр
    draft_height: int = Field(gt=0, multiple_of=2)  # высота черновика
    draft_move_s: float = Field(ge=0)  # черновик показывает ход камеры кадром через столько секунд; 0 — каждым кадром
    draft_last_s: float = Field(gt=0)  # и последний кадр плана — на столько секунд в его конце
    text_min_px: float = Field(gt=0)  # надпись рубрики и вопрос не мельче, в точках кадра
    parts: str  # силуэты фигурок, от корня проекта
    red: RedConfig
    scene: SceneConfig
    weather: WeatherConfig
    room: RoomConfig
    comic: ComicConfig
    stopwatch: StopwatchConfig
    camera: CameraConfig
    zones: ZonesConfig
    circle: CircleConfig
    summary: SummaryConfig
    pins: PinsConfig

    @model_validator(mode="after")
    def _vertical(self) -> ShortsConfig:
        if self.frame.width * SHORTS_RATIO[1] != self.frame.height * SHORTS_RATIO[0]:
            w, h = SHORTS_RATIO
            raise ValueError(f"кадр загадки — вертикальный {w}:{h} (ФТ-2), а не {self.frame.width}×{self.frame.height}")
        if not self.nudge_s < self.timer_s:
            raise ValueError(f"подгонялка за {self.nudge_s:g} с до конца — не внутри таймера {self.timer_s:g} с")
        if self.comic.bottom > 1 - self.zones.bottom:
            raise ValueError(f"подписи комикса кончаются на {self.comic.bottom:g} кадра — в нижней зоне Shorts")
        if self.summary.text_px < self.text_min_px:
            raise ValueError(f"подписи сводки кеглем {self.summary.text_px:g} — мельче {self.text_min_px:g}")
        if self.pins.text_px < self.text_min_px:
            raise ValueError(f"метки мест кеглем {self.pins.text_px:g} — мельче {self.text_min_px:g}")
        frames = self.timer_s * self.frame.fps  # секундомер и звук часов идут кадрами: отсчёт обязан сойтись до кадра
        if abs(frames - round(frames)) > FRAME_TOLERANCE:
            raise ValueError(f"таймер {self.timer_s:g} с не сходится до кадра при {self.frame.fps} к/с")
        return self


class SubtitleConfig(Strict):
    """Пределы титра (`docs/ARCHIVE/TZ-release.md`, ФТ-3): по принятым нормам английских субтитров."""

    line_chars: int = Field(gt=0)  # знаков в строке
    lines: int = Field(gt=0)  # строк в титре
    min_s: float = Field(gt=0)  # короче титр не показывается
    max_s: float = Field(gt=0)  # дольше титр не показывается
    gap_s: float = Field(ge=0)  # зазор между титрами

    @model_validator(mode="after")
    def _span(self) -> Self:
        if self.min_s >= self.max_s:
            raise ValueError(f"показ титра от {self.min_s:g} до {self.max_s:g} с — пустой промежуток")
        return self


class SubtitlesConfig(Strict):
    """Субтитры серии (`docs/ARCHIVE/TZ-subtitles-ru.md`): пределы английских и русских титров — отдельно, чтобы
    менять одни, не задевая других."""

    en: SubtitleConfig
    ru: SubtitleConfig
    dense: int = Field(gt=0)  # сколько самых плотных русских титров напечатать: их смотрят глазами


class CoverConfig(Strict):
    """Обложка серии (`docs/ARCHIVE/TZ-release.md`, ФТ-6)."""

    min_px: float = Field(gt=0)  # слова не мельче, в точках кадра: иначе в миниатюре их не прочесть
    badge: float = Field(ge=0, lt=1)  # доля ширины справа под плашкой YouTube с длиной ролика: слова кончаются левее


class ReleaseConfig(Strict):
    """Выход серии на YouTube: субтитры и обложка (`docs/ARCHIVE/TZ-release.md`)."""

    subtitles: SubtitlesConfig
    cover: CoverConfig


class Config(Strict):
    voicing: VoicingConfig
    graphics: GraphicsConfig
    sound: SoundConfig
    shorts: ShortsConfig
    release: ReleaseConfig


def work_graphics(config: Config, short: bool) -> GraphicsConfig:
    """Настройки картинки работы: у загадки свой кадр, черновик и наименьший кегль, остальное — как у серии."""
    graphics = config.graphics
    if not short:
        return graphics
    shorts = config.shorts
    draft = graphics.draft.model_copy(update={"height": shorts.draft_height})
    text = graphics.text.model_copy(update={"min_px": shorts.text_min_px})
    return graphics.model_copy(update={"frame": shorts.frame, "draft": draft, "text": text})


def read_yaml(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DetectiveError(f"нет файла {path}") from exc
    except yaml.YAMLError as exc:
        raise DetectiveError(f"{path} не разобран: {exc}") from exc


def load[M: BaseModel](path: Path, model: type[M]) -> M:
    try:
        return model.model_validate(read_yaml(path))
    except ValidationError as exc:
        raise DetectiveError(f"{path} не по форме: {exc}") from exc
