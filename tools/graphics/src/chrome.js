// Chrome на Windows: страницу рисует его видеокарта, в WSL её нет.
import { spawn } from 'node:child_process';
import { setTimeout as wait } from 'node:timers/promises';
import puppeteer from 'puppeteer-core';

const POLL_MS = 250;

/**
 * @param {{ program: string, port: number, profile: string, startMs: number, frameMs: number }} options
 */
export async function openChrome({ program, port, profile, startMs, frameMs }) {
  const flags = ['--headless=new', '--no-first-run', '--hide-scrollbars'];
  const chrome = spawn(
    program,
    [...flags, `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, 'about:blank'],
    { stdio: 'ignore' },
  );
  /** @type {string | undefined} */
  let failure;
  chrome.on('error', (error) => {
    failure = error.message;
  });
  const until = Date.now() + startMs;
  while (Date.now() < until && failure === undefined) {
    try {
      return await puppeteer.connect({ browserURL: `http://127.0.0.1:${port}`, protocolTimeout: frameMs });
    } catch {
      await wait(POLL_MS);
    }
  }
  chrome.kill();
  throw new Error(failure ? `Chrome не запустился: ${failure}` : `Chrome не ответил за ${startMs / 1000} с`);
}
