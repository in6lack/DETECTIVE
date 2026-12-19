// Задание: что и на каких кадрах рисовать. Его пишет tools/src/detective/graphics/jobs.py.

export interface Event {
  kind: 'write' | 'circle' | 'tick' | 'flash' | 'pin' | 'note' | 'thread' | 'snap' | 'turn' | 'clock' | 'walk' | 'timer' | 'paper' | 'fade' | 'underline';
  value: number | string | [number, number] | boolean;
  start: number; // кадры от начала плана
  end: number;
  tick?: number; // у часов: кадров между тиками, стрелка прыгает на каждом
  draw?: number; // у черты под строкой: за сколько кадров её проводят
  fade?: number; // и за сколько кадров она бледнеет после end
}

// Лицо на картинке, в долях её размера.
export interface Face {
  at: [number, number]; // середина
  size: [number, number]; // полуоси
  strength: number;
}

interface View {
  length: number; // кадров в плане
  events: Event[];
}

export interface PictureView extends View {
  kind: 'picture';
  image: string; // путь от корня проекта
  faces: Face[];
  zoom: [number, number];
  focus: [number, number];
  weather: 'rain' | 'fog' | null;
  dim: number;
}

// Положение камеры сцены: где, куда смотрит, угол обзора по вертикали в градусах.
export interface Pose {
  at: [number, number, number];
  look: [number, number, number];
  fov: number;
}

// Камера плана: идёт от from к to и кончает ход на кадре settle; без to стоит.
export interface Camera {
  from: Pose;
  to: Pose | null;
  settle: number;
}

// Картинка загадки: собранная сцена (путь от корня проекта), камера, панель комикса, надпись.
export interface SceneView extends View {
  kind: 'scene';
  scene: string;
  camera: Camera;
  near: number; // ближняя плоскость камеры, м
  look: ComicLook;
  caption?: string; // надпись рубрики поверх плана
  smallest?: number; // и кегль, мельче которого она не бывает
  stopwatch?: Stopwatch; // у плана с таймером загадки
  zones: Zones; // что закрывает интерфейс Shorts
  targets?: Record<string, Target>; // цели обводки плана по именам
  circle?: CircleLook; // и как их обводят
  summary?: Summary; // у плана сводки
  pins?: PinsLook; // у картинки с метками мест: их вид, сами метки — в сцене
}

// Метка места на картинке загадки (docs/ARCHIVE/TZ-pins.md): подпись серединой в label, выноска к месту at, метры сцены.
export interface Pin {
  text: string;
  at: [number, number, number];
  label: [number, number, number];
}

// Вид меток мест: подписи и выноски — как у сводки.
export interface PinsLook {
  text_px: number;
  label_px: number;
  line_px: number;
  ink: string;
  paper: string;
}

// Сводка улик: схема из сцены (цепочки следов, версия подозреваемого, подписи), обводки улик ответа, вид подписей и
// линий.
export interface Summary {
  trails: SummaryTrail[];
  claim: SummaryClaim | null;
  notes: SummaryNote[];
  circles: Event[];
  text_px: number;
  label_px: number;
  trail_px: number;
  line_px: number;
  dash_px: [number, number];
  ink: string;
  paper: string;
  section?: Section; // сводка-разрез (docs/ARCHIVE/TZ-sightlines.md); нет — схема на земле
  sight_px?: number; // у разреза: толщина линии взгляда
  stop_px?: number; // штрих обрыва
  grey?: number; // доля туши заливки сечений — средний тон комикса
}

// Разрез улицы из сцены: окно чертежа в метрах (z поперёк улицы, y вверх), куда смотрит камера вдоль x, сечения и
// предметы за разрезом — прямоугольники [z0, y0, z1, y1], фигурки и линии взгляда.
export interface Section {
  frame: { z: [number, number]; y: [number, number] };
  facing: number;
  cuts: [number, number, number, number][];
  beyond: [number, number, number, number][];
  figures: SectionFigure[];
  sights: SectionSight[];
}

