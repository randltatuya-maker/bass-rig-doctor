// motion.js：画面の動きの小さな道具。長さと曲線は css/app.css の :root の変数（--dur-*・--ease-*）から読む。
// 決まり：動かすのは transform・opacity・clip-path だけ。動きの途中でも押せる（pointer-events を止めない）。
// 動きを減らす設定では、位置・大きさ・切り抜きの動きをやめ、150ms 以内の opacity だけにする（進み具合のような情報は残す）。
// 終わった動きは効果を残さない（fill は backwards）。終わった後の見た目は、いつも CSS と DOM の状態だけで決まる。

const mq = typeof matchMedia === 'function' ? matchMedia('(prefers-reduced-motion: reduce)') : null;
export const reduced = () => !!(mq && mq.matches);

const cache = {};
// 長さ（ms）。--dur-<name> を読む
export function ms(name) {
  if (cache[name] !== undefined) return cache[name];
  const v = getComputedStyle(document.documentElement).getPropertyValue('--dur-' + name).trim();
  const n = parseFloat(v);
  return (cache[name] = Number.isFinite(n) ? (/ms$/.test(v) ? n : n * 1000) : 200);
}
// 曲線。'out'・'in-out'・'linear'
export function ease(name) {
  if (name === 'linear') return 'linear';
  const k = 'e:' + name;
  if (cache[k] !== undefined) return cache[k];
  return (cache[k] = getComputedStyle(document.documentElement).getPropertyValue('--ease-' + name).trim() || 'ease-out');
}

// 動かす。opts = { dur, delay, easing, iterations, direction, info }
// info: 情報を表す動き（再生の進み具合）。動きを減らす設定でも、そのまま動かす
export function anim(el, frames, opts = {}) {
  if (!el || typeof el.animate !== 'function') return null;
  let { dur = 200, delay = 0, easing = 'out', iterations = 1, direction = 'normal', info = false } = opts;
  if (reduced() && !info) {
    if (iterations === Infinity) return null;                 // 脈打つ動きは止める
    if (!frames.every((f) => 'opacity' in f)) return null;   // 位置・大きさ・切り抜きだけの動きはしない
    frames = frames.map((f) => ({ opacity: f.opacity }));
    dur = Math.min(dur, 150); delay = 0; easing = 'linear';
  }
  return el.animate(frames, { duration: dur, delay, easing: ease(easing), iterations, direction, fill: 'backwards' });
}

// 3次ベジェの曲線を、数字を数える動きの中で使う（CSS の曲線と同じ形）
function bezier(x1, y1, x2, y2) {
  const cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx, cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
  const sx = (t) => ((ax * t + bx) * t + cx) * t, sy = (t) => ((ay * t + by) * t + cy) * t, dx = (t) => (3 * ax * t + 2 * bx) * t + cx;
  return (x) => {
    let t = x;
    for (let i = 0; i < 8; i++) { const e = sx(t) - x, d = dx(t); if (Math.abs(e) < 1e-5 || Math.abs(d) < 1e-6) break; t -= e / d; }
    t = Math.max(0, Math.min(1, t));
    return sy(t);
  };
}
function easeFn(name) {
  const m = /cubic-bezier\(([^)]+)\)/.exec(ease(name));
  if (!m) return (x) => 1 - Math.pow(1 - x, 3);
  const p = m[1].split(',').map(Number);
  return bezier(p[0], p[1], p[2], p[3]);
}

