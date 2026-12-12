// analysis.test.js：合成した音で帯の判定が期待どおりかを確かめる
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { analyzeTake, compareTakes, BANDS, N_POINTS, pointFreq } from '../../js/analysis.js';
import { sine, bass, bandTone, noise, mix, concat, rmsOf, highpass, peakOf } from './synth.js';

const idx = (id) => BANDS.findIndex((b) => b.id === id);
const argmax = (a) => { let m = 0; for (let i = 1; i < a.length; i++) if (a[i] > a[m]) m = i; return m; };

// ベース単体とバンド（単体＋160–320Hz の音）を作る
function scenario(sr) {
  const floor = noise(8, sr, -70, 5);
  const solo = mix(bass(8, sr, { amp: 0.2 }), floor);
  const doubleBand = bandTone(170, 310, 8, sr, rmsOf(solo) * 2, 60, 9);  // 単体全体より約6dB大きい胴の音
  const band = mix(bass(8, sr, { amp: 0.2 }), doubleBand, noise(8, sr, -70, 6));
  assert.ok(peakOf(band) < 0.985, `合成した「バンド」が割れている（ピーク ${peakOf(band).toFixed(3)}）`);
  return { solo: analyzeTake(solo, sr), band: analyzeTake(band, sr) };
}

test('1) 正弦波 110Hz → 帯「太さ」が最大、図の山も 110Hz 付近', () => {
  const a = analyzeTake(sine(110, 4, 48000, 0.5), 48000);
  assert.equal(argmax(a.bandDb), idx('futosa'));
  assert.equal(a.spectrum.length, N_POINTS);
  const f = pointFreq(argmax(a.spectrum));
  assert.ok(f > 100 && f < 121, `山の位置 ${f.toFixed(1)}Hz`);
  // 帯のパワーの合計 ≒ 正弦波の平均二乗（0.125 → -9.03dB）
  assert.ok(Math.abs(a.bandDb[idx('futosa')] - (-9.03)) < 0.5, `太さ ${a.bandDb[idx('futosa')].toFixed(2)}dB`);
  assert.ok(Math.abs(a.rmsDb - (-9.03)) < 0.1);
  assert.ok(Math.abs(a.peakDb - (-6.02)) < 0.1);
});

test('2) 単体と「バンド」（＋160–320Hz）→ 胴が buried、土台・太さが front', () => {
  const { solo, band } = scenario(48000);
  const c = compareTakes(solo, band);
  const v = Object.fromEntries(c.bands.map((b) => [b.id, b.verdict]));
  assert.equal(v.dou, 'buried', `胴の差 ${c.bands[idx('dou')].gapDb.toFixed(2)}dB`);
  assert.equal(v.dodai, 'front', `土台の差 ${c.bands[idx('dodai')].gapDb.toFixed(2)}dB`);
  assert.equal(v.futosa, 'front', `太さの差 ${c.bands[idx('futosa')].gapDb.toFixed(2)}dB`);
  assert.equal(c.worst, idx('dou'));
  // share は振幅比（0..1）、front の帯ではほぼ1
  assert.ok(c.bands[idx('dodai')].share > 0.7 && c.bands[idx('dou')].share < 0.32);
  assert.deepEqual(c.notes, []);
});

test('3) 単体の前半を無音にしても bandDb が ±1dB 以内（弾いていない時間を除けている）', () => {
  const sr = 48000;
  const full = mix(bass(8, sr), noise(8, sr, -70, 5));
  const half = concat(noise(8, sr, -70, 21), mix(bass(8, sr), noise(8, sr, -70, 5)));
  const a = analyzeTake(full, sr), b = analyzeTake(half, sr);
  for (let i = 0; i < BANDS.length; i++) {
    assert.ok(Math.abs(a.bandDb[i] - b.bandDb[i]) <= 1, `${BANDS[i].name}: ${a.bandDb[i].toFixed(2)} / ${b.bandDb[i].toFixed(2)}`);
  }
  assert.ok(Math.abs(b.duration - 16) < 0.01);
  assert.ok(b.usedSeconds > 7 && b.usedSeconds < 9.5, `使った秒数 ${b.usedSeconds.toFixed(2)}`);
  // まったくの無音（0）でも同じ
  const zero = analyzeTake(concat(new Float32Array(8 * sr), bass(8, sr)), sr);
  const ref = analyzeTake(bass(8, sr), sr);
  for (let i = 0; i < BANDS.length; i++) assert.ok(Math.abs(zero.bandDb[i] - ref.bandDb[i]) <= 1);
});