// Фигурка в разрезе: силуэт её предмета сцены, где стоит поперёк улицы, низ и рост, м.
export interface SectionFigure {
  id: string;
  z: number;
  base: number;
  height: number;
}

// Линия взгляда: от глаз eye до to — преграды stop или цели (stop null); растёт с кадра start до end.
export interface SectionSight {
  who: string;
  eye: [number, number, number];
  to: [number, number, number];
  stop: string | null;
  start: number;
  end: number;
}

// Цепочка следов на схеме: путь по снегу, тон полосы (доля туши), подпись и точка выноски, метры сцены.
export interface SummaryTrail {
  id: string;
  text: string;
  path: [number, number, number][];
  at: [number, number, number];
  label: [number, number, number];
  tone: number;
}

// Версия подозреваемого: ломаная пунктиром со стрелкой и подпись.
export interface SummaryClaim {
  text: string;
  path: [number, number, number][];
  label: [number, number, number];
}

// Короткая подпись: выноска к точке at, подпись серединой в label.
export interface SummaryNote {
  text: string;
  at: [number, number, number];
  label: [number, number, number];
}

// Что закрывает интерфейс Shorts: доли кадра от каждого края.
export interface Zones {
  top: number;
  bottom: number;
  left: number;
  right: number;
}

// Цель обводки: точки в метрах сцены и предметы, которые её не закрывают, — она сама.
export interface Target {
  points: [number, number, number][];
  own: string[];
}

// Красный карандаш загадки: полуоси овала к половине охвата цели и не меньше min_px; закрыто больше доли hidden точек
// (чужая поверхность ближе точки больше чем на depth_m) — отказ.
export interface CircleLook {
  pad: number;
  min_px: number;
  hidden: number;
  depth_m: number;
}

// Взгляд камерой: точка сцены — в точку кадра и расстояние вдоль оси камеры, м.
export type Eye = (point: [number, number, number]) => [number, number, number];

// Проход «кто где»: что видно в точке кадра — номер предмета сцены с единицы (0 — пусто) и как далеко, м; вне
// прочитанного прямоугольника — null.
export type Whom = (x: number, y: number) => { thing: number; far: number } | null;

// Секундомер таймера загадки: середина циферблата в долях кадра, радиус и краски.
export interface Stopwatch {
  at: [number, number];
  radius_px: number;
  ink: string;
  paper: string;
  grey: string;
}

// Реплика под планом: роль, слова, кадр первого слова от начала плана; speaker — фигурка, к которой хвост пузыря.
export interface Spoken {
  role: string;
  text: string;
  start: number;
  speaker: string | null;
}

// Комикс: панель на весь кадр, тушь и растр, подписи и пузыри (tools/config.yaml, shorts.comic).
// Проходы кадра сцены для комикса, во весь кадр: свет (RGBA), предмет каждой точки плоским цветом, нормали (RGBA).
export interface Passes {
  lit: Uint8ClampedArray;
  ids: Uint32Array;
  normals: Uint8ClampedArray;
}

export interface ComicLook {
  margin_px: number;
  border_px: number;
  line_px: number; // толщина контура, точек кадра
  crease: number; // грань ломается контуром, если повёрнута больше, градусы
  soften_px: number; // свет смягчается квадратом такого радиуса до порогов: края пятен — кривой
  black: number; // темнее — сплошная тушь (яркость 0–1)
  white: number; // светлее — чистая бумага
  grey: number; // между ними — ровная заливка: доля туши
  ink: string;
  paper: string;
  text_px: number;
  box: number;
  bottom: number;
  head: number;
  smallest: number;
  lines: Spoken[];
}

// Габарит части предмета: x0, y0, z0, x1, y1, z1, метры. Его считает tools/src/detective/graphics/scenery.py.
export type Box = [number, number, number, number, number, number];

// Предмет собранной сцены: поля его вида из scene.yaml, габариты частей, горит ли он; у фигурки — силуэт и толщина.
export interface Thing {
  id: string;
  kind: string;
  parts: Record<string, Box>;
  lit?: boolean;
  tone?: number;
  shine?: number;
  [field: string]: unknown;
}

