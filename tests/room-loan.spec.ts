import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { expect, test } from '@playwright/test';

test('Chromium 能在本地模拟页面定位教室借用表单', async ({ page }) => {
  const html = await readFile(resolve(__dirname, 'fixtures/room-loan.html'), 'utf8');
  await page.setContent(html);

  const form = page.getByRole('form', { name: '教室借用', exact: true });
  await expect(form).toBeVisible();
  await expect(form.getByLabel('联系电话')).toBeEditable();
  await expect(form.getByLabel('借用原因')).toBeEnabled();
  await expect(form.getByLabel('详细理由')).toBeEditable();
  await expect(form.getByLabel('借用事项全称')).toBeEditable();
  await expect(form.getByRole('button', { name: '下一步' })).toBeEnabled();
});
