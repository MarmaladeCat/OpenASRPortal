// Real client-box clipping, including the sidebar's scrollbar and borders.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { language } = require('./language_ui.cjs');

const measure = `(() => {
  const tab = document.querySelector('#admin-nav [aria-selected="true"]');
  const nav = document.getElementById('admin-nav');
  const sidebar = nav.closest('.sidebar');
  const box = tab.getBoundingClientRect();
  const clips = [nav, sidebar].map(element => {
    const rect = element.getBoundingClientRect();
    const left = rect.left + element.clientLeft, top = rect.top + element.clientTop;
    return {left, top, right:left+element.clientWidth, bottom:top+element.clientHeight};
  });
  const viewport = {
    left:Math.max(0, ...clips.map(r=>r.left)), top:Math.max(0, ...clips.map(r=>r.top)),
    right:Math.min(document.documentElement.clientWidth, ...clips.map(r=>r.right)),
    bottom:Math.min(innerHeight, ...clips.map(r=>r.bottom))
  };
  return {selected:tab.id, tab:{left:box.left,top:box.top,right:box.right,bottom:box.bottom},
    viewport, clientWidth:document.documentElement.clientWidth,
    visible:box.left>=viewport.left-1 && box.right<=viewport.right+1 &&
      box.top>=viewport.top-1 && box.bottom<=viewport.bottom+1,
    navScroll:nav.scrollLeft, sidebarScroll:sidebar.scrollTop,
    focus:document.activeElement.id};
})()`;

