const path = require('node:path');
const fs = require('node:fs');
process.env.PLAYWRIGHT_BROWSERS_PATH = path.resolve(__dirname, '../.cache/test-lab/browsers');
const { chromium } = require('../.cache/test-lab/ui/node_modules/playwright');
let browser;

exports.page = async (width = 800, height = 600) => {
  const chrome = '/usr/bin/google-chrome';
  browser ??= await chromium.launch({
    executablePath: fs.existsSync(chrome) ? chrome : undefined,
    ignoreDefaultArgs: ['--hide-scrollbars']
  });
  const page = await browser.newPage({ viewport: { width, height } });
  page.on('dialog', dialog => dialog.type() === 'beforeunload' ? dialog.accept() : dialog.dismiss());
  // Geometry tests assert the CSS viewport at each simulated zoom level.
  let scale = 1;
  page.resize = async (w = width, h = height, zoom = scale) => {
    width = w;
    height = h;
    scale = zoom;
    await page.setViewportSize({ width: Math.round(w / zoom), height: Math.round(h / zoom) });
  };
  return page;
};

exports.finish = async code => {
  await browser?.close();
  process.exit(code);
};