// ナンバーティッカー：el の中の本当の文字（テストが読む最終の値）はそのままにして、上に重ねた札で数える。
// 時計として opacity だけの動きを1つ持つので、document.getAnimations() で「動いている」と分かる。
// html(v) は途中の値 v から札の中身を作る関数
export function tick(el, from, to, html, { dur = ms('tick'), delay = 0 } = {}) {
  if (!el || reduced() || !Number.isFinite(from) || !Number.isFinite(to)) return null;
  const old = el.querySelector(':scope > .tk'); if (old) old.remove();
  const tk = document.createElement('span');
  tk.className = 'tk'; tk.setAttribute('aria-hidden', 'true');
  tk.innerHTML = html(from);
  el.appendChild(tk); el.classList.add('ticking');
  const clock = tk.animate([{ opacity: 1 }, { opacity: 1 }], { duration: dur, delay, easing: 'linear', fill: 'backwards' });
  const f = easeFn('out');
  let last = null, done = false;
  const end = () => { if (done) return; done = true; tk.remove(); if (!el.querySelector(':scope > .tk')) el.classList.remove('ticking'); };
  const step = () => {
    if (done) return;
    if (!tk.isConnected) { end(); return; }
    const p = clock.effect.getComputedTiming().progress;
    const v = from + (to - from) * f(p === null ? (clock.playState === 'finished' ? 1 : 0) : p);
    const h = html(v); if (h !== last) { tk.innerHTML = h; last = h; }
    requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
  clock.finished.then(end, end);
  return clock;
}

// 画面の写し（切り替えの間だけ、前の画面を下か上に置いておく）。押せず、読み上げもされない
export function snapshot(root) {
  if (!root || reduced()) return null;
  const g = root.cloneNode(true);
  g.removeAttribute('id');
  g.classList.add('screen-ghost');
  g.setAttribute('aria-hidden', 'true'); g.inert = true;
  // 試験や操作が写しの方をつかまないよう、操作の目印と入力欄の名前を外す
  const marks = ['data-act', 'data-time', 'data-live-wait', 'data-graph', 'data-listen', 'data-cards', 'data-scrub', 'data-scrub-bar', 'data-scrub-foot', 'data-loop-line'];
  g.querySelectorAll(marks.map((a) => '[' + a + ']').join(',')).forEach((e) => { for (const a of marks) e.removeAttribute(a); });
  g.querySelectorAll('input[id],textarea[id]').forEach((e) => e.removeAttribute('id'));
  // 送っていた位置を控える（写しを置いたあとで同じ位置へ送る。置く前の画面を送ってから録るボタンを押したとき、下の画面が先頭へ飛ばないように）
  const src = [root, ...root.querySelectorAll('[data-scroll-y]')], dst = [g, ...g.querySelectorAll('[data-scroll-y]')];
  g._tops = src.map((e) => e.scrollTop); g._boxes = dst;
  return g;
}
// 写しを置いたあとに呼ぶ：控えておいた送り位置を写しへ移す
function restoreScroll(g) {
  if (!g || !g._tops) return;
  g._boxes.forEach((e, i) => { if (g._tops[i]) e.scrollTop = g._tops[i]; });
}
const circle = (r, x, y) => `circle(${Math.round(r)}px at ${Math.round(x)}px ${Math.round(y)}px)`;
const far = (x, y) => Math.ceil(Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y))) + 2;

// 丸く広がる切り替え（circular reveal）：新しい画面（root）を、押した点から丸く広げる。前の画面の写しは下に置く
export function reveal(root, ghost, x, y) {
  if (!ghost) { anim(root, [{ opacity: 0 }, { opacity: 1 }], { dur: 120 }); return null; }
  ghost.classList.add('under');
  root.after(ghost); restoreScroll(ghost);
  const a = anim(root, [{ clipPath: circle(0, x, y) }, { clipPath: circle(far(x, y), x, y) }], { dur: ms('reveal'), easing: 'in-out' });
  const done = () => ghost.remove();
  if (!a) done(); else a.finished.then(done, done);
  return a;
}
// 朱が引く：前の画面（録音中）の写しを上に置き、押した点へ丸く縮める。下の新しい画面はその間も押せる
export function recede(root, ghost, x, y) {
  if (!ghost) return null;
  ghost.classList.add('over');
  root.after(ghost); restoreScroll(ghost);
  const a = anim(ghost, [{ clipPath: circle(far(x, y), x, y) }, { clipPath: circle(0, x, y) }], { dur: ms('recede'), easing: 'in-out' });
  const done = () => ghost.remove();
  if (!a) done(); else a.finished.then(done, done);
  return a;
}

// 下から少し上がって出る（見出し・注意の1行・ページ）
export function rise(el, { y = 8, dur = ms('enter'), delay = 0 } = {}) {
  return anim(el, [{ opacity: 0, transform: `translateY(${y}px)` }, { opacity: 1, transform: 'none' }], { dur, delay });
}
// 文字の入れ替え：新しい文字が下から入る
export function swapIn(el, { dur = ms('swap'), delay = 0, y = 6 } = {}) {
  return anim(el, [{ opacity: 0, transform: `translateY(${y}px)` }, { opacity: 1, transform: 'none' }], { dur, delay });
}
