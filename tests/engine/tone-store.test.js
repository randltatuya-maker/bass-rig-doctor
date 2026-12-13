// tone-store.test.js：アンプの前の記録（mode 'amp'）の保存・読み込み・消去と、録りかけの置き場が客席と分かれていること
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { analyzeTake, compareTone, summarizeTake, compareTakes } from '../../js/analysis.js';
import * as store from '../../js/store.js';
import { bass, bandTone, noise, mix } from './synth.js';

const SR = 48000;

test('保存) mode \'amp\' の記録を保存・読み込み・消去できる（比べる相手の写しも入る）', async () => {
  const refA = analyzeTake(mix(bass(4, SR, { amp: 0.2 }), noise(4, SR, -70)), SR);
  const curA = analyzeTake(mix(bass(4, SR, { amp: 0.2 }), bandTone(170, 310, 4, SR, 0.05), noise(4, SR, -70, 2)), SR);
  const refSess = { mode: 'amp', name: 'スタジオのアンプ', date: '2026-12-13', createdAt: 1, mic: 'builtin', memo: '', take: summarizeTake(refA), seconds: refA.duration, ref: null, tone: null };
  const refId = await store.saveSession(refSess);
  const pcm = mix(bass(1, SR, { amp: 0.3 }));
  await store.saveTakePcm(refId, 'solo', SR, pcm);
  const got = await store.getSession(refId);
  assert.equal(got.mode, 'amp');
  assert.equal(got.name, 'スタジオのアンプ');
  assert.deepEqual(got.take.bandDb, refSess.take.bandDb);
  assert.equal((await store.loadTakePcm(refId, 'solo')).pcm.length, pcm.length);
  // 比べる相手の写しを持つ記録
  const copy = { id: refId, name: got.name, date: got.date, ...got.take };
  const tone = compareTone(copy, curA);
  const curId = await store.saveSession({ mode: 'amp', name: '会場のアンプ', date: '2026-12-14', createdAt: 2, mic: 'builtin', memo: '', take: summarizeTake(curA), seconds: curA.duration, ref: copy, tone });
  const cur = await store.getSession(curId);
  assert.equal(cur.ref.id, refId);
  assert.equal(cur.ref.name, 'スタジオのアンプ');
  assert.deepEqual(cur.tone.bands.map((b) => b.verdict), tone.bands.map((b) => b.verdict));
  assert.ok(cur.ref.spectrum.length > 100 && cur.ref.bandDb.length === 5);
  const list = await store.listSessions();
  assert.ok(list.filter((s) => s.id === refId || s.id === curId).every((s) => s.mode === 'amp'));
  // 比べる相手の記録を消しても、写しを持つ記録の結果はそのまま見られる（写しから計算し直しても同じ）
  await store.deleteSession(refId);
  assert.equal(await store.getSession(refId), null);
  assert.equal(await store.loadTakePcm(refId, 'solo'), null);
  const cur2 = await store.getSession(curId);
  assert.deepEqual(compareTone(cur2.ref, cur2.take).bands.map((b) => b.verdict), tone.bands.map((b) => b.verdict));
  await store.deleteSession(curId);
  assert.ok(!(await store.listSessions()).some((s) => s.id === curId));
});

test('保存) mode のない古い記録は、客席の記録として読める', async () => {
  const solo = analyzeTake(mix(bass(4, SR, { amp: 0.2 }), noise(4, SR, -70)), SR);
  const band = analyzeTake(mix(bass(4, SR, { amp: 0.2 }), bandTone(170, 310, 4, SR, 0.1), noise(4, SR, -70, 2)), SR);
  const old = { venue: '前の会場', date: '2026-12-01', createdAt: 3, mic: 'builtin', memo: '', comparison: compareTakes(solo, band), soloSpectrum: [], bandSpectrum: [], soloSeconds: 4, bandSeconds: 4 };
  assert.equal(store.sessionMode(old), 'seat');
  assert.equal(store.sessionMode({ ...old, mode: 'amp' }), 'amp');
  assert.equal(store.sessionMode({ ...old, mode: 'なにか' }), 'seat');
  const id = await store.saveSession(old);
  const got = await store.getSession(id);
  assert.equal(got.mode, 'seat');
  assert.equal(got.venue, '前の会場');
  assert.ok((await store.listSessions()).find((s) => s.id === id).mode === 'seat');
  await store.deleteSession(id);
});

test('保存) 録りかけの置き場は、客席（pending）とアンプの前（pending-amp）で分かれていて、互いに消し合わない', async () => {
  assert.equal(store.pendingId('seat'), 'pending');
  assert.equal(store.pendingId(undefined), 'pending');
  assert.equal(store.pendingId('amp'), 'pending-amp');
  assert.notEqual(store.PENDING_IDS.seat, store.PENDING_IDS.amp);
  const a = mix(bass(0.5, SR, { amp: 0.2 })), b = mix(bass(0.7, SR, { amp: 0.1 }));
  await store.saveTakePcm(store.pendingId('seat'), 'solo', SR, a);
  await store.saveTakePcm(store.pendingId('amp'), 'solo', SR, b);
  assert.equal((await store.loadTakePcm('pending', 'solo')).pcm.length, a.length);
  assert.equal((await store.loadTakePcm('pending-amp', 'solo')).pcm.length, b.length);
  await store.deleteTakePcm(store.pendingId('amp'), 'solo');            // アンプの前を片づけても、客席の録りかけは残る
  assert.equal(await store.loadTakePcm('pending-amp', 'solo'), null);
  assert.equal((await store.loadTakePcm('pending', 'solo')).pcm.length, a.length);
  await store.saveTakePcm(store.pendingId('amp'), 'solo', SR, b);
  await store.deleteTakePcm(store.pendingId('seat'), 'solo');           // 客席を片づけても、アンプの前の録りかけは残る
  assert.equal(await store.loadTakePcm('pending', 'solo'), null);
  assert.equal((await store.loadTakePcm('pending-amp', 'solo')).pcm.length, b.length);
  await store.deleteTakePcm('pending-amp', 'solo');
});
