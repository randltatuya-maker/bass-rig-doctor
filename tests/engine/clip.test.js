// clip.test.js：割れの見方（12/22）。「割れ」＝波の頭が天井（±1）に当たった所。天井の手前で止まった大きな音は割れではない。
// 録音中の印（createClipWatch）は、録り始めの指の音を数えず、直近 0.5 秒で天井に当たったサンプルが 0.1% を超えたときだけ点く。
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { analyzeTake, compareTakes, takeNotes, clipRatioOf, createClipWatch, isClipSample, CLIP_LEVEL, CLIP_RATIO, LEVELS } from '../../js/analysis.js';
import { sine, bass, noise, mix } from './synth.js';

const SR = 48000;
// 端末に残して戻したときと同じ丸め（store.js の saveTakePcm → loadTakePcm）
const viaInt16 = (pcm) => Float32Array.from(pcm, (v) => Math.round(Math.max(-1, Math.min(1, v)) * 32767) / 32767);
const scaleTo = (pcm, peak) => { let m = 0; for (const v of pcm) m = Math.max(m, Math.abs(v)); return Float32Array.from(pcm, (v) => (v / m) * peak); };
const clamp = (pcm) => Float32Array.from(pcm, (v) => Math.max(-1, Math.min(1, v)));

test('1) 天井の手前（ピーク 0.99）の低い音は、割れにならない（保存を通しても）', () => {
  for (const f of [31, 41, 55, 110]) {
    const x = scaleTo(sine(f, 4, SR, 1), 0.99);
    assert.equal(clipRatioOf(x), 0, `${f}Hz`);
    assert.equal(clipRatioOf(viaInt16(x)), 0, `${f}Hz（Int16）`);
    assert.equal(analyzeTake(x, SR).clipRatio, 0, `${f}Hz analyzeTake`);
  }
  // 弾いた音（アタックのある合成のベース）を天井の手前まで持ち上げても割れにならない
  const b = scaleTo(mix(bass(6, SR), noise(6, SR, -70)), 0.995);
  assert.equal(analyzeTake(b, SR).clipRatio, 0);
  assert.ok(!compareTakes(analyzeTake(b, SR), analyzeTake(b, SR)).notes.some((k) => k.endsWith('_clipped')));
  assert.ok(!takeNotes(analyzeTake(b, SR), 'cur').includes('cur_clipped'));
});

test('2) 天井で頭打ちの音は割れになる（保存を通しても）', () => {
  const hot = clamp(scaleTo(sine(41, 4, SR, 1), 1.12));     // 1dB ほど天井を越えて、頭が平らになった
  const r = clipRatioOf(hot);
  assert.ok(r > CLIP_RATIO, `clipRatio ${r}`);
  assert.ok(clipRatioOf(viaInt16(hot)) > CLIP_RATIO, 'Int16 を通しても割れ');
  assert.equal(analyzeTake(hot, SR).clipRatio, r, 'analyzeTake と clipRatioOf は同じ数え方');
  assert.ok(takeNotes(analyzeTake(hot, SR), 'cur').includes('cur_clipped'));
  // 天井の値そのもの（Int16 の最大 32767/32767、最小 −32767/32767）は割れ。少し手前は割れではない
  assert.ok(isClipSample(1) && isClipSample(-1) && isClipSample(32767 / 32768) && isClipSample(-32768 / 32768));
  assert.ok(!isClipSample(0.998) && !isClipSample(-0.998) && CLIP_LEVEL <= 0.9995);
});

test('3) 録音中の見張り：天井の手前の大きな音では点かない', () => {
  const w = createClipWatch(SR, 0.5);
  const x = scaleTo(sine(41, 2, SR, 1), 0.99);
  for (let i = 0; i < x.length; i += 2048) w.push(x.subarray(i, i + 2048));
  assert.equal(w.count(), 0);
  assert.equal(w.clipping(), false);
});

test('4) 録音中の見張り：録り始める前と猶予の間の天井は数えない。猶予のあとは数える', () => {
  const w = createClipWatch(SR, 0.5);
  const quiet = scaleTo(sine(110, 1, SR, 1), 0.2);
  const tap = new Float32Array(2048).fill(0); for (let i = 100; i < 600; i++) tap[i] = i % 2 ? 1 : -1;   // 指で叩いた音の代わり：500 サンプルが天井
  w.push(quiet.subarray(0, 4096));
  w.push(tap);                                   // 録るボタンを押した指の音（録り始める少し前）
  assert.equal(w.clipping(), true, '録り始める前なら、印は点く（置く前の画面の音量計）');
  w.ignoreUntil(w.total + Math.round(0.3 * SR)); // 録り始めた：ここから 0.3 秒は数えない
  assert.equal(w.count(), 0, '録り始める前の天井は捨てる');
  w.push(tap);                                   // 遅れて届いた指の音（猶予の中）
  assert.equal(w.count(), 0, '猶予の中の天井は数えない');
  w.push(quiet.subarray(0, Math.round(0.3 * SR))); // 猶予が明ける
  w.push(tap);
  assert.equal(w.count(), 500, '猶予のあとは数える');
  assert.equal(w.clipping(), true);
});

test('5) 録音中の見張り：割合で見る（0.5 秒で 0.1% を超えたら点く）。古い天井は 0.5 秒で消える', () => {
  const w = createClipWatch(SR, 0.5), win = 0.5 * SR, lim = CLIP_RATIO * win;
  const chunk = (k) => { const c = new Float32Array(2048).fill(0.1); for (let i = 0; i < k; i++) c[i * 3] = 1; return c; };
  w.push(chunk(Math.floor(lim)));                // ちょうど境目（超えていない）
  assert.equal(w.clipping(), false, `${Math.floor(lim)} サンプルでは点かない`);
  w.push(chunk(1));
  assert.equal(w.clipping(), true, '境目を超えたら点く');
  const calm = new Float32Array(2048).fill(0.1);
  for (let i = 0; i < Math.ceil(win / 2048) + 1; i++) w.push(calm);
  assert.equal(w.count(), 0, '0.5 秒たつと消える');
  assert.equal(w.clipping(), false);
});

test('6) 音量の境目：「大きすぎる」をピークでは決めない（loudPeak は使わない）', () => {
  assert.equal(LEVELS.loudPeak, undefined);
  assert.ok(Number.isFinite(LEVELS.floor) && Number.isFinite(LEVELS.quiet));
});
