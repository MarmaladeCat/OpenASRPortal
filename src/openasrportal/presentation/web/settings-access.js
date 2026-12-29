// This also runs on direct admin links and dynamically added secret fields.
(() => {
  const hint = document.createElement('small');
  hint.setAttribute('role', 'status');
  hint.translate = false;
  let locked = false;
  function update(event) {
    if (event.getModifierState) locked = event.getModifierState('CapsLock');
    const field = event.target;
    if (!locked || !field.matches?.('input[type=password]')) return hint.remove();
    const action = field.closest('#login, #setup-form')?.querySelector('#connect, #setup-submit');
    if (action) action.before(hint);
    else field.after(hint);
    hint.textContent = document.documentElement.lang.startsWith('zh')
      ? '大写锁定已开启' : 'Caps Lock is on';
  }
  for (const name of ['keydown', 'keyup', 'click', 'focusin'])
    document.addEventListener(name, update, true);
  document.addEventListener('focusout', () => hint.remove());
  window.addEventListener('blur', () => { locked = false; hint.remove(); });
})();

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
  let exiting = false;
  async function exit() {
    if (exiting) return;
    exiting = true;
    const response = await fetch('/_settings/exit', { method: 'POST', headers }).catch(() => null);
    if (!response?.ok) {
      exiting = false;
      alert(zh() ? '未能确认服务退出，请重试。' : 'Could not confirm shutdown. Try again.');
      return;
    }
    for (const name of [storage, 'openasrportal-admin-session', 'openasrinput-settings-token'])
      sessionStorage.removeItem(name);
    const chinese = zh();
    finish('');
    const notice = document.createElement('section');
    notice.setAttribute('role', 'status');
    notice.id = 'settings-closed';
    const title = document.createElement('h2');
    title.textContent = chinese ? '设置已关闭' : 'Settings closed';
    const hint = document.createElement('p');
    hint.textContent = chinese ? '窗口将在 2 秒后自动关闭。' : 'This window will close in 2 seconds.';
    notice.append(title, hint);
    Object.assign(document.body.style, { margin: '0', minHeight: '100vh', display: 'grid',
      placeItems: 'center', font: '16px system-ui', textAlign: 'center', colorScheme: 'light dark' });
    document.body.append(notice);
    setTimeout(() => {
      window.close();
      hint.textContent = chinese ? '可关闭此浏览器标签页。' : 'You can close this browser tab.';
    }, 2000);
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
    const password = document.getElementById('admin-key');
    const remember = document.getElementById('remember-password');
    remember.parentElement.hidden = !state.local;
    remember.checked = state.remembered && !!password;
    if (state.serviceOrigin) window.settingsAccess.serviceOrigin = state.serviceOrigin;
    function translate() {
      button.textContent = zh() ? '退出设置' : 'Exit settings';
      remember.nextElementSibling.textContent = zh()
        ? '在本机记住密码（30 天）' : 'Remember password on this computer for 30 days';
      if (state.remembered && password) {
        password.required = false;
        password.placeholder = zh() ? '本机已记住，点击登录' : 'Remembered here · click sign in';
      }
    }
    translate();
    new MutationObserver(translate).observe(document.documentElement, {attributes:true, attributeFilter:['lang']});
  });
})();
