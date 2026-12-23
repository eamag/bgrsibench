import { playTurn } from './nard.ts';
import { expect, test } from '@playwright/test';
import { existsSync } from 'node:fs';
import { resolve } from 'node:path';

const bots = resolve(process.env.BOARDGAME_ARENA_DIR || '.practice/arena', 'bots');
const botsReady = existsSync(resolve(bots, 'mistral.wasm'));
const dune = resolve(process.env.BOARDGAME_DUNE_DIR || '.practice/dune', 'app.html');

test('local bot endpoints stay on loopback and degrade gracefully when absent', async ({
  page,
  request
}) => {
  const head = await request.head('/_local/bots/mistral.wasm');
  expect(head.status()).toBe(botsReady ? 200 : 204);
  expect(head.headers()['cache-control']).toBe('no-store');
  expect((await request.post('/_local/bots/mistral.wasm')).status()).toBe(404);
  // Vite may reject the host before the private middleware runs.
  const blocked = await request.get('/_local/bots/mistral.wasm', {
    headers: { Host: 'untrusted.example' }
  });
  expect([403, 404]).toContain(blocked.status());
  expect(blocked.headers()['x-bot-local']).toBeUndefined();
  expect((await request.get('/_local/bots/../secret.wasm')).status()).toBe(404);
  expect((await request.get('/_local/bots/invalid')).status()).toBe(404);
  // When local bots are unavailable the built-in choices remain playable.
  await page.route('**/_local/bots/*', (route) => route.fulfill({ status: 204 }));
  await page.goto('/play', { waitUntil: 'networkidle' });
  await expect(page.getByRole('link', { name: 'Start match' })).toHaveAttribute(
    'href',
    '/play/harmonies?bot=smart&seat=1&autostart=1'
  );
  await expect(page.locator('[href*="_local"]')).toHaveCount(0);
  await expect(page.locator('.choice[aria-pressed=true]')).toContainText('Smart');
});

test('a benchmark bot link preserves model and seat, plays in the unified Harmonies table', async ({
  page,
  isMobile
}) => {
  test.skip(!botsReady, 'Optional local bot Wasm binaries are absent');
  test.setTimeout(60000);
  const name = isMobile ? 'DeepSeek V4.1 Flash' : 'Mistral Large 4';
  const slug = isMobile ? 'deepseek-v4-1-flash-1017' : 'mistral-large-4';
  const id = isMobile ? 'deepseek' : 'mistral';
  const failures: string[] = [];
  page.on('pageerror', (err) => failures.push(err.message));

  // Model detail page links to /play?model=<slug> via "Harmonies practice port".
  await page.goto('/models/' + slug, { waitUntil: 'networkidle' });
  await page.getByText('Harmonies practice port').click();
  await expect(page).toHaveURL(/\/play\?model=/);

  // The matching benchmark bot is pre-selected on /play.
  await expect(page.locator('.choice[aria-pressed=true]')).toContainText(name);

  if (isMobile) await page.getByText('Go second').click();

  const start = page.getByRole('link', { name: 'Start match' });
  const expectedSeat = isMobile ? 2 : 1;
  await expect(start).toHaveAttribute(
    'href',
    `/play/harmonies?bot=${id}&seat=${expectedSeat}&autostart=1`
  );
  await start.click();

  // The unified Harmonies game loads with the bot already playing.
  await expect(page).toHaveURL(/\/play\/harmonies\?bot=/);
  await expect(page.locator('[data-coach="rival"]')).toContainText(name);

  // No external network requests during the match (only the local Wasm bot fetch is allowed).
  const network: string[] = [];
  page.on('request', (r) => {
    if (
      /^https?:/.test(r.url()) &&
      !r.isNavigationRequest() &&
      !/^http:\/\/127\.0\.0\.1:\d+\/_local\/bots\//.test(r.url())
    ) {
      network.push(r.url());
    }
  });

  // Play several full human + bot turns (draft 3 tokens, place all 3, end turn,
  // wait for Wasm bot reply) to verify real Wasm execution in both seats without
  // taking several minutes on animated bot delays.
  let turnsCompleted = 0;
  for (let step = 0; step < 260 && turnsCompleted < 2; step++) {
    if (await page.locator('[role="dialog"][aria-label="Final score"]').count()) break;

    const depot = page.locator('[data-coach^="depot-"][role="button"]').first();
    const hex = page.locator('[data-coach="my-board"] [data-hex][role="button"]').first();
    const endTurn = page.locator('[data-coach="end-turn"]:not(:disabled)');

    if ((await depot.count()) > 0) {
      await depot.evaluate((el) =>
        el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))
      );
      await page.waitForTimeout(80);
      continue;
    }

    if ((await hex.count()) > 0) {
      await hex.evaluate((el) =>
        el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))
      );
      await page.waitForTimeout(80);
      continue;
    }

    if ((await endTurn.count()) > 0) {
      await endTurn.click();
      turnsCompleted++;
      // Wait for the bot turn to start and finish before starting next turn.
      await page.waitForTimeout(250);
      continue;
    }

    // Bot is thinking/animating; click fast-forward if available or wait briefly.
    const skipBtn = page.getByRole('button', { name: /skip|fast/i }).first();
    if ((await skipBtn.count()) > 0 && (await skipBtn.isVisible())) {
      await skipBtn.click().catch(() => {});
    }
    await page.waitForTimeout(250);
  }

  expect(turnsCompleted).toBeGreaterThanOrEqual(2);
  // Wait for the bot to finish its reply after our 2nd turn so we confirm at
  // least two full bot turns succeeded cleanly.
  await expect(
    page
      .locator('[data-coach^="depot-"][role="button"], [role="dialog"][aria-label="Final score"]')
      .first()
  ).toBeVisible({ timeout: 25000 });
  expect(network).toEqual([]);
  expect(failures).toEqual([]);
});

