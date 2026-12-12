// Рисует недостающие кадры заданий:
//   node render.js --root <проект> --chrome <программа> --port <порт> --profile <папка> --start-s <с> --frame-s <с> <задание>…
import fs from 'node:fs';
import path from 'node:path';
import { parseArgs } from 'node:util';
import { openChrome } from './chrome.js';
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
    try {
      await page.evaluate((view, frame) => window.film?.open(view, frame), shot.view, job.frame);
      for (const still of shot.stills) {
        const url = await page.evaluate((number) => window.film?.still(number), still.frame);
        save(path.join(root, still.file), fromDataUrl(url ?? ''));
      }
    } catch (error) {
      throw new Error(`план ${shot.label}: ${error instanceof Error ? error.message : error}`, { cause: error });
    }
    console.log(`план ${shot.label} — кадров ${shot.stills.length}`);
  }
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
