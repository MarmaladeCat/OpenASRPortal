// Real Chromium layout/navigation checks; recognition remains the caller's fixture.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { language } = require('./language_ui.cjs');
const navigation = require('./navigation_ui.cjs');

module.exports = async function checkShell(window, root, wait) {
  const js = (code) => window.webContents.executeJavaScript(code);
  const directory = fs.mkdtempSync(path.join(root, 'test-results', 'portal-shell-'));
  const frames = () =>
    js('new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))');
  const pages = ['overview', 'upstream', 'downstream', 'usage', 'public', 'access', 'proxy'];
  const results = [];
  const errors = [];
  window.webContents.on('console-message', (_event, level, message) => {
    if (level === 3) errors.push(message);
  });
  for (const locale of ['en', 'zh-CN']) {
    await language(window, locale);
    for (const mode of ['light', 'dark']) {
      await js(`document.querySelector('[data-color-mode]').value='${mode}';
        document.querySelector('[data-color-mode]').dispatchEvent(new Event('change'));`);
      assert.equal(await js('document.documentElement.dataset.mode'), mode);
      for (const width of [1280, 360]) {
        window.setContentSize(width, 900);
        for (const zoom of [0.8, 1, 2]) {
          window.webContents.setZoomFactor(zoom);
          await frames();
          for (const page of pages) {
            await js(`document.getElementById('tab-${page}').click()`);
            await frames();
            const metrics = await js(`(() => {
              return {viewportWidth:innerWidth, clientWidth:document.documentElement.clientWidth,
                scroll:document.documentElement.scrollWidth,
                visible:(${navigation.measure}).visible,
                orientation:document.getElementById('admin-nav').getAttribute('aria-orientation'),
                pageShown:!document.getElementById('page-${page}').hidden};
            })()`);
            const context = `${locale}/${mode}/${width}/${zoom}/${page}`;
            assert.ok(
              metrics.scroll <= metrics.clientWidth + 1,
              `No page overflow: ${context} ${JSON.stringify(metrics)}`
            );
            assert.ok(
              metrics.visible && metrics.pageShown,
              `Selected tab and page visible: ${context}`
            );
            assert.equal(
              metrics.orientation,
              metrics.viewportWidth <= 760 ? 'horizontal' : 'vertical',
              context
            );
            results.push({ locale, mode, width, zoom, page, ...metrics });
            if (['upstream', 'proxy', 'usage'].includes(page) && (zoom === 1 || zoom === 2)) {
              await js('document.getElementById("admin-body").scrollTop=0;window.scrollTo(0,0)');
              await frames();
              fs.writeFileSync(
                path.join(directory, `${locale}-${mode}-${width}-${zoom}-${page}.png`),
                (await window.webContents.capturePage()).toPNG()
              );
            }
          }
        }
      }
    }
  }
  window.webContents.setZoomFactor(1);
  window.setContentSize(360, 900);
  await language(window, 'en');
  // Reload restores a late tab and scrolls it into view without stealing keyboard focus.
  await js(
    'document.getElementById("tab-proxy").click();document.getElementById("refresh").click()'
  );
  await wait('!document.getElementById("workspace").hidden');
  await frames();
  assert.equal(await js('document.documentElement.dataset.mode'), 'dark');
  assert.ok(
    await js(`(${navigation.measure}).visible &&
      document.getElementById('tab-proxy').getAttribute('aria-selected')==='true'`),
    'Restored mobile tab fully visible'
  );
  await js('document.getElementById("home").click()');
  assert.equal(await js('document.getElementById("page-overview").hidden'), false);
  await js('document.querySelector("[data-open-page=upstream]").click()');
  assert.equal(await js('document.getElementById("page-upstream").hidden'), false);
  await js(`document.getElementById('new').click();
    document.getElementById('profile-title').value='Unsaved draft 草稿';
    document.getElementById('home').click();
    document.querySelector('[data-open-page=upstream]').click();`);
  assert.equal(await js('document.getElementById("profile-title").value'), 'Unsaved draft 草稿');
  await js('document.getElementById("cancel").click()');
  // Wait for the reload's initial usage fetch, then induce a Chromium request failure.
  // Loopback may bypass offline emulation; cancelling at the network layer is deterministic.
  await wait('document.querySelectorAll("#usage-summary article").length === 6');
  await wait('document.getElementById("connection-badge").dataset.state === "connected"');
  let blocked = 0;
  window.webContents.session.webRequest.onBeforeRequest(
    { urls: ['*://127.0.0.1/*'] },
    (_details, callback) => {
      blocked++;
      callback({ cancel: true });
    }
  );
  try {
    await js('document.getElementById("usage-form").requestSubmit()');
    await wait('document.getElementById("connection-badge").dataset.state === "error"');
    assert.ok(blocked > 0, 'A browser request actually reached the fault injection');
    assert.ok(await js('document.getElementById("management-latency").textContent.endsWith("—")'));
  } finally {
    window.webContents.session.webRequest.onBeforeRequest(null);
  }
  await js('document.getElementById("usage-form").requestSubmit()');
  await wait('document.getElementById("connection-badge").dataset.state === "connected"');
  assert.match(await js('document.getElementById("management-latency").textContent'), /[\d.]+ ms$/);
  await navigation(window, root, wait);
  fs.writeFileSync(
    path.join(directory, 'matrix.json'),
    JSON.stringify(
      {
        recognition: 'synthetic upstream and usage fixtures; real Portal management API',
        browser: process.versions,
        checks: results,
        network: 'Chromium network-layer cancellation fixture and real management recovery',
        consoleErrors: errors
      },
      null,
      2
    )
  );
  console.log(
    `PASS Portal shell: ${results.length} layout/navigation combinations; screenshots ${directory}`
  );
};

module.exports.checkAuth = async function checkAuth(window, directory, page) {
  const js = (code) => window.webContents.executeJavaScript(code);
  for (const locale of ['en', 'zh-CN']) {
    await language(window, locale);
    for (const mode of ['light', 'dark']) {
      await js(`document.querySelector('[data-color-mode]').value='${mode}';
        document.querySelector('[data-color-mode]').dispatchEvent(new Event('change'));`);
      for (const width of [1280, 360]) {
        window.setContentSize(width, 900);
        for (const zoom of [0.8, 1, 2]) {
          window.webContents.setZoomFactor(zoom);
          await js(
            'new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))'
          );
          assert.ok(
            await js(
              'document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1'
            ),
            `${page} overflow: ${locale}/${mode}/${width}/${zoom}`
          );
          if (zoom === 1 || zoom === 2)
            fs.writeFileSync(
              path.join(directory, `${page}-${locale}-${mode}-${width}-${zoom}.png`),
              (await window.webContents.capturePage()).toPNG()
            );
        }
      }
    }
  }
  window.webContents.setZoomFactor(1);
  window.setContentSize(1000, 900);
  await language(window, 'zh-CN');
  console.log(`PASS ${page} appearance/layout: 24 combinations`);
};