test('Dune Imperium loads modern app.html with Interactive Tutorial, Quick Rules, and Strategy Guide', async ({
  page,
  isMobile
}) => {
  test.skip(!existsSync(dune), 'Optional Dune build is absent');
  test.skip(isMobile, 'Run full Dune Wasm tutorial flow on desktop Chromium');
  test.setTimeout(45000);
  const failures: string[] = [];
  page.on('pageerror', (err) => failures.push(err.message));

  // Strategy guide renders cleanly with no errors.
  await page.goto('/play/dune/strategy', { waitUntil: 'networkidle' });
  await expect(page.getByRole('heading', { level: 1 })).toContainText(/Dune/i);

  // The practice view frames the modern app.html client with Tutorial + Rules controls.
  await page.goto('/play/dune?view=practice', { waitUntil: 'networkidle' });
  const frameEl = page.locator('iframe.frame');
  await frameEl.scrollIntoViewIfNeeded();
  const frame = page.frameLocator('iframe.frame');
  await expect(frame.getByRole('button', { name: /Learn to Play/i })).toBeVisible({
    timeout: 30000
  });

  // Trigger Quick Rules sheet from the parent wrapper button.
  await page.getByRole('button', { name: /Quick Rules/i }).click();
  await expect(frame.locator('.rules-sheet')).toBeVisible({ timeout: 10000 });
  await frame.locator('.rules-sheet .sheet-close').click();
  await expect(frame.locator('.rules-sheet')).toHaveCount(0);

  // Trigger Interactive Tutorial from the parent wrapper button.
  await page.getByRole('button', { name: /Interactive Tutorial/i }).click();
  await frameEl.scrollIntoViewIfNeeded();
  await expect(frame.locator('.tutorial-card')).toBeVisible({ timeout: 20000 });

  // Step 1-2: Intro explain steps -> Next -> Next.
  await expect(frame.locator('.tutorial-title')).toContainText(/Welcome/i);
  await frame.locator('.tutorial-card button.tutorial-next').click();
  await expect(frame.locator('.tutorial-title')).toContainText(/starting stock/i);
  await frame.locator('.tutorial-card button.tutorial-next').click();

  // Step 3: Pick exact card `diplomacy` (Civic Envoy). Clicking a wrong card is rejected with a hint.
  await expect(frame.locator('.tutorial-pointer')).toBeVisible();
  await frame.locator('[data-hand-card="reconnaissance"]').click();
  await expect(frame.locator('.tutorial-hint')).toBeVisible();
  await expect(frame.locator('.tutorial-hint')).toContainText(/Civic Envoy/i);
  await frame.locator('[data-hand-card="diplomacy"]').click();

  // Step 4: Only `secrets` (The Closed Archive) is legal. Clicking another space is rejected!
  await expect(frame.locator('[data-space].is-legal')).toHaveCount(1);
  await expect(frame.locator('[data-space="secrets"].is-legal')).toBeVisible();
  await frame.locator('[data-space="arrakeen"]').click();
  await expect(frame.locator('.tutorial-hint')).toContainText(/The Closed Archive/i);
  await frame.locator('[data-space="secrets"]').click();

  // Praise beat after Agent 1 -> waits for Next!
  await expect(frame.locator('.tutorial-badge.is-done')).toBeVisible({ timeout: 10000 });
  await expect(frame.locator('.tutorial-title')).toContainText(/Influence/i);
  await frame.locator('.tutorial-card button.tutorial-next').click();

  // Step 5-6: Pick `reconnaissance` (Perimeter Survey) -> open `arrakeen` (Aster Quay).
  await frame.locator('[data-hand-card="reconnaissance"]').click();
  await expect(frame.locator('[data-space].is-legal')).toHaveCount(1);
  await expect(frame.locator('[data-space="arrakeen"].is-legal')).toBeVisible();
  await frame.locator('[data-space="arrakeen"]').click();

  // Step 7: Placement Sheet opens -> submitting 0 troops is rejected -> pick 3 Cohorts + Send agent.
  await expect(frame.locator('.placement-sheet')).toBeVisible({ timeout: 10000 });
  await frame.locator('.placement-sheet [data-confirm]').click();
  await expect(frame.locator('.tutorial-hint')).toContainText(/3/i);
  await frame
    .locator('.placement-sheet [data-option-field="troops"][data-option-value="3"]')
    .click();
  await frame.locator('.placement-sheet [data-confirm]').click();

  // Praise beat after Agent 2 -> 6 Force in the Conflict!
  await expect(frame.locator('.tutorial-badge.is-done')).toBeVisible({ timeout: 10000 });
  await expect(frame.locator('.tutorial-title')).toContainText(/6/);
  await frame.locator('.tutorial-card button.tutorial-next').click();

  // Step 8: Reveal Turn.
  await frame.locator('[data-primary]').click();

  // Step 9: Market Sheet -> wrong card rejected -> buy `arrakis_recruiter` (Quay Musterer).
  await expect(frame.locator('.market-sheet')).toBeVisible({ timeout: 10000 });
  await frame.locator('.market-card-slot[data-market-card="assassination_mission"]').click();
  await expect(frame.locator('.tutorial-hint')).toContainText(/Quay Musterer/i);
  await frame.locator('.market-card-slot[data-market-card="arrakis_recruiter"]').click();
  await expect(frame.locator('.market-buy-btn')).toBeVisible();
  await frame.locator('.market-buy-btn').click();
  await expect(frame.locator('.tutorial-badge.is-done')).toBeVisible({ timeout: 10000 });
  // Ensure the coach card does not oscillate/jump beside the open Market sheet.
  await page.waitForTimeout(300);
  const firstBox = await frame.locator('.tutorial-card').boundingBox();
  expect(firstBox).not.toBeNull();
  for (let sample = 0; sample < 4; sample++) {
    await page.waitForTimeout(160);
    const box = await frame.locator('.tutorial-card').boundingBox();
    expect(box).not.toBeNull();
    expect(Math.abs(box!.x - firstBox!.x)).toBeLessThan(2);
    expect(Math.abs(box!.y - firstBox!.y)).toBeLessThan(2);
    expect(Math.abs(box!.width - firstBox!.width)).toBeLessThan(2);
  }
  await frame.locator('.tutorial-card button.tutorial-next').click();

  // Step 10: Pass Market.
  await frame.locator('.market-pass-btn').click();

  // Step 11: Combat -> Pass Combat Scheme (already winning 7 vs 6).
  await expect(frame.locator('.conflict-sheet')).toBeVisible({ timeout: 10000 });
  await frame.locator('.conflict-pass-btn').click();

  // Step 12: Conflict Reward -> pick `bene_gesserit` (Veiled Archive) -> Confirm -> 2 VP!
  await expect(frame.locator('.choice-sheet')).toBeVisible({ timeout: 10000 });
  await frame
    .locator(
      '.choice-sheet [data-option-field="factionChoiceKey"][data-option-value="bene_gesserit"]'
    )
    .click();
  await frame.locator('.choice-sheet [data-confirm]').click();
  await expect(frame.locator('.tutorial-badge.is-done')).toBeVisible({ timeout: 10000 });
  await expect(frame.locator('.tutorial-title')).toContainText(/2/);
  await frame.locator('.tutorial-card button.tutorial-next').click();

  // Step 13-14: Power Spaces -> Finish -> Keep Playing This Game in Round 2.
  await frame.locator('.tutorial-card button.tutorial-next').click();
  await expect(frame.locator('.tutorial-title')).toContainText(/ready to rule/i);
  await frame.getByRole('button', { name: /Keep Playing This Game/i }).click();
  await expect(frame.locator('.tutorial-card')).toHaveCount(0);
  await expect(frame.locator('.topbar-round-phase')).toContainText(/2/);
  expect(failures).toEqual([]);
});

