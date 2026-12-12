// Задание: что и на каких кадрах рисовать. Его пишет tools/src/detective/graphics/jobs.py.

export interface Event {
  kind: 'write' | 'circle' | 'tick' | 'flash' | 'pin' | 'note' | 'thread' | 'snap' | 'turn' | 'clock';
  value: number | string | [number, number] | boolean;
  start: number; // кадры от начала плана
  end: number;
}

// Лицо на картинке, в долях её размера.
export interface Face {
  at: [number, number]; // середина
  size: [number, number]; // полуоси
  strength: number;
}

interface View {
  length: number; // кадров в плане
  reveal: number; // кадров, за которые проступает улика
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
}

export interface DocumentView extends View {
  kind: 'document';
  paper: 'ledger' | 'print';
  hand: 'kira' | 'jimmy' | 'hale' | 'typed' | 'print';
  heading: string | null;
  rows: DocumentRow[];
  close: string | null;
  smallest: number;
}

export interface TitleView extends View {
  kind: 'title';
  title: string;
  above: string | null;
  below: string | null;
}

export interface CardView extends View {
  kind: 'card';
  heading: string;
  about: string;
  must: string[];
  never: string[];
}

export type AnyView = PictureView | InventoryView | SheetView | DocumentView | TitleView | CardView;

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
  spots?: Record<string, Spot>;
}

export interface Spot {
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
  }
}
