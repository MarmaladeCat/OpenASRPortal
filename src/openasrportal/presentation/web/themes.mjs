// OpenASR Theme v1. Only fixed color tokens cross the file boundary.
const colors = ['bg', 'subtle', 'line', 'text', 'muted', 'accent', 'active'];
const aliases = { bg: 'background', subtle: 'surface', line: 'border', active: 'accentBackground' };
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
const identity = name => name.normalize('NFKC').trim().toLowerCase();
let installed, active, preview, snapshot;
function restore() {
  installed = new Map();
  active = '';
  preview = null;
  try {
    snapshot = localStorage.getItem(storageKey);
    const saved = JSON.parse(snapshot);
    if (Array.isArray(saved?.themes) && saved.themes.length <= 32 && saved.themes.every(valid)) {
      installed = new Map(saved.themes.map(t => [t.name, t]));
      if (installed.has(saved.active)) active = saved.active;
    }
  } catch { /* Storage may be unavailable. */ }
}
restore();
window.addEventListener('storage', event => {
  if (event.key === storageKey || event.key === null) {
    restore();
    apply();
    if (dialog.open) render();
  }
});

function apply() {
  const theme = preview || installed.get(active);
  const mode = root.dataset.mode === 'dark' ? 'dark' : 'light';
  for (const key of colors) {
    for (const token of [key, aliases[key]].filter(Boolean)) {
      if (theme) root.style.setProperty('--' + token, theme[mode][key]);
      else root.style.removeProperty('--' + token);
    }
  }
  open.textContent = text('管理主题', 'Manage themes') + (active ? ` · ${active}` : '');
}

function save(next, name) {
  if (next.size > 32) return report(text('请先移除一个主题。', 'Remove a theme first.'));
  try {
    if (snapshot !== localStorage.getItem(storageKey)) {
      restore();
      apply();
      render();
      return report(text('其他窗口已更新主题，请重试。', 'Themes changed in another window. Please retry.'));
    }
    const value = JSON.stringify({ themes: [...next.values()], active: name });
    localStorage.setItem(storageKey, value);
    snapshot = value;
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
  const title = element('h2', text('管理主题', 'Manage themes'));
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
      if (!dialog.open || !file.isConnected) return;
      const existing = [...installed.values()].find(t => identity(t.name) === identity(theme.name));
      if (existing && ['light', 'dark'].some(m => colors.some(k => theme[m][k].toLowerCase() !== existing[m][k].toLowerCase()))) {
        return report(text('名称已使用，请重命名后再安装。', 'Name in use. Rename the theme first.'));
      }
      const item = existing || theme;
      save(new Map(installed).set(item.name, item), item.name);
    } catch {
      report(text('需要有效的 OpenASR v1 JSON 主题，最大 16 KiB。', 'Expected an OpenASR v1 JSON theme, up to 16 KiB.'));
    }
  };
  const tools = element('div');
  tools.append(button(text('导入主题', 'Import theme'), () => file.click()), file);
  const status = element('p', text('选择本地主题文件导入。主题仅保存在此浏览器的当前站点。',
    'Import a theme from a local file. Themes stay in this browser for this site.'));
  status.setAttribute('role', 'status');
  dialog.replaceChildren(header, tools, status);
  const defaults = element('div');
  const reset = button(active ? text('使用', 'Use') : text('已启用', 'Active'), () => save(installed, ''));
  reset.disabled = !active;
  defaults.append(element('strong', text('默认主题', 'Default theme')), reset);
  dialog.append(defaults);
  for (const theme of installed.values()) {
    const row = element('div');
    const swatch = element('span');
    swatch.className = 'theme-swatch';
    swatch.style.background = `linear-gradient(90deg,${theme.light.accent} 50%,${theme.dark.accent} 50%)`;
    const label = element('strong', theme.name);
    const use = button(text('使用', 'Use'), () => save(installed, theme.name));
    if (active === theme.name) {
      use.textContent = text('已启用', 'Active');
      use.disabled = true;
    }
    row.append(swatch, label, button(text('预览', 'Preview'), () => {
      preview = theme;
      apply();
      report(text('正在预览：', 'Preview: ') + theme.name);
    }), use);
    row.append(button(text('删除', 'Delete'), () => {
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
apply();
