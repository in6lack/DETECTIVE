// Задания и готовые кадры на диске.
import fs from 'node:fs';
import path from 'node:path';

/** @import { Job, Shot } from '../page/types.js' */

/**
 * Что осталось нарисовать: готовые кадры и ролики пропускаются.
 * @param {Job} job
 * @param {string} root
 * @returns {Shot[]}
 */
export function pending(job, root) {
  /** @param {string} file */
  const missing = (file) => !fs.existsSync(path.join(root, file));
  return job.shots
    .map((shot) => ({
      ...shot,
      stills: shot.stills.filter((still) => missing(still.file)),
      clip: shot.clip !== null && missing(shot.clip) ? shot.clip : null,
    }))
    .filter((shot) => shot.stills.length > 0 || shot.clip !== null);
}

/**
 * Где пишется файл, пока он не готов.
 * @param {string} file
 */
export function temporary(file) {
  const { dir, name, ext } = path.parse(file);
  return path.join(dir, `.${name}.${process.pid}.tmp${ext}`);
}

/**
 * Записать файл целиком или никак: оборванный кадр готовым не считается.
 * @param {string} file
 * @param {Buffer} data
 */
export function save(file, data) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = temporary(file);
  fs.writeFileSync(tmp, data);
  fs.renameSync(tmp, file);
}

/**
 * Содержимое картинки из data URL.
 * @param {string} url
 */
export function fromDataUrl(url) {
  const [head, body] = url.split(',');
  if (!head.startsWith('data:image/jpeg') || !body) throw new Error('страница не отдала кадр');
  return Buffer.from(body, 'base64');
}

const SOFTWARE = /swiftshader|llvmpipe|basic render|warp|software/i;

/**
 * Рисует процессор, а не видеокарта.
 * @param {string} renderer
 */
export function isSoftware(renderer) {
  return renderer === '' || SOFTWARE.test(renderer);
}