// Мокрая земля картинки: тон камня — доля сухого, блеск от матового 0 (docs/ARCHIVE/TZ-rain.md).
export interface Wet {
  darken: number;
  shine: number;
}

// Дождь картинки: косые струи кусками мира вокруг камеры (docs/ARCHIVE/TZ-rain.md; поля — tools/config.yaml, shorts.weather.rain).
export interface Rain {
  density: number;
  length: number;
  width_px: number;
  speed: number;
  slant: number;
  cell: number;
  reach: number;
  clear: number;
  height: number;
  tone: number;
}

// Сцена, собранная для страницы: время суток, снег, мокрая ли земля, дождь, цвет огней, видимые предметы.
export interface Stage {
  time: 'night' | 'dawn';
  snow: { lying: boolean; falling: boolean };
  wet?: Wet; // земля мокрая; нет — сухая
  rain?: Rain; // идёт дождь; нет — не идёт
  warm: string;
  objects: Thing[];
  pins?: Pin[]; // метки мест картинки; нет — картинка без них
}

export interface InventoryLine {
  number: number;
  text: string;
  evidence: string | null;
  image: string | null;
  faces: Face[];
  crop: [number, number, number, number] | null;
  missing: string | null; // что было бы нарисовано, если бы картинка была
}

export interface InventoryView extends View {
  kind: 'inventory';
  lines: InventoryLine[];
  written: number; // сколько первых строк уже на листе
  full: string | null;
  reveal: number; // кадров, за которые проступает улика
  smallest: number; // кегль, мельче которого надписей не бывает
}

// Карточка человека на листе Киры: slot — место по кругу, −1 — середина.
export interface SheetCard {
  name: string;
  slot: number;
  title: string;
  image: string | null;
  faces: Face[];
  crop: [number, number, number, number] | null;
  missing: string | null;
}

// Прозвище: рубашкой вверх — title и sum; перевёрнутое — портрет хозяина (card).
export interface SheetNickname {
  name: string;
  slot: number;
  title: string;
  sum: string;
  card: SheetCard | null;
}

// Строка описи или заметка: row — место в столбце.
export interface SheetLine {
  name: string;
  row: number;
  text: string;
}

export interface SheetView extends View {
  kind: 'sheet';
  slots: { ring: number; rows: number; tags: number }; // сколько мест у листа этого дела
  cards: SheetCard[]; // всё, что бывает на листе за план; что появится, говорят события
  nicknames: SheetNickname[];
  lines: SheetLine[];
  notes: SheetLine[];
  turned: string[]; // перевёрнуты с начала плана
  threads: string[]; // натянуты с начала плана
  close: string | null;
  smallest: number; // надписи не мельче
}

export interface DocumentRow {
  text: string | null;
  right: string | null;
  head: string | null;
  scrawl: boolean;
  name: string | null;
  column: 0 | 1 | null; // столбец страницы блокнота; null у всех строк — сплошной список
}

export interface DocumentView extends View {
  kind: 'document';
  paper: 'ledger' | 'print' | 'notebook';
  hand: 'kira' | 'jimmy' | 'hale' | 'typed' | 'print';
  heading: string | null;
  rows: DocumentRow[];
  close: string | null;
  smallest: number;
}

// План дома: всё в футах от левого верхнего угла этажа.
export type Point = [number, number];
export type Rect = [number, number, number, number]; // слева, сверху, ширина, высота

export interface Spot {
  floor: string;
  at: Point;
}

// Вещь на плане, знаком сверху.
export interface HouseThing extends Spot {
  name: string;
  kind: 'vase' | 'nail';
}

export interface Walk {
  who: string;
  through: string[]; // места из places
}

export interface Dot {
  name: string;
  label: string;
  at: string | null; // где стоит с начала плана; null — появится там, откуда пойдёт
}

