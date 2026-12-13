// tone.test.js：アンプの前で確かめる（compareTone・shapeOf）。合成した音と、境目ちょうどの数で確かめる
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { analyzeTake, compareTone, shapeOf, summarizeTake, takeProblem, BANDS, TONE, TONE_WORD, TONE_KANJI } from '../../js/analysis.js';
import { bass, bandTone, noise, mix } from './synth.js';

const SR = 48000, SEC = 6;
const idx = (id) => BANDS.findIndex((b) => b.id === id);
// 帯ごとに分けて作った音（帯の外に漏れない）。gainsDb で帯ごとに持ち上げる・削る
const AMPS = [0.05, 0.04, 0.025, 0.012, 0.005];   // 2倍（+6dB）にしても割れない大きさ
function voiced(gainsDb = [0, 0, 0, 0, 0], scale = 1) {
  const parts = BANDS.map((b, i) => bandTone(b.lo * 1.06, b.hi * 0.94, SEC, SR, AMPS[i] * scale * Math.pow(10, gainsDb[i] / 20), 40, 20 + i));
  return mix(...parts, noise(SEC, SR, -75, 3));
}

test('アンプ1) 同じ音を 6dB 大きくしただけ → 全帯「同じくらい」、levelDiffDb ≈ 6、focus なし', () => {
  const a = analyzeTake(voiced(), SR), b = analyzeTake(voiced([0, 0, 0, 0, 0], 2), SR);
  const t = compareTone(a, b);
  assert.ok(Math.abs(t.levelDiffDb - 6.02) < 0.3, `levelDiffDb ${t.levelDiffDb.toFixed(2)}`);
  assert.deepEqual(t.bands.map((x) => x.verdict), Array(5).fill('same'));
  for (const x of t.bands) assert.ok(Math.abs(x.diffDb) < 0.3, `${x.name} ${x.diffDb.toFixed(2)}`);
  assert.equal(t.focus, null);
  assert.deepEqual(t.notes, []);
  // ベースの音（帯をまたぐ倍音つき）でも同じ
  const s = mix(bass(SEC, SR, { amp: 0.15 }), noise(SEC, SR, -75)), s2 = s.map((v) => v * 2);
  const t2 = compareTone(analyzeTake(s, SR), analyzeTake(s2, SR));
  assert.ok(Math.abs(t2.levelDiffDb - 6.02) < 0.3 && t2.bands.every((x) => x.verdict === 'same'), JSON.stringify(t2.bands.map((x) => x.diffDb)));
});

// 全体の音量の差は、5つの帯の差の中央値。期待値は「変えていない帯は 0（同じくらい）のまま」という考えから決める（実装の式はなぞらない）
test('アンプ2) 胴だけ 6dB 持ち上げた音 → 胴がほぼ +6 で「強い」、ほかの4帯はほぼ 0 で「同じくらい」', () => {
  const t = compareTone(analyzeTake(voiced(), SR), analyzeTake(voiced([0, 0, 6, 0, 0]), SR));
  const d = t.bands.map((x) => x.diffDb);
  assert.equal(t.bands[idx('dou')].verdict, 'more', `胴 ${d[2].toFixed(2)}`);
  assert.ok(Math.abs(d[2] - 6) < 0.4, `胴 ${d[2].toFixed(2)}`);
  t.bands.forEach((x, i) => { if (i !== idx('dou')) { assert.equal(x.verdict, 'same'); assert.ok(Math.abs(x.diffDb) < 0.4, `${x.name} ${x.diffDb.toFixed(2)}`); } });
  assert.equal(t.focus, idx('dou'));
  assert.ok(Math.abs(t.levelDiffDb) < 0.4, `levelDiffDb ${t.levelDiffDb.toFixed(2)}`);
  assert.equal(TONE_WORD[t.bands[2].verdict], '強い');
});

test('アンプ3) アタックだけ −20dB → アタックだけ「弱い」。土台・太さだけ +10dB → その2本だけ「強い」。ほかは「同じくらい」', () => {
  const t = compareTone(analyzeTake(voiced(), SR), analyzeTake(voiced([0, 0, 0, 0, -20]), SR));
  assert.deepEqual(t.bands.map((x) => x.verdict), ['same', 'same', 'same', 'same', 'less'], JSON.stringify(t.bands.map((x) => x.diffDb.toFixed(2))));
  assert.ok(Math.abs(t.bands[4].diffDb + 20) < 0.5 && t.focus === 4);
  assert.equal(TONE_WORD[t.bands[4].verdict], '弱い');
  assert.equal(TONE_KANJI[t.bands[4].verdict], '弱');
  const t2 = compareTone(analyzeTake(voiced(), SR), analyzeTake(voiced([10, 10, 0, 0, 0]), SR));
  assert.deepEqual(t2.bands.map((x) => x.verdict), ['more', 'more', 'same', 'same', 'same'], JSON.stringify(t2.bands.map((x) => x.diffDb.toFixed(2))));
  for (const i of [0, 1]) assert.ok(Math.abs(t2.bands[i].diffDb - 10) < 0.5);
  for (const i of [2, 3, 4]) assert.ok(Math.abs(t2.bands[i].diffDb) < 0.5);
  assert.equal(TONE_KANJI[t2.bands[0].verdict], '強');
});

