// Файлы для страницы — и только те, что ей нужны: в корне проекта лежат и секреты.
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';

const OPEN = ['tools/graphics/', 'out/'];
/** @type {Record<string, string>} */
const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json',
  '.jpg': 'image/jpeg',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
  '.woff2': 'font/woff2',
};

/**
 * Файл, который просят, или null, если отдавать его нельзя.
 * @param {string} root
 * @param {string} url
 */
export function resolve(root, url) {
  const asked = path.posix.normalize(decodeURIComponent(url.split('?')[0])).replace(/^\/+/, '');
  return OPEN.some((folder) => asked.startsWith(folder)) ? path.join(root, asked) : null;
}

/**
 * @param {string} root
 * @returns {Promise<{ url: string, close: () => void }>}
 */
export function serve(root) {
  const server = http.createServer((request, response) => {
    const file = resolve(root, request.url ?? '');
    if (file === null) {
      response.writeHead(403).end();
      return;
    }
    fs.readFile(file, (error, data) => {
      if (error) response.writeHead(404).end();
      else response.writeHead(200, { 'Content-Type': TYPES[path.extname(file)] ?? 'application/octet-stream' }).end(data);
    });
  });
  return new Promise((ready) => {
    server.listen(0, '127.0.0.1', () => {
      const address = /** @type {import('node:net').AddressInfo} */ (server.address());
      ready({ url: `http://127.0.0.1:${address.port}`, close: () => server.close() });
    });
  });
}
