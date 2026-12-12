// share-store.test.js：持ち帰り（share.js）の往復と、保存（store.js）が IndexedDB なしで動くこと
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { analyzeTake, compareTakes, BANDS, N_POINTS } from '../../js/analysis.js';
import { encodeSession, decodeSession } from '../../js/share.js';
import * as store from '../../js/store.js';
import { bass, bandTone, noise, mix, rmsOf } from './synth.js';

function makeSession(venue = 'スタジオ（客席の後ろ・右寄り）') {
  const sr = 48000;
  const solo = analyzeTake(mix(bass(6, sr, { amp: 0.2 }), noise(6, sr, -70)), sr);
  const band = analyzeTake(mix(bass(6, sr, { amp: 0.2 }), bandTone(170, 310, 6, sr, 0.1), noise(6, sr, -70, 2)), sr);
  return {
    venue, date: '2026-12-12', createdAt: 1765500000000, mic: 'builtin', memo: 'リハ1回目。PA卓の横',
    comparison: compareTakes(solo, band),
    soloSpectrum: Array.from(solo.spectrum), bandSpectrum: Array.from(band.spectrum),
    soloSeconds: solo.usedSeconds, bandSeconds: band.usedSeconds,
  };
}

test('6) share の往復：判定・会場名が同じ、800文字以内', async () => {
  const s = makeSession();
  const code = await encodeSession(s);
  assert.ok(code.length <= 800, `長さ ${code.length}`);
  assert.match(code, /^[zj][A-Za-z0-9_-]+$/);
  const d = await decodeSession(code);
  assert.ok(d);
  assert.equal(d.venue, s.venue);
  assert.equal(d.date, s.date);
  assert.equal(d.memo, s.memo);
  assert.equal(d.mic, s.mic);
  assert.deepEqual(d.comparison.bands.map((b) => b.verdict), s.comparison.bands.map((b) => b.verdict));
  assert.deepEqual(d.comparison.bands.map((b) => b.id), BANDS.map((b) => b.id));
  assert.equal(d.comparison.worst, s.comparison.worst);
  assert.deepEqual(d.comparison.notes, s.comparison.notes);
  assert.equal(d.soloSpectrum.length, N_POINTS);
  assert.equal(d.bandSpectrum.length, N_POINTS);
  for (let i = 0; i < N_POINTS; i++) assert.ok(Math.abs(d.bandSpectrum[i] - s.bandSpectrum[i]) < 6, `点${i}`);
  for (let i = 0; i < BANDS.length; i++) assert.ok(Math.abs(d.comparison.bands[i].gapDb - s.comparison.bands[i].gapDb) <= 0.05);
});

test('share：しきい値ちょうど付近の差でも、丸めで判定が変わらない', async () => {
  const s = makeSession();
  s.comparison = { ...s.comparison, bands: s.comparison.bands.map((b) => ({ ...b })) };
  s.comparison.bands[0].gapDb = 3.04; s.comparison.bands[0].verdict = 'mixed';    // 丸めると 3.0（front 側）
  s.comparison.bands[1].gapDb = 10.03; s.comparison.bands[1].verdict = 'buried';  // 丸めると 10.0（mixed 側）
  const d = await decodeSession(await encodeSession(s));
  assert.equal(d.comparison.bands[0].verdict, 'mixed');
  assert.equal(d.comparison.bands[1].verdict, 'buried');
});

test('share：CompressionStream がない環境でも 800 文字以内で往復できる', async () => {
  const saved = globalThis.CompressionStream;
  try {
    globalThis.CompressionStream = undefined;
    const s = makeSession();
    const code = await encodeSession(s);
    assert.equal(code[0], 'j');
    assert.ok(code.length <= 800, `長さ ${code.length}`);
    const d = await decodeSession(code);
    assert.equal(d.venue, s.venue);
    assert.deepEqual(d.comparison.bands.map((b) => b.verdict), s.comparison.bands.map((b) => b.verdict));
  } finally { globalThis.CompressionStream = saved; }
});

test('share：壊れた文字列は null', async () => {
  for (const bad of ['', 'x', 'zAAAA', 'j!!!', 'jeyJ2IjoyfQ', null, 123]) assert.equal(await decodeSession(bad), null);
});