for (const [id, name] of [
  ['helium', 'Gemini Helium'],
  ['sonnet', 'Claude Sonnet 5.5']
]) {
  test('Nard plays a turn against ' + name, async ({ page }) => {
    const asset = 'backgammon_' + id + '.wasm';
    test.skip(!existsSync(resolve(bots, asset)), 'Private Nard bot unavailable');
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('/play', { waitUntil: 'networkidle' });
    await page.getByRole('button', { name: /^Backgammon/ }).click();
    await expect(page.getByRole('region', { name: 'Backgammon setup' })).toBeVisible();
    await page.getByRole('button', { name: new RegExp(name) }).click();
    await page.getByRole('link', { name: 'Start match' }).click();
    const picker = page.getByRole('combobox', { name: 'Opponent' });
    await expect(picker).toHaveValue(id);
    await expect(page.locator('.opponent-line strong')).toHaveText(name);
    await expect(page.locator('.score-mode-button')).toBeDisabled();
    const loaded = page.waitForResponse(
      (r) => r.request().method() === 'GET' && r.url().endsWith('/' + asset)
    );
    await playTurn(page);
    expect((await loaded).status()).toBe(200);
    await expect(picker).toBeDisabled();
    await page.getByRole('button', { name: 'New game' }).click();
    await picker.selectOption('pvp');
    await expect(page.getByRole('button', { name: 'Player 1 roll dice' })).toBeEnabled();
    expect(errors).toEqual([]);
  });
}