export interface HouseView extends View {
  kind: 'house';
  floors: { name: string; title: string }[]; // слева направо
  rooms: { floor: string; box: Rect }[];
  doors: { floor: string; line: [Point, Point] }[];
  stairs: { floor: string; box: Rect; run: 'x' | 'y'; steps: number }[]; // идут вдоль run, концы открыты
  labels: { floor: string; at: Point; text: string }[];
  things: HouseThing[];
  places: Record<string, Spot>; // только те, где стоят и через которые идут точки плана
  dots: Dot[];
  routes: Record<string, Walk>;
  slots: number; // сколько мест для карточек
  cards: SheetCard[]; // всё, что лежит за план; что появится, говорят события
  smallest: number;
}

// Хронология: минуты от начала шкалы.
export interface HoursSpan {
  from: number;
  to: number;
  text: string; // «9.30–9.42»
}

export interface HoursView extends View {
  kind: 'hours';
  hand: 'kira' | 'jimmy' | 'hale' | 'typed' | 'print';
  heading: string | null;
  minutes: number; // минут на шкале
  ticks: { at: number; text: string }[];
  window: HoursSpan | null;
  rows: { name: string; title: string; out: HoursSpan[] }[];
  smallest: number;
}

export interface TitleView extends View {
  kind: 'title';
  title: string;
  above: string | null;
  below: string | null;
  smallest: number;
}

// Лист лиц: рисует команда faces; кадр 0 — вся картинка, кадр N — лицо N.
export interface FacesView extends View {
  kind: 'faces';
  image: string; // путь от корня проекта
  faces: Face[];
}

// Обложка серии: один кадр, его рисует команда cover (docs/ARCHIVE/TZ-release.md).
export interface CoverView extends View {
  kind: 'cover';
  image: string; // путь от корня проекта
  faces: Face[];
  words: string | null; // на полосе внизу; нет слов — нет и полосы
  tag: string | null;
  zoom: number; // крупность картинки
  focus: [number, number]; // к какой её точке
  smallest: number; // слова не мельче, в точках кадра
  badge: number; // доля ширины справа, которую закрывает плашка с длиной ролика
}

export interface CardView extends View {
  kind: 'card';
  heading: string;
  about: string;
  must: string[];
  never: string[];
}

export type AnyView =
  | PictureView
  | SceneView
  | InventoryView
  | SheetView
  | DocumentView
  | HouseView
  | HoursView
  | TitleView
  | CardView
  | CoverView
  | FacesView;

export interface Still {
  frame: number;
  file: string;
}

export interface Shot {
  label: string;
  view: AnyView;
  stills: Still[]; // кадры черновика
  clip: string | null; // ролик чистовика: все кадры плана
}

export interface Frame {
  width: number;
  height: number;
  fps: number;
  quality: number;
}

export interface Job {
  frame: Frame;
  encode: string[]; // как сжимать ролик: всё, что идёт в ffmpeg после входа
  shots: Shot[];
}

// Вид готовит всё для плана и отдаёт функцию, которая рисует его кадр.
export type Draw = (g: CanvasRenderingContext2D, frame: number) => void;

// Улика: откуда смотрим, куда, какой объектив, как широк круг света, что на рисунке можно обвести и отметить.
export interface Evidence {
  from: [number, number, number];
  to: [number, number, number];
  lens: number;
  spot: number;
  spots?: Record<string, EvidenceSpot>;
}

// Модуль улики: вид, код геометрии и краски, печать на вещах — имя текстуры в коде и чем она нарисована.
export interface Item {
  view: Evidence;
  code: string;
  prints: Record<string, () => HTMLCanvasElement>;
}

export interface EvidenceSpot {
  circle?: [number, number, number, number];
  tick?: [number, number];
}

export interface Film {
  gpu(): string;
  open(view: AnyView, frame: Frame): Promise<void>;
  still(frame: number): string;
}

declare global {
  interface Window {
    film?: Film;
    lostGl?: () => boolean; // ставит отрисовщик: src/guard.js
  }
}
