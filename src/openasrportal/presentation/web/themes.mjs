// OpenASR Theme v1. Only fixed color tokens cross the file boundary.
const colors = ['bg', 'subtle', 'line', 'text', 'muted', 'accent', 'active'];
const aliases = { bg: 'background', subtle: 'surface', line: 'border', active: 'accentBackground' };
const palette = values => Object.fromEntries(colors.map((key, i) => [key, '#' + values.split(' ')[i]]));
const gallery = [
  { version: 1, name: 'LocalASR Blue · 经典蓝',
    light: palette('ffffff f3f5fa dbe2ed 202b42 596981 575bce eeefff'),
    dark: palette('1b2030 131824 343d53 e7ecf6 a4b0c6 a5adff 303955') },
  { version: 1, name: 'GitHub',
    light: palette('ffffff f6f8fa d0d7de 1f2328 656d76 0969da ddf4ff'),
    dark: palette('0d1117 161b22 30363d e6edf3 8b949e 58a6ff 172d45') },
  { version: 1, name: 'Nord · 冰川蓝',
    light: palette('eceff4 e5e9f0 c2cbd9 2e3440 596579 405f87 d8e4ef'),
    dark: palette('2e3440 3b4252 4c566a eceff4 b9c6da 91cedf 434c5e') },
  { version: 1, name: 'Rosé Pine · 松木玫瑰',
    light: palette('faf4ed fffaf3 e5dacf 575279 645f7d 93425c f2dfdf'),
    dark: palette('191724 26233a 403d52 e0def4 a09bb7 ebbcba 403040') },
  { version: 1, name: 'Evergreen · 常青',
    light: palette('ffffff f6f6f4 dedfdb 2e302e 646862 286558 e4ede9'),
    dark: palette('222423 1c1e1d 424642 edece8 b4b8b3 93d1bb 2b403a') },
  { version: 1, name: 'Rice Paper · 宣纸',
    light: palette('fffdf5 f5f0e4 dcd4c4 392f29 756353 92502f f5e5d7'),
    dark: palette('29231f 211d1a 50453c f6ebdd c6b7a6 efb58e 503728') },
  { version: 1, name: 'Tidal Ink · 潮墨',
    light: palette('fafcfe eef4fa cddce8 183450 526d82 155e96 dcecf9'),
    dark: palette('142334 0e1b2b 344960 e1efff a2bad2 88caff 1f405c') },
  { version: 1, name: 'Bamboo · 竹影',
    light: palette('fbfdf8 eff4eb cddac9 253829 536b57 356644 e0eedc'),
    dark: palette('18261e 111e18 394e40 e5f3e9 acc5b2 95d3a6 2a4935') },
  { version: 1, name: 'Wisteria · 紫藤',
    light: palette('fdfaff f4eff8 e0d5e9 392d47 705e80 744594 eedff8'),
    dark: palette('271e32 1e1827 4d3c5e f4eafa c4adcf d5a9f7 48315d') }
];
function valid(theme) {
  const exact = (obj, keys) => obj && typeof obj === 'object' && !Array.isArray(obj)
    && Object.keys(obj).length === keys.length && keys.every(key => Object.hasOwn(obj, key));
  return exact(theme, ['version', 'name', 'light', 'dark']) && theme.version === 1
    && typeof theme.name === 'string' && /^[\p{L}\p{N} ·._-]{1,48}$/u.test(theme.name) && theme.name.trim()
    && ['light', 'dark'].every(mode => exact(theme[mode], colors)
      && colors.every(key => typeof theme[mode][key] === 'string' && /^#[0-9a-f]{6}$/i.test(theme[mode][key])));
}

const root = document.documentElement;
const open = document.querySelector('[data-theme-store]');
const storageKey = `openasr-themes-v1:${open.dataset.themeStore}`;
const dialog = document.createElement('dialog');
dialog.className = 'theme-store';
dialog.setAttribute('aria-labelledby', 'theme-title');
dialog.translate = false;
document.body.append(dialog);
const text = (zh, en) => root.lang.startsWith('zh') ? zh : en;
const catalog = new Map(gallery.map(theme => [theme.name, theme]));
let installed = new Map();
let active = '';
let preview;
try {
  const saved = JSON.parse(localStorage.getItem(storageKey));
  if (Array.isArray(saved?.themes) && saved.themes.length <= 32 && saved.themes.every(valid)) {
    // A new gallery entry must not replace a previously installed custom palette.
    installed = new Map(saved.themes.map(t => [t.name, t]));
    if (installed.has(saved.active)) active = saved.active;
  }
} catch { /* Private browsing can disable storage. */ }

function apply() {
  const theme = preview || installed.get(active);
  const mode = root.dataset.mode === 'dark' ? 'dark' : 'light';
  for (const key of colors) {
    for (const token of [key, aliases[key]].filter(Boolean)) {
      if (theme) root.style.setProperty('--' + token, theme[mode][key]);
      else root.style.removeProperty('--' + token);
    }
  }
  open.textContent = text('主题商店', 'Themes') + (active ? ` · ${active}` : '');
}

function save(next, name) {
  if (next.size > 32) return report(text('请先移除一个主题。', 'Remove a theme first.'));
  try {
    localStorage.setItem(storageKey, JSON.stringify({ themes: [...next.values()], active: name }));
  } catch {
    return report(text('无法写入本地存储。', 'Local storage unavailable.'));
  }
  installed = next;
  active = name;
  preview = null;
  apply();
  if (dialog.open) render();
}

function element(tag, label = '') {
  const node = document.createElement(tag);
  node.textContent = label;
  return node;
}
function button(label, click) {
  const node = element('button', label);
  node.type = 'button';
  node.onclick = click;
  return node;
}
function report(message) {
  dialog.querySelector('[role=status]').textContent = message;
}
function render() {
  const title = element('h2', text('主题商店', 'Themes'));
  title.id = 'theme-title';
  const header = element('div');
  header.append(title, button(text('关闭', 'Close'), () => dialog.close()));
  const file = element('input');
  file.type = 'file';
  file.accept = '.openasr_theme,.json,application/json';
  file.hidden = true;
  file.onchange = async () => {
    const source = file.files[0];
    if (!source) return;
    file.value = '';
    try {
      if (source.size > 16384) throw new Error();
      const theme = JSON.parse(await source.text());
      if (!valid(theme)) throw new Error();
      const existing = installed.get(theme.name) || catalog.get(theme.name);
      if (existing && ['light', 'dark'].some(m => colors.some(k => theme[m][k] !== existing[m][k]))) {
        return report(text('名称已使用，请重命名后再安装。', 'Name in use. Rename the theme first.'));
      }
      save(new Map(installed).set(theme.name, existing || theme), theme.name);
    } catch {
      report(text('需要有效的 OpenASR v1 JSON 主题，最大 16 KiB。', 'Expected an OpenASR v1 JSON theme, up to 16 KiB.'));
    }
  };
  const tools = element('div');
  tools.append(button(text('从文件安装', 'Install from file'), () => file.click()), file,
    button(text('恢复内置配色', 'Restore built-in colors'), () => save(installed, '')));
  const status = element('p', text('配色仅保存在此站点。', 'Colors are saved on this site only.'));
  status.setAttribute('role', 'status');
  dialog.replaceChildren(header, tools, status);
  for (const theme of new Map([...catalog, ...installed]).values()) {
    const row = element('div');
    const swatch = element('span');
    swatch.className = 'theme-swatch';
    swatch.style.background = `linear-gradient(90deg,${theme.light.accent} 50%,${theme.dark.accent} 50%)`;
    const label = element('strong', theme.name);
    const use = button(installed.has(theme.name) ? text('使用', 'Use') : text('安装', 'Install'),
      () => save(new Map(installed).set(theme.name, theme), theme.name));
    if (active === theme.name) {
      use.textContent = text('已启用', 'Active');
      use.disabled = true;
    }
    row.append(swatch, label, button(text('预览', 'Preview'), () => {
      preview = theme;
      apply();
      report(text('正在预览：', 'Preview: ') + theme.name);
    }), use);
    if (installed.has(theme.name)) row.append(button(text('移除', 'Remove'), () => {
      const next = new Map(installed);
      next.delete(theme.name);
      save(next, theme.name === active ? '' : active);
    }));
    dialog.append(row);
  }
}
open.onclick = () => {
  render();
  dialog.showModal();
};
dialog.onclose = () => {
  preview = null;
  apply();
};
new MutationObserver(() => apply()).observe(root, { attributes: true, attributeFilter: ['data-mode', 'lang'] });
document.querySelector('#settings-theme, #theme')?.addEventListener('change', () => save(installed, ''));
apply();