test('4) 割れの検出：clipRatio と notes', () => {
  const sr = 48000;
  const clean = mix(bass(6, sr), noise(6, sr, -70));
  const hot = clean.map((v) => Math.max(-1, Math.min(1, v * 8)));
  const a = analyzeTake(clean, sr), b = analyzeTake(hot, sr);
  assert.equal(a.clipRatio, 0);
  assert.ok(b.clipRatio > 0.001, `clipRatio ${b.clipRatio}`);
  assert.ok(b.peakDb > -0.2);
  const band = analyzeTake(mix(bass(6, sr), bandTone(170, 310, 6, sr, 0.1)), sr);
  assert.ok(!compareTakes(a, band).notes.includes('solo_clipped'));
  assert.ok(compareTakes(b, band).notes.includes('solo_clipped'));
  const bandHot = { ...band, clipRatio: b.clipRatio };
  assert.ok(compareTakes(a, analyzeTake(hot, sr)).notes.includes('band_clipped'));
  assert.ok(compareTakes(a, bandHot).notes.includes('band_clipped'));
});

test('5) lowReliable：true / false / null', () => {
  const sr = 48000;
  // 低い音がよく拾えている：静かな部分（雑音 -70dB）＋ 55Hz を含むベース
  const good = analyzeTake(concat(noise(2, sr, -70, 1), mix(bass(6, sr), noise(6, sr, -70, 2))), sr);
  assert.equal(good.lowReliable, true);
  // 低い音が拾えていない：150Hz より下を強く切るマイク＋会場の低いうなり（40–80Hz、ずっと鳴っている）
  // → 弾いている間の 40–80Hz が、弾いていない間とほとんど変わらない
  const rumble = (sec, seed) => mix(bandTone(42, 78, sec, sr, 0.003, 20, seed), noise(sec, sr, -60, seed + 1));
  const lowcut = analyzeTake(concat(rumble(2, 30), mix(highpass(bass(6, sr), sr, 150, 8), rumble(6, 40))), sr);
  assert.equal(lowcut.lowReliable, false);
  const c = compareTakes(lowcut, good);
  assert.ok(c.notes.includes('low_unreliable'));
  // 静かな時間がない（ずっと弾いている）→ 判断できない
  const cont = analyzeTake(sine(55, 6, sr, 0.3), sr);
  assert.equal(cont.lowReliable, null);
  assert.ok(!compareTakes(cont, good).notes.includes('low_unreliable'));
});

test('6) 短い録音の注意（solo_short / band_short）', () => {
  const sr = 48000;
  const s = analyzeTake(bass(2, sr), sr), b = analyzeTake(bass(4, sr), sr);
  const c = compareTakes(s, b);
  assert.ok(c.notes.includes('solo_short') && c.notes.includes('band_short'));
  const c2 = compareTakes(analyzeTake(bass(4, sr), sr), analyzeTake(bass(6, sr), sr));
  assert.ok(!c2.notes.includes('solo_short') && !c2.notes.includes('band_short'));
});

test('8) サンプルレート 44100 でも同じ判定', () => {
  const a = scenario(48000), b = scenario(44100);
  const ca = compareTakes(a.solo, a.band), cb = compareTakes(b.solo, b.band);
  assert.deepEqual(cb.bands.map((x) => x.verdict), ca.bands.map((x) => x.verdict));
  assert.equal(cb.worst, ca.worst);
  for (let i = 0; i < BANDS.length; i++) {
    assert.ok(Math.abs(a.solo.bandDb[i] - b.solo.bandDb[i]) < 1, `${BANDS[i].name} ${a.solo.bandDb[i].toFixed(2)} / ${b.solo.bandDb[i].toFixed(2)}`);
  }
  const s = analyzeTake(sine(110, 4, 44100, 0.5), 44100);
  assert.equal(argmax(s.bandDb), idx('futosa'));
});