test('アンプ3b) 3本を +6dB・2本を 0 → 中央値は +6 なので、変えていない2本が「弱い」（多数の帯の動きを全体の音量の差とみなす）', () => {
  const t = compareTone(analyzeTake(voiced(), SR), analyzeTake(voiced([6, 6, 6, 0, 0]), SR));
  assert.deepEqual(t.bands.map((x) => x.verdict), ['same', 'same', 'same', 'less', 'less'], JSON.stringify(t.bands.map((x) => x.diffDb.toFixed(2))));
  assert.ok(Math.abs(t.levelDiffDb - 6) < 0.4, `levelDiffDb ${t.levelDiffDb.toFixed(2)}`);
  for (const i of [3, 4]) assert.ok(Math.abs(t.bands[i].diffDb + 6) < 0.4);
});

test('アンプ4) 境目（±TONE.same）の前後', () => {
  assert.equal(TONE.same, 3);
  const z = { bandDb: [0, 0, 0, 0, 0], loudDb: -20, clipRatio: 0, usedSeconds: 8, lowReliable: true };
  const at = (v, i = 2) => { const bd = [0, 0, 0, 0, 0]; bd[i] = v; return compareTone(z, { ...z, bandDb: bd }); };
  // 1本だけ v 動かすと、中央値は 0 のままなので、その帯の diffDb は v
  assert.equal(at(3).bands[2].diffDb, 3);
  assert.equal(at(3).bands[2].verdict, 'more');              // ちょうど +3 は「強い」
  assert.equal(at(2.99).bands[2].verdict, 'same');           // +2.99 は「同じくらい」
  assert.equal(at(2.99).focus, null);
  assert.equal(at(-3).bands[2].verdict, 'less');             // ちょうど −3 は「弱い」
  assert.equal(at(-2.99).bands[2].verdict, 'same');
  assert.equal(at(-3).focus, 2);
  assert.ok(at(3).bands.every((x, i) => i === 2 || (x.diffDb === 0 && x.verdict === 'same')));
  // 全体の音量の差だけなら、どれだけ大きくても「同じくらい」
  const t = compareTone(z, { ...z, bandDb: [20, 20, 20, 20, 20] });
  assert.equal(t.levelDiffDb, 20);
  assert.ok(t.bands.every((x) => x.verdict === 'same' && x.diffDb === 0));
  // focus は |diffDb| がいちばん大きい帯（弱い方が大きければ弱い方）
  const t2 = compareTone(z, { ...z, bandDb: [-10, 0, 6, 0, 0] });
  assert.equal(t2.focus, 0);
});

test('アンプ5) 注意（ref_*／cur_*）：割れ・小さい音・短い・低い音が拾えていない', () => {
  const ok = { bandDb: [0, 0, 0, 0, 0], loudDb: -20, clipRatio: 0, usedSeconds: 8, lowReliable: true };
  assert.deepEqual(compareTone(ok, ok).notes, []);
  const bad = { ...ok, loudDb: -55, clipRatio: 0.01, usedSeconds: 2, lowReliable: false };
  const n = compareTone(ok, bad).notes;
  assert.equal(n[0], 'cur_quiet');
  assert.deepEqual([...n].sort(), ['cur_clipped', 'cur_low', 'cur_quiet', 'cur_short']);
  const n2 = compareTone(bad, { ...ok, loudDb: -55 }).notes;
  assert.deepEqual(n2.slice(0, 2), ['ref_quiet', 'cur_quiet']);         // 小さい音の注意が先
  assert.ok(n2.includes('ref_clipped') && n2.includes('ref_short') && n2.includes('ref_low'));
  // lowReliable が null（判断できない）なら注意しない
  assert.ok(!compareTone(ok, { ...ok, lowReliable: null }).notes.includes('cur_low'));
  // 記録に残す写し（summarizeTake）でも同じ結果
  const a = analyzeTake(voiced(), SR), b = analyzeTake(voiced([0, 0, 6, 0, 0]), SR);
  const sa = JSON.parse(JSON.stringify(summarizeTake(a))), sb = JSON.parse(JSON.stringify(summarizeTake(b)));
  assert.deepEqual(compareTone(sa, sb), compareTone(a, b));
  assert.equal(sa.spectrum.length, a.spectrum.length);
});

test('アンプ6) shapeOf：いちばん大きい帯が 0、ほかは何dB下か', () => {
  const a = analyzeTake(voiced(), SR), s = shapeOf(a);
  assert.deepEqual(s.map((x) => x.id), BANDS.map((b) => b.id));
  const top = s.findIndex((x) => x.relDb === 0);
  assert.equal(top, 0);                                         // 土台がいちばん大きく作ってある
  assert.ok(s.every((x) => x.relDb <= 0));
  for (let i = 0; i < 5; i++) assert.ok(Math.abs(s[i].relDb - (a.bandDb[i] - a.bandDb[0])) < 1e-9);
  // 20*log10(0.005/0.05) ≈ −20dB
  assert.ok(Math.abs(s[4].relDb - (-20)) < 0.5, `アタック ${s[4].relDb.toFixed(2)}`);
  assert.ok(!('verdict' in s[0]));
  // 録音そのものの受け取り方は、客席の単体と同じ基準
  assert.equal(takeProblem(a, 'solo'), null);
  assert.equal(takeProblem(analyzeTake(noise(4, SR, -70), SR), 'solo'), 'silent');
});
