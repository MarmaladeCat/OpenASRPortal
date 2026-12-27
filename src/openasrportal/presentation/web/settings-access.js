// A launch link identifies a temporary listener, not an authenticated session.
(() => {
  const storage = 'openasr-settings-launch';
  const link = new URLSearchParams(location.hash.slice(1)).get('settings');
  const proof = link || sessionStorage.getItem(storage);
  if (!proof) return;
  if (link) {
    history.replaceState(null, '', location.pathname + location.search);
    sessionStorage.setItem(storage, proof);
    sessionStorage.removeItem('openasrportal-admin-session');
    sessionStorage.removeItem('openasrinput-settings-token');
  }
  const headers = { 'X-Settings-Launch': proof };
  const info = fetch('/_settings/info', { headers, cache: 'no-store' })
    .then(response => response.ok ? response.json() : null).catch(() => null);
  const zh = () => document.documentElement.lang.startsWith('zh');
  function finish(message) {
    document.open();
    document.write('<!doctype html><meta charset="utf-8"><title>OpenASR</title><body>');
    document.close();
    document.body.textContent = message;
  }
  async function exit() {
    const response = await fetch('/_settings/exit', { method: 'POST', headers }).catch(() => null);
    if (!response?.ok) {
      alert(zh() ? '未能确认服务退出，请重试。' : 'Could not confirm shutdown. Try again.');
      return;
    }
    for (const name of [storage, 'openasrportal-admin-session', 'openasrinput-settings-token'])
      sessionStorage.removeItem(name);
    finish(zh() ? '已退出设置，可以关闭此页面。' : 'Settings closed. You may close this page.');
    window.close();
  }
  window.settingsAccess = { headers, info, exit };
  document.addEventListener('DOMContentLoaded', async () => {
    const state = await info;
    if (!state) {
      sessionStorage.removeItem(storage);
      finish('请重新使用启动器提供的链接。 / Reopen the settings link.');
      return;
    }
    const button = document.createElement('button');
    button.type = 'button';
    button.id = 'exit-settings';
    button.translate = false;
    button.onclick = exit;
    document.querySelector('.header-actions, .setup-controls')?.append(button);
    const password = document.querySelector('#admin-key, #key');
    if (state.serviceOrigin) window.settingsAccess.serviceOrigin = state.serviceOrigin;
    function translate() {
      button.textContent = zh() ? '退出设置' : 'Exit settings';
      if (state.remembered && password) {
        password.required = false;
        password.placeholder = zh() ? '本机已记住，点击登录' : 'Remembered here · click sign in';
      }
    }
    translate();
    new MutationObserver(translate).observe(document.documentElement, {attributes:true, attributeFilter:['lang']});
  });
})();