test('無音・極端に短い入力でも落ちない', () => {
  const a = analyzeTake(new Float32Array(48000), 48000);
  assert.equal(a.usedSeconds, 0);
  assert.equal(a.lowReliable, null);
  assert.ok(a.bandDb.every(Number.isFinite));
  const b = analyzeTake(sine(110, 0.05, 48000), 48000);
  assert.ok(b.bandDb.every(Number.isFinite) && b.spectrum.every(Number.isFinite));
});

test('9) 比べる材料にならない録音：無音は silent、短すぎは short、ふつうは null', async () => {
  const { takeProblem, MIN_USED_SEC, SILENT_LOUD_DB } = await import('../../js/analysis.js');
  const sr = 48000;
  assert.equal(takeProblem(analyzeTake(new Float32Array(sr * 4), sr), 'solo'), 'silent');             // まったくの無音
  assert.equal(takeProblem(analyzeTake(noise(4, sr, -95), sr), 'band'), 'silent');    // ごく小さい雑音だけ（約 -95dB）
  assert.equal(takeProblem(analyzeTake(new Float32Array(0), sr), 'solo'), 'silent');                   // 0秒
  assert.equal(takeProblem(analyzeTake(mix(bass(0.3, sr, { amp: 0.3 })), sr), 'solo'), 'short');
  assert.equal(takeProblem(analyzeTake(mix(bass(2, sr, { amp: 0.3 })), sr), 'band'), 'short');         // バンドは3秒から
  assert.equal(takeProblem(analyzeTake(mix(bass(2, sr, { amp: 0.3 })), sr), 'solo'), null);
  assert.equal(takeProblem(analyzeTake(mix(bass(6, sr, { amp: 0.3 })), sr), 'band'), null);
  assert.ok(MIN_USED_SEC.solo > 0 && MIN_USED_SEC.band >= MIN_USED_SEC.solo);
  // 内蔵マイクの雑音だけ（まったくの 0 ではない無音）も、演奏が録れていないとみなす
  // 約 -70dBFS は「音が入っていない」、約 -55dBFS は「とても小さい」（使う人が選べば使える）。どちらも、そのままでは受け取らない
  for (const [dbfs, want] of [[-70, 'silent'], [-65, 'silent'], [-57, 'quiet'], [-53, 'quiet']]) {
    const a2 = analyzeTake(noise(6, sr, dbfs), sr);
    assert.ok(Math.abs(a2.loudDb - dbfs) < 1.5, `雑音 ${dbfs}dBFS の loudDb=${a2.loudDb.toFixed(1)}`);     // 音量を正しく測れている
    assert.ok(a2.loudDb < SILENT_LOUD_DB, `雑音 ${dbfs}dBFS の loudDb=${a2.loudDb.toFixed(1)}`);
    assert.equal(takeProblem(a2, 'solo'), want);
    assert.equal(takeProblem(a2, 'band'), want);
  }
  // とても小さいまま使った録音どうしを比べると、注意が付く
  const q = analyzeTake(mix(bass(6, sr, { amp: 0.005 })), sr), loud = analyzeTake(mix(bass(6, sr, { amp: 0.3 })), sr);
  assert.equal(takeProblem(q, 'solo'), 'quiet');
  assert.equal(compareTakes(q, loud).notes[0], 'solo_quiet');
  assert.equal(compareTakes(loud, q).notes[0], 'band_quiet');
  assert.ok(!compareTakes(loud, loud).notes.includes('solo_quiet'));
  // 小さめに弾いた音（約 -35dBFS）は受け取る
  assert.equal(takeProblem(analyzeTake(mix(bass(4, sr, { amp: 0.03 })), sr), 'solo'), null);
  // 長い無音のあとに少しだけ弾いた録音は、弾いた時間で数える
  const lateShort = concat(new Float32Array(sr * 8), mix(bass(0.5, sr, { amp: 0.3 })));
  assert.equal(takeProblem(analyzeTake(lateShort, sr), 'solo'), 'short');
});
