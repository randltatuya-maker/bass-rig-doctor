// wav.js：録った音を WAV ファイル（16bit・モノラル）にする。純粋な計算だけ（node でも動く）。
// 録音は端末の中だけに残る。ファイルにするのは、使う人がボタンを押したときだけ（送り先・保存先は端末で選ぶ）。

// pcm（Float32Array、±1）→ WAV の中身（Uint8Array）。天井（±1）を越える値は ±1 にそろえる
export function encodeWav(pcm, sampleRate) {
  const n = pcm.length, bytes = 44 + n * 2, buf = new ArrayBuffer(bytes), v = new DataView(buf);
  const str = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  str(0, 'RIFF'); v.setUint32(4, bytes - 8, true); str(8, 'WAVE');
  str(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, sampleRate, true); v.setUint32(28, sampleRate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  str(36, 'data'); v.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) { const x = Math.max(-1, Math.min(1, pcm[i])); v.setInt16(44 + i * 2, Math.round(x * 32767), true); }
  return new Uint8Array(buf);
}

// ファイルの名前。使える字は、どの言葉の文字・数字・空白・「. _ -」だけ（ほかは「_」に。続く「_」は1つに）
export function safeName(s) {
  return String(s || '').normalize('NFC').replace(/[^\p{L}\p{N} ._-]+/gu, '_').replace(/_+/g, '_').replace(/^[ ._]+|[ ._]+$/g, '').slice(0, 40);
}
// 録った日時（記録の createdAt）→ 20261221-2105
export function stampOf(ms) {
  const d = new Date(Number.isFinite(ms) ? ms : Date.now()), p = (x) => String(x).padStart(2, '0');
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}`;
}
// 結果（res）から、ファイルにする録音の一覧 → [{ name, pcm, sampleRate }]。録音が端末にないときは []
//   アンプの前：その結果の録音（いま録った音）1つ。比べる相手は、その記録を開いてファイルにする
//   客席：単体とバンドの2つ
export function exportList(r) {
  if (!r || !r.takes) return [];
  const stamp = stampOf(r.createdAt), ok = (t) => !!(t && t.pcm && t.pcm.length && t.sampleRate);
  if (r.mode === 'amp') {
    const t = r.takes.cur; if (!ok(t)) return [];
    const nm = safeName(r.name);
    return [{ name: `amp_${nm ? nm + '_' : ''}${stamp}.wav`, pcm: t.pcm, sampleRate: t.sampleRate }];
  }
  const { solo, band } = r.takes; if (!ok(solo) || !ok(band)) return [];
  const nm = safeName(r.venue), head = `seat_${nm ? nm + '_' : ''}${stamp}`;
  return [{ name: `${head}_solo.wav`, pcm: solo.pcm, sampleRate: solo.sampleRate }, { name: `${head}_band.wav`, pcm: band.pcm, sampleRate: band.sampleRate }];
}