test('7) store：IndexedDB のない環境（node）でメモリ上で動く', async () => {
  assert.equal(typeof indexedDB, 'undefined');
  const a = makeSession('会場A'), b = makeSession('会場B');
  b.createdAt = a.createdAt + 1000;
  const ida = await store.saveSession(a);
  const idb = await store.saveSession(b);
  assert.ok(ida && idb && ida !== idb);
  const list = await store.listSessions();
  assert.deepEqual(list.slice(0, 2).map((s) => s.venue), ['会場B', '会場A']);   // 新しい順
  assert.equal((await store.getSession(ida)).venue, '会場A');
  // 上書き
  await store.saveSession({ ...(await store.getSession(ida)), memo: '書き直し' });
  assert.equal((await store.getSession(ida)).memo, '書き直し');
  assert.equal((await store.listSessions()).filter((s) => s.id === ida).length, 1);
  // 録音（Int16 で保存）
  const pcm = mix(bass(1, 48000, { amp: 0.3 }));
  await store.saveTakePcm(ida, 'solo', 48000, pcm);
  const got = await store.loadTakePcm(ida, 'solo');
  assert.equal(got.sampleRate, 48000);
  assert.equal(got.pcm.length, pcm.length);
  let maxErr = 0; for (let i = 0; i < pcm.length; i++) maxErr = Math.max(maxErr, Math.abs(got.pcm[i] - pcm[i]));
  assert.ok(maxErr < 1 / 32767 + 1e-6, `誤差 ${maxErr}`);
  assert.equal(await store.loadTakePcm(ida, 'band'), null);
  // 保存したものを外から書き換えても、保存した中身は変わらない
  const s1 = await store.getSession(idb); s1.venue = '書き換え';
  assert.equal((await store.getSession(idb)).venue, '会場B');
  // 消す
  await store.deleteSession(ida);
  assert.equal(await store.getSession(ida), null);
  assert.equal(await store.loadTakePcm(ida, 'solo'), null);
  assert.ok(!(await store.listSessions()).some((s) => s.id === ida));
});

test('壊れた・書き換えられた持ち帰りのコードは開かない（null）', async () => {
  const j = (o) => 'j' + Buffer.from(JSON.stringify(o)).toString('base64url');
  const ok = { v: 1, g: [0.1, -0.2, 12, 6, 7] };
  assert.ok(await decodeSession(j(ok)), '正しい形は開ける');
  assert.equal(await decodeSession(j({ v: 1, g: [1, 2] })), null, '帯が足りない');
  assert.equal(await decodeSession(j({ v: 1, g: [1, 2, 3, 4, 1e308] })), null, '大きすぎる数');
  assert.equal(await decodeSession(j({ v: 1, g: [1, 2, 3, 4, '5'] })), null, '数でない');
  assert.equal(await decodeSession(j({ v: 1, g: [1, 2, 3, 4, null] })), null, '空の値');
  assert.equal(await decodeSession(j({ v: 1, g: [1, 2, 3, 4, 5], s: ['<img>'] })), null, '図が数でない');
  assert.equal(await decodeSession(j({ v: 1, g: [1, 2, 3, 4, 5], st: 0 })), null, '間引きの値がおかしい');
  assert.equal(await decodeSession(j({ v: 2, g: [1, 2, 3, 4, 5] })), null, '版が違う');
  assert.equal(await decodeSession('zAAAA'), null, '圧縮が壊れている');
  assert.equal(await decodeSession('でたらめ'), null);
});

test('書き換えたリンク：判定といちばん悪い帯は、差から求め直す', async () => {
  const j = (o) => 'j' + Buffer.from(JSON.stringify(o)).toString('base64url');
  const d = await decodeSession(j({ v: 1, g: [30, 30, 30, 30, 30], r: 'fffff', w: null }));
  assert.deepEqual(d.comparison.bands.map((b) => b.verdict), Array(5).fill('buried'));
  const d2 = await decodeSession(j({ v: 1, g: [0, 0, 14, 6, 7], r: 'ffbmm', w: 0 }));
  assert.equal(d2.comparison.worst, 2);
  // 丸めで境目をまたいだときだけ、載せてある判定を使う
  const d3 = await decodeSession(j({ v: 1, g: [3, 0, 10, 0, 0], r: 'mfbff' }));
  assert.deepEqual(d3.comparison.bands.map((b) => b.verdict), ['mixed', 'front', 'buried', 'front', 'front']);
  // 境目の反対側ではない判定（3dB で「埋」、10dB で「前」）は使わない
  const d4 = await decodeSession(j({ v: 1, g: [3, 0, 10, 0, 0], r: 'bfbff' }));
  assert.deepEqual(d4.comparison.bands.map((b) => b.verdict), ['front', 'front', 'buried', 'front', 'front']);
  const d5 = await decodeSession(j({ v: 1, g: [3, 0, 10, 0, 0], r: 'fffff' }));
  assert.deepEqual(d5.comparison.bands.map((b) => b.verdict), ['front', 'front', 'mixed', 'front', 'front']);
});
