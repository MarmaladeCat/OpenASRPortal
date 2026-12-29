const assert = require('node:assert/strict');

module.exports = async page => {
  const dialog = page.locator('dialog.theme-store');
  const open = page.locator('[data-theme-store]');
  const accent = () => page.evaluate(() => document.documentElement.style.getPropertyValue('--accent'));
  const original = await accent();
  await open.click();
  assert.equal(await dialog.locator('strong').count(), 1);
  assert.equal(await dialog.locator('a, input[type=url]').count(), 0);
  const upload = raw => dialog.locator('input[type=file]').setInputFiles({
    name: 'test.json', mimeType: 'application/json', buffer: Buffer.from(raw)
  });
  const install = theme => upload(JSON.stringify(theme));
  const light = { bg: '#ffffff', subtle: '#eeeeee', line: '#dddddd', text: '#222222',
    muted: '#555555', accent: '#635044', active: '#e8e0da' };
  const theme = { version: 1, name: 'Cocoa', light, dark: { ...light, accent: '#d4af97' } };
  await install({ ...theme, light: { ...light, bg: 'url(https://example.invalid)' } });
  await dialog.getByRole('status').filter({ hasText: '16 KiB' }).waitFor();
  assert.equal(await accent(), original);
  await install(theme);
  await dialog.getByText('Cocoa', { exact: true }).waitFor();
  const mode = await page.locator('html').getAttribute('data-mode');
  assert.equal(await accent(), theme[mode || 'light'].accent);
  await page.reload();
  await open.filter({ hasText: 'Cocoa' }).click();
  assert.equal(await accent(), theme[mode || 'light'].accent);
  await install({ ...theme, light: { ...light, accent: '#ff0000' } });
  await dialog.getByRole('status').filter({ hasText: /名称已使用|Name in use/ }).waitFor();
  assert.equal(await accent(), theme[mode || 'light'].accent);
  for (const raw of ['{', JSON.stringify({ ...theme, name: 'Oversized' }).padEnd(16385)]) {
    await dialog.getByRole('button', { name: /^(Preview|预览)$/ }).first().click();
    await upload(raw);
    await dialog.getByRole('status').filter({ hasText: '16 KiB' }).waitFor();
  }
  const use = () => dialog.getByRole('button', { name: /^(Use|使用)$/ }).first().click();
  await use(); // Default theme
  assert.equal(await accent(), original);
  await dialog.getByRole('button', { name: /^(Preview|预览)$/ }).click();
  assert.notEqual(await accent(), original);
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => !document.documentElement.style.getPropertyValue('--accent'));
  await open.click();
  await use(); // Imported theme
  assert.notEqual(await accent(), original);
  await dialog.getByRole('button', { name: /^(Delete|删除)$/ }).click();
  assert.equal(await accent(), original);
  assert.equal(await dialog.locator('strong').count(), 1);
  await dialog.getByRole('button', { name: /^(Close|关闭)$/ }).click();
};
