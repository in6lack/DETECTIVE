// Рисует недостающие кадры и ролики заданий:
//   node render.js --root <проект> --chrome <программа> --port <порт> --profile <папка> --start-s <с> --frame-s <с> <задание>…
import fs from 'node:fs';
import path from 'node:path';
import { parseArgs } from 'node:util';
import { openChrome } from './chrome.js';
import { openClip } from './clip.js';
import { watchGl } from './guard.js';
import { fromDataUrl, isSoftware, pending, save } from './jobs.js';
import { serve } from './server.js';

/** @import { Job } from '../page/types.js' */
/** @import { Page } from 'puppeteer-core' */

const PAGE = '/tools/graphics/page/index.html';

const { values, positionals } = parseArgs({
  options: {
    root: { type: 'string' },
    chrome: { type: 'string' },
    port: { type: 'string' },
    profile: { type: 'string' },
    'start-s': { type: 'string' },
    'frame-s': { type: 'string' },
  },
  allowPositionals: true,
});

/** @param {keyof typeof values} name */
function option(name) {
  const value = values[name];
  if (value === undefined) throw new Error(`не задано --${name}`);
  return value;
}

/**
 * @param {Page} page
 * @param {Job} job
 * @param {string} root
 */
async function draw(page, job, root) {
  await page.setViewport({ width: job.frame.width, height: job.frame.height });
  for (const shot of pending(job, root)) {
    const began = Date.now();
    try {
      await page.evaluate((view, frame) => window.film?.open(view, frame), shot.view, job.frame);
      for (const still of shot.stills) {
        save(path.join(root, still.file), await frame(page, still.frame));
      }
      if (shot.clip !== null) await record(page, shot.view.length, path.join(root, shot.clip), job);
    } catch (error) {
      throw new Error(`план ${shot.label}: ${error instanceof Error ? error.message : error}`, { cause: error });
    }
    const drawn = shot.clip === null ? `кадров ${shot.stills.length}` : `ролик, кадров ${shot.view.length}`;
    console.log(`план ${shot.label} — ${drawn} за ${((Date.now() - began) / 1000).toFixed(1)} с`);
  }
}

/**
 * Кадр плана, открытого на странице.
 * @param {Page} page
 * @param {number} number
 */
async function frame(page, number) {
  const { still, lost } = await page.evaluate((n) => ({ still: window.film?.still(n), lost: window.lostGl?.() }), number);
  if (lost !== false) throw new Error(`видеокарта отпала на кадре ${number}: запустите команду ещё раз`);
  return fromDataUrl(still ?? '');
}

/**
 * Все кадры плана — в ролик.
 * @param {Page} page
 * @param {number} length
 * @param {string} file
 * @param {Job} job
 */
async function record(page, length, file, job) {
  const clip = openClip(file, job.frame.fps, job.encode);
  try {
    for (let number = 0; number < length; number++) await clip.write(await frame(page, number));
  } catch (error) {
    await clip.abort();
    throw error;
  }
  await clip.finish();
}

async function main() {
  const root = option('root');
  const frameMs = Number(option('frame-s')) * 1000;
  const server = await serve(root);
  try {
    const browser = await openChrome({
      program: option('chrome'),
      port: Number(option('port')),
      profile: option('profile'),
      startMs: Number(option('start-s')) * 1000,
      frameMs,
    });
    try {
      const page = await browser.newPage();
      /** @type {string[]} */
      const complaints = [];
      page.on('pageerror', (error) => complaints.push(String(error)));
      page.on('requestfailed', (request) => complaints.push(`не загрузилось ${request.url()}`));
      await page.evaluateOnNewDocument(`(${watchGl})()`);
      await page.goto(server.url + PAGE);
      await page
        .waitForFunction(() => window.film !== undefined, { timeout: frameMs })
        .catch(() => {
          throw new Error(`страница не открылась: ${complaints.join('; ') || 'причина неизвестна'}`);
        });
      const gpu = (await page.evaluate(() => window.film?.gpu())) ?? '';
      if (isSoftware(gpu)) throw new Error(`Chrome рисует процессором, а не видеокартой (${gpu || 'WebGL нет'})`);
      for (const file of positionals) {
        await draw(page, /** @type {Job} */ (JSON.parse(fs.readFileSync(file, 'utf8'))), root);
      }
    } finally {
      await browser.close();
    }
  } finally {
    server.close();
  }
}

try {
  await main();
  process.exit(0);
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
}
