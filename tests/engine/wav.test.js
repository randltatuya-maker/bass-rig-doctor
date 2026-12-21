// wav.test.js：録った音をファイルにする（12/22）。WAV の中身・名前・どの録音を入れるか
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { encodeWav, safeName, stampOf, exportList } from '../../js/wav.js';

test('1) WAV の見出しと中身（16bit・モノラル・同じ並び）', () => {
  const pcm = Float32Array.from([0, 0.5, -0.5, 1, -1, 1.3, -2, 0.25]);
  const b = encodeWav(pcm, 48000), v = new DataView(b.buffer);
  const s = (o, n) => String.fromCharCode(...b.subarray(o, o + n));
  assert.equal(s(0, 4), 'RIFF'); assert.equal(s(8, 4), 'WAVE'); assert.equal(s(12, 4), 'fmt '); assert.equal(s(36, 4), 'data');
  assert.equal(v.getUint32(4, true), b.length - 8);
  assert.equal(v.getUint16(20, true), 1, 'PCM'); assert.equal(v.getUint16(22, true), 1, 'モノラル');
  assert.equal(v.getUint32(24, true), 48000); assert.equal(v.getUint32(28, true), 96000); assert.equal(v.getUint16(32, true), 2); assert.equal(v.getUint16(34, true), 16);
  assert.equal(v.getUint32(40, true), pcm.length * 2); assert.equal(b.length, 44 + pcm.length * 2);
  const got = Array.from({ length: pcm.length }, (_, i) => v.getInt16(44 + i * 2, true));
  assert.deepEqual(got, [0, 16384, -16383, 32767, -32767, 32767, -32767, 8192], '天井を越える値は ±1 にそろえる（保存の Int16 と同じ丸め）');
});

test('2) 名前：使える字だけ（どの言葉の文字・数字・空白・. _ -）', () => {
  assert.equal(safeName('スタジオのアンプ（Aスタ）'), 'スタジオのアンプ_Aスタ');
  assert.equal(safeName('a/b\\c:d*?"<>|e'), 'a_b_c_d_e');
  assert.equal(safeName(''), ''); assert.equal(safeName(null), '');
  assert.ok(/^\d{8}-\d{4}$/.test(stampOf(Date.UTC(2026, 11, 21, 12, 5))));
});

test('3) どの録音を入れるか：アンプの前は1つ、客席は2つ。録音がないときは空', () => {
  const t = { pcm: new Float32Array(10), sampleRate: 48000 };
  const amp = exportList({ mode: 'amp', name: 'Aスタ', createdAt: 0, takes: { cur: t, ref: t } });
  assert.equal(amp.length, 1); assert.ok(/^amp_Aスタ_\d{8}-\d{4}\.wav$/.test(amp[0].name), amp[0].name);
  const seat = exportList({ venue: 'HALL', createdAt: 0, takes: { solo: t, band: t } });
  assert.deepEqual(seat.map((f) => f.name.replace(/\d{8}-\d{4}/, 'X')), ['seat_HALL_X_solo.wav', 'seat_HALL_X_band.wav']);
  assert.ok(/^amp_\d{8}-\d{4}\.wav$/.test(exportList({ mode: 'amp', name: '', createdAt: 0, takes: { cur: t } })[0].name), '名前なし');
  assert.equal(exportList({ mode: 'amp', takes: null }).length, 0);
  assert.equal(exportList({ mode: 'amp', takes: { cur: null } }).length, 0);
  assert.equal(exportList({ takes: { solo: t, band: null } }).length, 0, '客席は2つそろっていないと出さない');
  assert.equal(exportList(null).length, 0);
});
