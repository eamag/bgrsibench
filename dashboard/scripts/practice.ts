import { createReadStream, existsSync, readFileSync, statSync } from 'node:fs';
import type { IncomingMessage } from 'node:http';
import { extname, resolve, sep } from 'node:path';
import { loadEnv, type Plugin } from 'vite';

// Only the local dev server may serve the existing self-contained practice page.
// Never import the bundle into the app, copy it to static, or serve its directory.
const arena = resolve(process.env.BOARDGAME_ARENA_DIR || '.practice/arena');
const bundle = resolve(arena, 'index.html');
const local = new Set(['127.0.0.1', '::1', '::ffff:127.0.0.1']);

function loopback(req: IncomingMessage) {
  return (
    ['GET', 'HEAD'].includes(req.method ?? '') &&
    local.has(req.socket.remoteAddress ?? '') &&
    /^(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$/.test(req.headers.host ?? '')
  );
}

// Optional local builds of Ashen Concord (Dune: Imperium). The dev server
// serves it loopback-only so /play/dune can frame it without copying files
// into the dashboard bundle. Model weights and VCS internals stay blocked.
const duneRoot = resolve(process.env.BOARDGAME_DUNE_DIR || '.practice/dune');
const duneApp = resolve(duneRoot, 'app.html');
const botsRoot = resolve(arena, 'bots');
const blockedSegments = new Set(['.git', 'downloads', 'extracted_model', 'server']);
const duneTypes: Record<string, string> = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.wasm': 'application/wasm',
  '.data': 'application/octet-stream',
  '.json': 'application/json',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.webp': 'image/webp',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.mp3': 'audio/mpeg',
  '.wav': 'audio/wav',
  '.ogg': 'audio/ogg',
  '.webmanifest': 'application/manifest+json',
  '.md': 'text/markdown; charset=utf-8',
  '.woff2': 'font/woff2',
  '.woff': 'font/woff',
  '.ttf': 'font/ttf',
  '.otf': 'font/otf',
  '.ico': 'image/x-icon'
};

export function practice(): Plugin {
  return {
    name: 'local-practice',
    apply: 'serve',
    configureServer(server) {
      // Only the operator's dev server has a run index. The file stays outside this site.
      const { BOARDGAME_RUN_INDEX: index } = loadEnv(
        server.config.mode,
        server.config.root,
        'BOARDGAME_RUN_INDEX'
      );
      server.middlewares.use((req, res, next) => {
        if (req.url !== '/_local/runs') return next();
        res.setHeader('Cache-Control', 'no-store');
        res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
        if (!loopback(req) || req.headers['sec-fetch-site'] !== 'same-origin') {
          res.writeHead(404).end();
          return;
        }
        res.setHeader('Content-Type', 'application/json');
        res.end(index && existsSync(index) ? readFileSync(index) : '[]');
      });
      server.middlewares.use((req, res, next) => {
        if (req.url !== '/_local/practice') return next();
        res.setHeader('Cache-Control', 'no-store');
        res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
        res.setHeader('X-Frame-Options', 'SAMEORIGIN');
        if (!loopback(req)) {
          res.writeHead(404).end();
          return;
        }
        if (!existsSync(bundle)) {
          res.writeHead(req.method === 'HEAD' ? 204 : 404).end();
          return;
        }
        res.setHeader('X-Practice', 'available');
        res.setHeader('Content-Type', 'text/html; charset=utf-8');
        res.end(req.method === 'HEAD' ? undefined : readFileSync(bundle));
      });
      server.middlewares.use((req, res, next) => {
        const pathname = (req.url ?? '').split('?')[0];
        if (pathname !== '/_local/dune' && !pathname.startsWith('/_local/dune/')) return next();
        res.setHeader('Cache-Control', 'no-store');
        res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
        res.setHeader('X-Frame-Options', 'SAMEORIGIN');
        if (!loopback(req)) {
          res.writeHead(404).end();
          return;
        }
        if (pathname === '/_local/dune') {
          res.writeHead(301, { Location: '/_local/dune/' }).end();
          return;
        }
        const duneAvailable =
          existsSync(resolve(duneRoot, 'app.html')) || existsSync(resolve(duneRoot, 'index.html'));
        if (!duneAvailable) {
          res.writeHead(req.method === 'HEAD' ? 204 : 404).end();
          return;
        }
        let rel: string;
        try {
          rel = decodeURIComponent(pathname.slice('/_local/dune/'.length));
        } catch {
          res.writeHead(404).end();
          return;
        }
        if (
          rel.includes('\0') ||
          rel
            .split('/')
            .some((segment) => segment === '..' || blockedSegments.has(segment.toLowerCase()))
        ) {
          res.writeHead(404).end();
          return;
        }
        const duneDefault = existsSync(duneApp) ? 'app.html' : 'index.html';
        const target = resolve(
          duneRoot,
          rel === '' ? duneDefault : rel.endsWith('/') ? rel + 'index.html' : rel
        );
        if (target !== duneRoot && !target.startsWith(duneRoot + sep)) {
          res.writeHead(404).end();
          return;
        }
        let size: number;
        try {
          const stat = statSync(target);
          if (!stat.isFile()) throw new Error('not a file');
          size = stat.size;
        } catch {
          res.writeHead(404).end();
          return;
        }
        res.setHeader('X-Dune-Local', 'available');
        res.setHeader(
          'Content-Type',
          duneTypes[extname(target).toLowerCase()] ?? 'application/octet-stream'
        );
        res.setHeader('Content-Length', size);
        if (req.method === 'HEAD') {
          res.end();
          return;
        }
        const stream = createReadStream(target);
        stream.on('error', () => res.destroy());
        stream.pipe(res);
      });
      server.middlewares.use((req, res, next) => {
        const pathname = (req.url ?? '').split('?')[0];
        if (!pathname.startsWith('/_local/bots/')) return next();
        res.setHeader('Cache-Control', 'no-store');
        res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
        res.setHeader('X-Frame-Options', 'SAMEORIGIN');
        if (!loopback(req)) {
          res.writeHead(404).end();
          return;
        }
        const name = pathname.slice('/_local/bots/'.length);
        if (!/^[a-z0-9_-]+\.wasm$/i.test(name)) {
          res.writeHead(404).end();
          return;
        }
        const target = resolve(botsRoot, name);
        if (!target.startsWith(botsRoot + sep) || !existsSync(target)) {
          res.writeHead(req.method === 'HEAD' ? 204 : 404).end();
          return;
        }
        const stat = statSync(target);
        res.setHeader('X-Bot-Local', 'available');
        res.setHeader('Content-Type', 'application/wasm');
        res.setHeader('Content-Length', stat.size);
        if (req.method === 'HEAD') {
          res.end();
          return;
        }
        const stream = createReadStream(target);
        stream.on('error', () => res.destroy());
        stream.pipe(res);
      });
    }
  };
}
