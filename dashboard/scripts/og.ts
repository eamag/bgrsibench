// Draws the link preview (static/og.png) and the touch icon. Rerun after changing the design.
import { chromium } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const path = (name: string) => fileURLToPath(new URL('../' + name, import.meta.url));
const data = (file: string, type: string) =>
  `data:${type};base64,${readFileSync(path(file)).toString('base64')}`;
const font = data(
  'node_modules/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2',
  'font/woff2'
);
const mark = data('static/mark.svg', 'image/svg+xml');

const art = (body: string) => `<svg viewBox="0 0 130 100">${body}</svg>`;
const backgammon = art(
  `<g transform="rotate(-10 65 50)">
  <rect x="12" y="17" width="106" height="74" rx="6" fill="#564477"/>
  <rect x="12" y="12" width="106" height="74" rx="6" fill="#8367af"/>
  <rect x="17" y="17" width="96" height="64" rx="2" fill="#fff3de"/>` +
    Array.from({ length: 10 }, (_, i) => {
      const [a, b] = i % 2 ? ['#d99d75', '#634980'] : ['#634980', '#d99d75'];
      return `<g transform="translate(${18 + i * 9 + (i >= 5 ? 4 : 0)} 17)">
      <path d="M0 0h9L4.5 26Z" fill="${a}"/><path d="M0 64h9L4.5 38Z" fill="${b}"/></g>`;
    }).join('') +
    `<path stroke="#8664aa" stroke-width="5" d="M65 16v66"/>` +
    [
      [23, 22, 3],
      [108, 22, 2],
      [59, 22, 4],
      [72, 76, 2],
      [108, 76, 3],
      [32, 76, 2]
    ]
      .flatMap(([x, y, n], i) =>
        Array.from(
          { length: n },
          (_, j) =>
            `<circle cx="${x}" cy="${y + (y > 50 ? -9 : 9) * j}" r="4.3" fill="${i % 2 ? '#fffaf2' : '#382a51'}" stroke="${i % 2 ? '#bc8d73' : '#271438'}"/>`
        )
      )
      .join('') +
    '</g>'
);
const harmonies = art(
  [
    [30, 50, '#68bca1', '#2d866e'],
    [65, 70, '#6ebad1', '#42839e'],
    [100, 50, '#f0bf6e', '#c88041'],
    [65, 30, '#67b28b', '#348563']
  ]
    .map(
      ([x, y, top, edge]) => `<g transform="translate(${x} ${y})">
      <path d="M-22 0 0 12 22 0v8L0 21-22 8Z" fill="${edge}"/>
      <path d="M-22 0-11-12h22L22 0 11 12h-22Z" fill="${top}" stroke="#ffffff8c" stroke-width="1.5"/></g>`
    )
    .join('') +
    [
      [28, 47, 0.68],
      [65, 28, 1],
      [99, 49, 0.55]
    ]
      .map(
        ([x, y, scale]) => `<g transform="translate(${x} ${y}) scale(${scale})">
        <rect x="-2" y="-10" width="4" height="14" rx="2" fill="#754b31"/>
        <path d="M0-31-10-14h4l-8 11H14L6-14h4Z" fill="#246751"/>
        <path d="M0-31-10-14h4l-8 11H0Z" fill="#459568"/></g>`
      )
      .join('') +
    '<path d="M55 70q4-4 9 0t10 0" stroke="#eaf9ff" stroke-width="2" fill="none" stroke-linecap="round"/>'
);
const dune =
  art(`<circle cx="78" cy="36" r="30" fill="#ffc36d"/><circle cx="35" cy="22" r="7" fill="#e9a75c"/>
<path d="M0 79 22 64 58 55 90 39 130 62V100H0Z" fill="#eab16b"/>
<path d="M36 68 53 40h5l2-12h4l2 11h10l5 18 9 9Z" fill="#a95735"/><path d="m52 66 8-27 2 15 6-15 5 25Z" fill="#7d4131"/>
<path d="M0 78Q35 39 88 65L130 90V100H0Z" fill="#d58149"/><path d="M0 100Q14 92 48 82T130 54V100Z" fill="#ae5438"/>
<path d="M6 100Q73 64 130 89V100Z" fill="#f5bd73"/>`);

const page = `<!doctype html><style>
@font-face { font-family: Inter; font-weight: 100 900; src: url(${font}) format('woff2'); }
* { margin: 0; box-sizing: border-box; }
body { width: 1200px; height: 630px; overflow: hidden; font-family: Inter; color: #19192c;
  background: linear-gradient(105deg, #faf9ff, #ebe5ff); }
.text { position: absolute; left: 72px; top: 60px; bottom: 56px; width: 660px;
  display: flex; flex-direction: column; }
.brand { display: flex; align-items: center; gap: 16px; font-size: 34px; font-weight: 740; letter-spacing: -0.044em; }
.brand img { width: 62px; }
h1 { margin-top: auto; font-size: 74px; line-height: 1.04; font-weight: 760; letter-spacing: -0.045em; }
h1 span { color: #6441e7; }
p { margin-top: 26px; font-size: 27px; line-height: 1.4; color: #43475e; }
.url { margin-top: auto; font-size: 25px; font-weight: 650; color: #5a35ce; }
.card { position: absolute; width: 280px; height: 210px; padding: 13px; border-radius: 26px; background: #fff;
  box-shadow: 0 26px 60px #2a17742b; }
.card svg { width: 100%; height: 100%; border-radius: 14px; }
</style>
<div class="text">
  <div class="brand"><img src="${mark}">BoardGameRSIBench</div>
  <h1>Can AI models build <span>better game bots?</span></h1>
  <p>Coding agents write the bots.<br>The bots play each other.</p>
  <div class="url">bgrsibench.eamag.me</div>
</div>
<div class="card" style="left: 832px; top: 30px; transform: rotate(4deg)">${backgammon}</div>
<div class="card" style="left: 756px; top: 206px; transform: rotate(-5deg)">${harmonies}</div>
<div class="card" style="left: 868px; top: 400px; transform: rotate(3deg)">${dune}</div>`;

const browser = await chromium.launch();
try {
  const tab = await browser.newPage({ viewport: { width: 1200, height: 630 } });
  await tab.setContent(page);
  await tab.evaluate(() => document.fonts.ready);
  await tab.screenshot({ path: path('static/og.png') });
  await tab.setViewportSize({ width: 180, height: 180 });
  await tab.setContent(
    `<style>*{margin:0}body{display:grid;place-items:center;width:180px;height:180px;background:#fff}img{width:132px}</style><img src="${mark}">`
  );
  await tab.screenshot({ path: path('static/apple-touch-icon.png') });
} finally {
  await browser.close();
}
