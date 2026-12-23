import { expect, type Page } from '@playwright/test';

export async function playTurn(page: Page) {
  const dice = page.getByRole('button', { name: 'Roll dice' });
  await dice.click();
  const confirm = page.getByRole('button', { name: /^Confirm (move|pass)$/ });
  await expect(page.getByRole('button', { name: 'Show hint' })).toBeVisible();
  for (let step = 0; step < 4 && !(await confirm.isVisible()); step++) {
    await page.locator('.board .source').first().click();
    const target = page.locator('.board .target').first();
    if (await target.isVisible()) await target.click();
  }
  await confirm.click();
  await expect(page.locator('.opponent-line small')).toBeVisible({ timeout: 12000 });
  await expect(dice).toBeEnabled({ timeout: 10000 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true
  );
}
