// Задание: что и на каких кадрах рисовать. Его пишет tools/src/detective/graphics/jobs.py.

export interface Event {
  kind: 'write' | 'circle' | 'tick' | 'flash';
  value: number | string | [number, number];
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

export type AnyView = PictureView | InventoryView | TitleView | CardView;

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