module.exports = async function checkNavigation(window, root, wait) {
  const js = (code) => window.webContents.executeJavaScript(code);
  const directory = fs.mkdtempSync(path.join(root, 'test-results', 'navigation-visibility-'));
  const results = [],
    failures = [];
  const check = (condition, message) => {
    if (!condition) failures.push(message);
  };
  const settle = () =>
    js(`new Promise(resolve => {
    let remaining=8;function frame(){if(--remaining)requestAnimationFrame(frame);else resolve();}
    requestAnimationFrame(frame);
  })`);
  const reload = async () => {
    await js('window.navigationReloadMarker=true');
    window.reload();
    await wait(`!window.navigationReloadMarker && document.getElementById('workspace') &&
      !document.getElementById('workspace').hidden &&
      document.querySelectorAll('#usage-summary article').length===6`);
    await settle();
  };
  try {
    for (const locale of ['en', 'zh-CN']) {
      window.webContents.setZoomFactor(1);
      window.setContentSize(360, 800);
      await language(window, locale);
      await js(`document.getElementById('tab-usage').click()`);
      await reload();
      let release;
      const pending = new Promise((resolve) => {
        window.webContents.session.webRequest.onBeforeRequest(
          { urls: ['*://127.0.0.1/v1/admin/hotwords/public-dictionaries'] },
          (_details, callback) => {
            release = () => callback({});
            resolve();
          }
        );
      });
      try {
        await js(`document.getElementById('tab-public').click()`);
        await Promise.race([
          pending,
          new Promise((_, reject) =>
            setTimeout(() => reject(Error('Public listing request not intercepted')), 5000)
          )
        ]);
        const before = await js(measure);
        release();
        release = null;
        await wait(`!document.getElementById('public-refresh').disabled &&
          document.querySelectorAll('#public-list article').length>0`);
        await settle();
        const after = await js(measure);
        results.push({ locale, scenario: 'delayed-public', before, after });
        check(after.visible, `${locale}: async Public tab clipped`);
        check(after.focus === before.focus, `${locale}: async Public moved focus`);
        if (locale === 'en')
          check(
            after.clientWidth < before.clientWidth,
            'English Public reproduction must actually introduce a viewport scrollbar'
          );
        fs.writeFileSync(
          path.join(directory, `${locale}-public.png`),
          (await window.webContents.capturePage()).toPNG()
        );
      } finally {
        if (release) release();
        window.webContents.session.webRequest.onBeforeRequest(null);
      }
      for (const [width, height, zoom] of [
        [1280, 720, 1.5],
        [1600, 720, 2],
        [1280, 720, 2],
        [360, 800, 2]
      ]) {
        window.setContentSize(width, height);
        window.webContents.setZoomFactor(zoom);
        await settle();
        await js(`document.getElementById('tab-proxy').click()`);
        await reload();
        const restored = await js(measure);
        check(restored.visible, `${locale}/${width}/${zoom}: restored Proxy clipped`);
        check(restored.focus !== 'tab-proxy', `${locale}/${width}/${zoom}: reload stole tab focus`);
        // Check idempotence and lack of observer feedback after layout settles.
        await js(`window.navigationScrolls=0;
          document.getElementById('admin-nav').addEventListener('scroll',()=>window.navigationScrolls++);
          document.querySelector('.sidebar').addEventListener('scroll',()=>window.navigationScrolls++);`);
        await settle();
        const stable = await js(measure);
        check(await js('window.navigationScrolls===0'), `${locale}/${width}/${zoom}: scroll loop`);
        check(stable.focus === restored.focus, `${locale}/${width}/${zoom}: observer moved focus`);
        results.push({ locale, width, height, zoom, scenario: 'reload', restored, stable });
        fs.writeFileSync(
          path.join(directory, `${locale}-${width}-${zoom}-reload.png`),
          (await window.webContents.capturePage()).toPNG()
        );
        // Trusted wheel input must relinquish auto-reveal, even on a later size change.
        if (width === 1280 && zoom === 1.5) {
          await js(`document.getElementById('tab-proxy').click()`);
          await settle();
          const beforeManual = await js(measure);
          const pointer =
            await js(`(() => {const r=document.querySelector('.sidebar').getBoundingClientRect();
            window.navigationWheel=false;
            document.querySelector('.sidebar').addEventListener('wheel',e=>window.navigationWheel=e.isTrusted,{once:true});
            return {x:r.left+30,y:r.top+30};})()`);
          window.webContents.debugger.attach('1.3');
          try {
            await window.webContents.debugger.sendCommand('Input.dispatchMouseEvent', {
              type: 'mouseWheel',
              x: pointer.x,
              y: pointer.y,
              deltaY: -120,
              deltaX: 0
            });
          } finally {
            window.webContents.debugger.detach();
          }
          await wait('window.navigationWheel');
          await settle();
          const manual = await js(measure);
          check(
            manual.sidebarScroll < beforeManual.sidebarScroll,
            `${locale}: wheel did not scroll sidebar`
          );
          await js(`document.querySelector('.sidebar').style.maxHeight='280px'`);
          await settle();
          const resized = await js(measure);
          check(
            Math.abs(resized.sidebarScroll - manual.sidebarScroll) < 1,
            `${locale}: observer fought manual scroll`
          );
          await js(`document.querySelector('.sidebar').style.maxHeight='';
            document.getElementById('tab-proxy').click()`);
          await settle();
          const reselected = await js(measure);
          check(reselected.visible, `${locale}: explicit reselection did not re-arm visibility`);
          results.push({ locale, scenario: 'manual-scroll', manual, resized, reselected });
        }
      }
    }
  } finally {
    fs.writeFileSync(
      path.join(directory, 'regressions.json'),
      JSON.stringify({ results, failures, browser: process.versions }, null, 2)
    );
  }
  assert.deepEqual(failures, [], `Navigation visibility failures; evidence ${directory}`);
  console.log(`PASS navigation async/reload/manual-scroll regressions; evidence ${directory}`);
};
module.exports.measure = measure;

