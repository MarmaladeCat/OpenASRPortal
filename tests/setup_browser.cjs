// Keep the test browser outside the packaged runtime.
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const tools = path.resolve(__dirname, '../.cache/test-lab/ui');
fs.mkdirSync(tools, { recursive: true });
for (const file of ['package.json', 'package-lock.json']) {
  fs.copyFileSync(path.join(__dirname, 'environments/ui', file), path.join(tools, file));
}
const options = { cwd: tools, stdio: 'inherit' };
const args = ['ci', '--ignore-scripts', '--no-audit', '--no-fund'];
if (process.platform === 'win32') {
  const npm = path.join(path.dirname(process.execPath), 'node_modules/npm/bin/npm-cli.js');
  execFileSync(process.execPath, [npm, ...args], options);
} else execFileSync('npm', args, options);
if (!fs.existsSync('/usr/bin/google-chrome')) {
  process.env.PLAYWRIGHT_BROWSERS_PATH = path.resolve(tools, '../browsers');
  execFileSync(process.execPath, ['node_modules/playwright/cli.js', 'install', 'chromium', '--only-shell'], options);
}
