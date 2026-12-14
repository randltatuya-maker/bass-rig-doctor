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
// 曲線。'out'・'in-out'・'drawer'・'linear'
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
// 録音の始まりと終わり：朱の画面が、上から幕のように開く／入ってきた上へ閉じる（12/14）。
// 中身（秒数・止めるボタン）は最後の位置に置いたまま動かさず、画面を clip-path の inset で上から開く。押す所が指の下を通り過ぎないため、
// 止めるボタンは幕が届いたときから押せる（それまでに同じ位置を押しても、clip の外なので何も起きない。誤って2度押ししても止まらない）。
// 動いている途中で反対の動きが始まったら、いまの開き具合から向きを変える。
let curtain = null;   // { el, anim } いま動いている幕
const insetB = (p) => `inset(0px 0px ${(Math.round(p * 10) / 10)}% 0px)`;
function curtainOpen(el) {      // いま開いている割合（0〜1。下側の inset から）
  try {
    const c = getComputedStyle(el).clipPath, m = /inset\(([^)]*)\)/.exec(c || '');
    if (!m) return 1;
    const v = m[1].trim().split(/\s+/), b = v.length >= 3 ? v[2] : v[0];
    const n = parseFloat(b); if (!Number.isFinite(n)) return 1;
    return /%$/.test(b) ? 1 - n / 100 : 1 - n / (el.clientHeight || innerHeight);
  } catch (e) { return 1; }
}
function stopCurtain() {
  if (!curtain) return null;
  const c = curtain; curtain = null;
  const open = c.anim && c.anim.playState !== 'finished' ? curtainOpen(c.el) : null;
  if (c.anim) c.anim.cancel();
  return open;
}
// 始まり：新しい画面（root。録音中の朱）を、上から下へ開く。前の画面の写しは下に置く。
// すべり込む感じを残すため、見出しと秒数だけ少し上から下りる（止めるボタンは動かさない）
export function reveal(root, ghost) {
  const open = stopCurtain();
  if (!ghost) { anim(root, [{ opacity: 0 }, { opacity: 1 }], { dur: 120 }); return null; }
  ghost.classList.add('under');
  root.after(ghost); restoreScroll(ghost);
  const from = open !== null && open > 0 && open < 1 ? open : 0;
  const d = ms('reveal');
  const a = anim(root, [{ clipPath: insetB((1 - from) * 100) }, { clipPath: insetB(0) }], { dur: d, easing: 'drawer' });
  root.querySelectorAll(':scope > .hd, :scope > .rec-what, :scope > .rec-time').forEach((el) => anim(el, [{ opacity: 0.4, transform: 'translateY(-16px)' }, { opacity: 1, transform: 'none' }], { dur: d, easing: 'drawer' }));
  const done = () => { ghost.remove(); if (curtain && curtain.anim === a) curtain = null; };
  if (!a) done(); else { curtain = { el: root, anim: a }; a.finished.then(done, done); }
  return a;
}
// 終わり：録音中の画面の写しを上に置き、下から上へ閉じる（入ってきた上へ戻る）。下の新しい画面はその間も押せる
export function recede(root, ghost) {
  const open = stopCurtain();
  if (!ghost) { anim(root, [{ opacity: 0 }, { opacity: 1 }], { dur: 120 }); return null; }
  ghost.classList.add('over');
  root.after(ghost); restoreScroll(ghost);
  const from = open !== null && open > 0 && open < 1 ? open : 1;
  const a = anim(ghost, [{ clipPath: insetB((1 - from) * 100) }, { clipPath: insetB(100) }], { dur: ms('recede'), easing: 'drawer' });
  const done = () => { ghost.remove(); if (curtain && curtain.anim === a) curtain = null; };
  if (!a) done(); else { curtain = { el: ghost, anim: a }; a.finished.then(done, done); }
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
