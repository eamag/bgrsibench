// Draws the link preview of each current game page (static/og/<id>.jpg). Run `bun run build` first:
// the icon and colors come from the built page.
import assert from 'node:assert/strict';
import { chromium } from '@playwright/test';
import { mkdirSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import type { GameInfo } from './guides.ts';

const path = (name: string) => fileURLToPath(new URL('../' + name, import.meta.url));
const read = (name: string) => readFileSync(path(name), 'utf8');
const data = (file: string, type: string) =>
  `data:${type};base64,${readFileSync(path(file)).toString('base64')}`;
const font = data(
  'node_modules/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2',
  'font/woff2'
);
const logo = data('static/mark.svg', 'image/svg+xml');
const escape = (text: string) => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;');
const games: GameInfo[] = JSON.parse(read('src/lib/generated/games.json'));

mkdirSync(path('static/og'), { recursive: true });
const browser = await chromium.launch();
try {
  const tab = await browser.newPage({ viewport: { width: 1200, height: 630 } });
  for (const game of games) {
    const html = read(`.svelte-kit/cloudflare/client/games/${game.id}.html`);
    const head = html.slice(html.indexOf('class="page-head'));
    const [, color, tint] = head.match(/--mark: ?(#\w+); ?--mark-tint: ?(#\w+)/) ?? [];
    const icon = head.match(/<svg[\s\S]*?<\/svg>/)?.[0];
    assert(color && tint && icon, 'No icon on the page of ' + game.id);
    await tab.setContent(`<!doctype html><style>
@font-face { font-family: Inter; font-weight: 100 900; src: url(${font}) format('woff2'); }
* { margin: 0; box-sizing: border-box; }
body { width: 1200px; height: 630px; overflow: hidden; font-family: Inter; color: #19192c;
  background: linear-gradient(105deg, #faf9ff, #ebe5ff); padding: 60px 72px 56px;
  display: flex; flex-direction: column; }
.brand { display: flex; align-items: center; gap: 16px; font-size: 34px; font-weight: 740; letter-spacing: -0.044em; }
.brand img { width: 62px; }
.main { flex: 1; display: flex; align-items: center; justify-content: space-between; gap: 56px; }
h1 { font-size: ${game.title.length > 16 ? 70 : 100}px; line-height: 1.04; font-weight: 760; letter-spacing: -0.045em; }
p { margin-top: 24px; font-size: 32px; line-height: 1.35; color: #43475e; text-wrap: balance; }
.icon { flex: none; width: 270px; height: 270px; border-radius: 56px; display: grid; place-items: center;
  color: ${color}; background: ${tint}; box-shadow: 0 26px 60px #2a17742b; }
.icon svg { width: 160px; height: 160px; }
.url { font-size: 25px; font-weight: 650; color: #5a35ce; }
</style>
<div class="brand"><img src="${logo}">BoardGameRSIBench</div>
<div class="main"><div><h1>${escape(game.title)}</h1>
<p>${game.open ? 'Already built a bot? Enter it against bots written by AI agents.' : 'Bots written by AI agents play each other.'}</p></div>
<div class="icon">${icon}</div></div>
<div class="url">bgrsibench.eamag.me/games/${game.id}</div>`);
    await tab.evaluate(() => document.fonts.ready);
    await tab.screenshot({ path: path(`static/og/${game.id}.jpg`), type: 'jpeg', quality: 85 });
  }
} finally {
  await browser.close();
}
