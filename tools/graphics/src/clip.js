// Ролик плана: кадры страницы уходят в ffmpeg. Файл появляется, только когда записан целиком.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { temporary } from './jobs.js';

/**
 * @param {string} file куда записать ролик
 * @param {number} fps
 * @param {string[]} encode как сжимать: всё, что идёт в ffmpeg после входа
 */
export function openClip(file, fps, encode) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = temporary(file);
  const input = ['-f', 'image2pipe', '-c:v', 'mjpeg', '-framerate', String(fps), '-i', '-'];
  const ffmpeg = spawn('ffmpeg', ['-v', 'error', ...input, ...encode, '-y', tmp], { stdio: ['pipe', 'ignore', 'pipe'] });
  let complaint = '';
  ffmpeg.stderr.on('data', (data) => {
    complaint += data;
  });
  // ffmpeg, который упал, больше не читает: об этом скажет его код, а не ошибка записи.
  ffmpeg.stdin.on('error', () => {});
  /** @type {Promise<number>} */
  const closed = new Promise((done) => {
    ffmpeg.on('error', (error) => {
      complaint ||= error.message;
      done(-1);
    });
    ffmpeg.on('close', (code) => done(code ?? -1));
  });
  const remove = () => fs.rmSync(tmp, { force: true });

  return {
    /** @param {Buffer} frame кадр JPEG */
    async write(frame) {
      if (!ffmpeg.stdin.write(frame)) {
        await Promise.race([new Promise((done) => ffmpeg.stdin.once('drain', done)), closed]);
      }
    },

    async finish() {
      ffmpeg.stdin.end();
      const code = await closed;
      if (code !== 0) {
        remove();
        throw new Error(`ffmpeg: ${complaint.trim() || `код ${code}`}`);
      }
      fs.renameSync(tmp, file);
    },

    // Ролик выбрасывается, поэтому ffmpeg не дописывает его, а гибнет сразу: на просьбу закончить он ждал бы
    // кадров, которых не будет. Файл убирается, когда ffmpeg его уже отпустил: на диске Windows открытый не удалить.
    async abort() {
      ffmpeg.stdin.destroy();
      ffmpeg.kill('SIGKILL');
      await closed;
      remove();
    },
  };
}