module.exports.checkKeyboard = async function checkKeyboard(window, root, wait) {
  const js = (code) => window.webContents.executeJavaScript(code);
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const directory = fs.mkdtempSync(path.join(root, 'test-results', 'navigation-keyboard-'));
  const results = [],
    failures = [];
  const check = (value, message) => {
    if (!value) failures.push(message);
  };
  const key = async (keyCode) => {
    window.webContents.sendInputEvent({ type: 'keyDown', keyCode });
    window.webContents.sendInputEvent({ type: 'keyUp', keyCode });
    await sleep(150);
  };
  window.show();
  window.focus();
  window.webContents.focus();
  window.webContents.setZoomFactor(1.5);
  await wait('document.querySelectorAll("#usage-summary article").length===6');
  assert.equal(
    await js('fetch("/admin/app.js").then(r=>r.text())'),
    fs.readFileSync(path.join(root, 'src/openasrportal/presentation/web/app.js'), 'utf8')
  );
  await js(`window.keyboardTrace=[];window.keyboardErrors=[];
    document.querySelector('.sidebar').addEventListener('keydown',e=>
      keyboardTrace.push({key:e.key,trusted:e.isTrusted,prevented:e.defaultPrevented}));
    window.addEventListener('error',e=>keyboardErrors.push(e.message));`);
  try {
    for (const locale of ['en', 'zh-CN']) {
      await language(window, locale);
      for (const method of ['End', 'Home', 'Arrow', 'Click']) {
        window.setContentSize(1280, 720);
        await js(`document.getElementById('keyboard-size-fixture')?.remove()`);
        await sleep(200);
        await js(`document.getElementById('tab-upstream').click();window.keyboardTrace=[]`);
        if (method === 'End' || method === 'Home') await key(method);
        else if (method === 'Arrow') {
          await js(`document.getElementById('tab-access').click()`);
          await key('Right');
        } else await js(`document.getElementById('tab-proxy').click()`);
        const selection = await js('window.keyboardTrace');
        await key('Tab');
        await js('window.keyboardFocus=document.activeElement');
        const before = await js(measure);
        const context = `${locale}/${method}`;
        check(
          before.selected === (method === 'Home' ? 'tab-overview' : 'tab-proxy'),
          `${context}: wrong selected page`
        );
        check(
          before.visible && !before.focus.startsWith('tab-'),
          `${context}: Tab did not leave navigation`
        );
        if (method !== 'Click')
          check(
            selection.some((e) => e.trusted && e.prevented),
            `${context}: selection key was not trusted and consumed`
          );
        window.setContentSize(1280, 480);
        await sleep(300);
        const shortened = await js(measure);
        check(shortened.visible, `${context}: real shortened window clipped selection`);
        check(
          await js('document.activeElement===window.keyboardFocus'),
          `${context}: resize moved focus`
        );
        let asynchronous;
        if (method === 'End' || method === 'Home') {
          // Explicit geometry fixture, not a claimed network response: changing
          // the nav's size after Tab makes Home's re-arming observable as well.
          await js(`new Promise(resolve=>setTimeout(()=>{
            const content=document.createElement('div');content.id='keyboard-size-fixture';
            content.setAttribute('aria-hidden','true');content.style.cssText='height:260px;flex:none';
            document.getElementById('admin-nav').prepend(content);resolve();
          },0))`);
          await sleep(300);
          asynchronous = await js(measure);
          check(asynchronous.visible, `${context}: async navigation size clipped selection`);
          check(
            await js('document.activeElement===window.keyboardFocus'),
            `${context}: async size moved focus`
          );
          fs.writeFileSync(
            path.join(directory, `${locale}-${method}.png`),
            (await window.webContents.capturePage()).toPNG()
          );
        }
        results.push({ locale, method, selection, before, shortened, asynchronous });
      }
      // These trusted keys target the sidebar itself, not a tab handler. Their
      // default scrolling intent must still suppress resize-driven correction.
      for (const manualKey of ['Home', 'End', 'PageUp', 'PageDown']) {
        window.setContentSize(1280, 720);
        await js(`document.getElementById('keyboard-size-fixture')?.remove()`);
        await sleep(200);
        await js(`(() => {document.getElementById('tab-proxy').click();
          const sidebar=document.querySelector('.sidebar');sidebar.tabIndex=-1;
          sidebar.focus({preventScroll:true});window.keyboardTrace=[];})()`);
        await key(manualKey);
        await sleep(200);
        const trace = await js('window.keyboardTrace');
        const before = await js(measure);
        window.setContentSize(1280, 480);
        await sleep(300);
        const after = await js(measure);
        check(
          trace.some((e) => e.key === manualKey && e.trusted && !e.prevented),
          `${locale}/${manualKey}: manual key was not trusted and unconsumed`
        );
        check(
          Math.abs(before.sidebarScroll - after.sidebarScroll) < 1,
          `${locale}/${manualKey}: resize fought free scroll`
        );
        results.push({ locale, manualKey, trace, before, after });
        await js(`document.querySelector('.sidebar').removeAttribute('tabindex')`);
      }
    }
    check((await js('window.keyboardErrors')).length === 0, 'Browser navigation error');
  } finally {
    fs.writeFileSync(
      path.join(directory, 'regressions.json'),
      JSON.stringify({ results, failures, browser: process.versions }, null, 2)
    );
  }
  assert.deepEqual(failures, [], `Keyboard regression failures; evidence ${directory}`);
  console.log(`PASS ${results.length} trusted selection/free-scroll checks; evidence ${directory}`);
};
