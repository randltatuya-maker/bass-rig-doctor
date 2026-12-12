// main.js：engine を選び（本物のマイク／見本の音）、画面（ui.js）に渡す。録音中だけ画面を消さない（Wake Lock）。
import { createUI } from './ui.js';

const params = new URLSearchParams(location.search);
// 見本の音で動かす：?mock=1、または <html data-mock="1">（マイクを使えない場所に置く試し用のページ）
let preferMock = params.get('mock') === '1' || document.documentElement.dataset.mock === '1';

function micUsable() {
  const md = navigator.mediaDevices;
  if (!md || typeof md.getUserMedia !== 'function') return false;
  try {
    // 埋め込まれたページでマイクが許されていないとき（例：Claude のアーティファクトの中）
    const fp = document.permissionsPolicy || document.featurePolicy;
    if (fp && typeof fp.allowsFeature === 'function' && !fp.allowsFeature('microphone')) return false;
  } catch (e) { /* 判断できなければ使えるものとして進める */ }
  return true;
}

async function loadMock() {
  const m = await import('./mock-engine.js');
  return { engine: m.createEngine(), isMock: true };
}

async function getEngine() {
  if (preferMock) return loadMock();
  if (!window.isSecureContext) return { error: 'insecure' };
  if (!micUsable()) return loadMock();
  try {
    const m = await import('./engine.js');     // 音の作業役の部品。まだ無ければ見本の音で動かす
    if (typeof m.createEngine !== 'function') throw new Error('createEngine がない');
    return { engine: m.createEngine(), isMock: false };
  } catch (e) {
    console.warn('engine.js を読めないため、見本の音で動かします', e);
    return loadMock();
  }
}

// ---- Wake Lock（録音中だけ）----
let wakeLock = null, wantWake = false;
async function holdWake() {
  if (!wantWake || wakeLock || !('wakeLock' in navigator) || document.visibilityState !== 'visible') return;
  try {
    wakeLock = await navigator.wakeLock.request('screen');
    wakeLock.addEventListener('release', () => { wakeLock = null; });
  } catch (e) { wakeLock = null; /* 使えなくても録音は続ける */ }
}
function setRecording(on) {
  wantWake = on;
  if (on) holdWake();
  else if (wakeLock) { const w = wakeLock; wakeLock = null; w.release().catch(() => {}); }
}
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') holdWake(); });

function sharedCodeFromHash() {
  const m = /^#d=(.+)$/.exec(location.hash || '');
  return m ? m[1] : null;
}

const ui = createUI(document.getElementById('app'), {
  getEngine,
  preferMock: () => { preferMock = true; },
  onRecording: setRecording,
});
ui.start({ sharedCode: sharedCodeFromHash() });

// 読み込んだ後は通信なしでも動くように、アプリのファイルを端末に取っておく（sw.js は tools/make_sw.py が作る）
// 2回目からは取っておいたものを先に出すので、電波が弱い場所でもすぐ開く。新しい版は裏でひとそろい取っておき、
// 何も録っていない置く前の画面のときだけ、合図を送って入れ替え、読み込み直す。
// 録音中や結果の表示中は入れ替えない（新旧のファイルが混ざらないように）。そのときは、次に開いたときに新しくなる。
if ('serviceWorker' in navigator && window.isSecureContext) {
  const sw = navigator.serviceWorker;
  let asked = false, reloaded = false;
  sw.addEventListener('controllerchange', () => { if (!asked || reloaded) return; reloaded = true; location.reload(); });
  const tryActivate = (reg) => {
    const w = reg && reg.waiting;
    if (!w || !sw.controller || asked || !ui.canReload()) return;
    asked = true; w.postMessage('skip-waiting');
  };
  window.addEventListener('load', () => {
    sw.register('./sw.js').then((reg) => {
      tryActivate(reg);
      setTimeout(() => tryActivate(reg), 3000);       // 起動の準備（録りかけを戻すなど）が終わってからもう一度
      // そのあとも、最初の画面に戻ったとき・画面に戻ってきたときに入れ替えられるよう、ときどき確かめる
      setInterval(() => tryActivate(reg), 30000);
      document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') tryActivate(reg); });
      reg.addEventListener('updatefound', () => {
        const nw = reg.installing;
        if (nw) nw.addEventListener('statechange', () => { if (nw.state === 'installed') { tryActivate(reg); setTimeout(() => tryActivate(reg), 3000); } });
      });
    }).catch(() => { /* 使えなくても動く */ });
  });
}
window.addEventListener('hashchange', () => { const c = sharedCodeFromHash(); if (c) ui.openShared(c); });
