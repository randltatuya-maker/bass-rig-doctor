// analysis.js：純粋な計算だけ（DOM も Web Audio も使わない。node でも動く）
// 約束は API.md を参照。区切り・名前・しきい値は「仮」。変えるときはここだけを直す。

export const F_MIN = 25, F_MAX = 5000, N_POINTS = 140;

export const BANDS = [
  { id: 'dodai', name: '土台', lo: 40, hi: 80 },
  { id: 'futosa', name: '太さ', lo: 80, hi: 160 },
  { id: 'dou', name: '胴', lo: 160, hi: 320 },
  { id: 'shin', name: '芯', lo: 320, hi: 800 },
  { id: 'attack', name: 'アタック', lo: 800, hi: 2500 },
];

export const THRESH = { front: 3, mixed: 10 };
export const VERDICT_KANJI = { front: '前', mixed: '混', buried: '埋' };
export const VERDICT_WORD = { front: '前に出ている', mixed: '混ざっている', buried: '埋もれている' };

// 割れ＝波の頭が天井（マイクの通り道で表せるいちばん大きな値。±1）に当たった所。天井の手前で止まった大きな音は割れではない。
// 12/21 まで 0.985 で見ていた。スマホが入る音を持ち上げる機種では、割れていない音でも印が点いた（Android の実機での報告）。
// 0.999 は、端末に Int16（±32767）で残して戻した録音でも天井が 1.0 になることに、丸めの分の余裕を見た値
export const CLIP_LEVEL = 0.999;
// 天井に当たったサンプルがこの割合を超えたら「割れていた」。録音全体の注意も、録音中の印（直近 0.5 秒）も同じ割合で見る
export const CLIP_RATIO = 0.001;
export const isClipSample = (v) => v >= CLIP_LEVEL || v <= -CLIP_LEVEL;
const GATE_DB = 20;        // 大きい枠からこの範囲の枠だけを平均に使う
const EPS = 1e-20;

export function pointFreq(i) {
  return F_MIN * Math.pow(F_MAX / F_MIN, i / (N_POINTS - 1));
}

export function fftSizeFor(sampleRate) {
  let n = 1024;
  while (n < sampleRate / 6) n <<= 1;   // 48k・44.1k とも 8192（約5.4〜5.9Hz刻み）
  return n;
}

const db = (p) => 10 * Math.log10(Math.max(p, EPS));

// その場の基数2 FFT（re, im は Float64Array、長さは2のべき）
function fft(re, im) {
  const n = re.length;
  for (let i = 1, j = 0; i < n; i++) {
    let bit = n >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j) { const tr = re[i]; re[i] = re[j]; re[j] = tr; const ti = im[i]; im[i] = im[j]; im[j] = ti; }
  }
  for (let len = 2; len <= n; len <<= 1) {
    const ang = -2 * Math.PI / len, wr = Math.cos(ang), wi = Math.sin(ang), half = len >> 1;
    for (let i = 0; i < n; i += len) {
      let cr = 1, ci = 0;
      for (let k = 0; k < half; k++) {
        const a = i + k, b = a + half;
        const xr = re[b] * cr - im[b] * ci, xi = re[b] * ci + im[b] * cr;
        re[b] = re[a] - xr; im[b] = im[a] - xi; re[a] += xr; im[a] += xi;
        const nr = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = nr;
      }
    }
  }
}

let _win = null, _winN = 0, _winPow = 0;
function hann(n) {
  if (_winN !== n) {
    _win = new Float64Array(n); _winPow = 0;
    for (let i = 0; i < n; i++) { _win[i] = 0.5 - 0.5 * Math.cos(2 * Math.PI * i / n); _winPow += _win[i] * _win[i]; }
    _winN = n;
  }
  return _win;
}

// 1枠ぶんの片側パワースペクトル（合計がその枠の平均二乗にほぼ等しくなる尺度）
export function framePower(pcm, start, n, out) {
  const w = hann(n), re = new Float64Array(n), im = new Float64Array(n);
  for (let i = 0; i < n; i++) { const x = start + i < pcm.length ? pcm[start + i] : 0; re[i] = x * w[i]; }
  fft(re, im);
  const half = n >> 1, scale = 1 / (n * _winPow);
  const p = out || new Float64Array(half + 1);
  for (let k = 0; k <= half; k++) {
    const v = (re[k] * re[k] + im[k] * im[k]) * scale;
    p[k] = (k === 0 || k === half) ? v : 2 * v;
  }
  return p;
}

function bandPower(p, sampleRate, n, lo, hi) {
  const df = sampleRate / n;
  let s = 0;
  for (let k = Math.max(1, Math.ceil(lo / df)); k < p.length && k * df < hi; k++) s += p[k];
  return s;
}

// 平均パワースペクトル → 図の点（対数の等間隔）へ
export function toPoints(p, sampleRate, n) {
  const df = sampleRate / n, out = new Float32Array(N_POINTS);
  const r = Math.sqrt(Math.pow(F_MAX / F_MIN, 1 / (N_POINTS - 1)));
  for (let i = 0; i < N_POINTS; i++) {
    const f = pointFreq(i), k0 = Math.ceil((f / r) / df), k1 = Math.floor((f * r) / df);
    let v;
    if (k1 >= k0) { let s = 0; for (let k = k0; k <= k1; k++) s += p[Math.min(k, p.length - 1)]; v = s / (k1 - k0 + 1); }
    else {  // 低い所は点の方が細かいので、隣の2つの間を直線でつなぐ
      const x = f / df, ka = Math.min(Math.floor(x), p.length - 2), t = x - ka;
      v = p[ka] * (1 - t) + p[ka + 1] * t;
    }
    out[i] = db(v);
  }
  return out;
}

export function analyzeTake(pcm, sampleRate) {
  const n = fftSizeFor(sampleRate), hop = n >> 1, len = pcm.length;
  let peak = 0, sq = 0, clipped = 0;
  for (let i = 0; i < len; i++) { const a = Math.abs(pcm[i]); if (a > peak) peak = a; sq += pcm[i] * pcm[i]; if (a >= CLIP_LEVEL) clipped++; }   // isClipSample と同じ
  const starts = [];
  if (len <= n) starts.push(0); else for (let s = 0; s + n <= len; s += hop) starts.push(s);
  // 枠ごとの大きさ
  const rms = starts.map((s) => { let e = 0; const end = Math.min(len, s + n); for (let i = s; i < end; i++) e += pcm[i] * pcm[i]; return Math.sqrt(e / n); });
  const sorted = [...rms].sort((a, b) => b - a);
  const top = sorted.slice(0, Math.max(1, Math.ceil(sorted.length / 4)));
  const ref = top[Math.floor(top.length / 2)];
  const gate = ref * Math.pow(10, -GATE_DB / 20);
  const half = n >> 1, acc = new Float64Array(half + 1), tmp = new Float64Array(half + 1);
  let used = 0, quiet = 0, quietLow = 0;
  for (let j = 0; j < starts.length; j++) {
    const isUsed = rms[j] >= gate && rms[j] > 0;
    if (!isUsed && quiet >= 60) continue;      // 静かな枠は60枠ぶんあれば足りる
    framePower(pcm, starts[j], n, tmp);
    if (isUsed) { for (let k = 0; k <= half; k++) acc[k] += tmp[k]; used++; }
    else { quietLow += bandPower(tmp, sampleRate, n, BANDS[0].lo, BANDS[0].hi); quiet++; }
  }
  if (used > 0) for (let k = 0; k <= half; k++) acc[k] /= used;
  // 弾いている枠だけの大きさ（弾いていない時間を除いた音量）
  let usedSq = 0;
  for (let j = 0; j < starts.length; j++) if (rms[j] >= gate && rms[j] > 0) usedSq += rms[j] * rms[j];
  const loudDb = used > 0 ? 10 * Math.log10(Math.max(usedSq / used, EPS)) : -200;
  const bandDb = BANDS.map((b) => db(bandPower(acc, sampleRate, n, b.lo, b.hi)));
  let lowReliable = null;
  if (used > 0 && quiet * hop / sampleRate >= 0.3) {
    const d = bandDb[0] - db(quietLow / quiet);
    lowReliable = d >= 10 ? true : (d < 6 ? false : null);
  }
  return {
    duration: len / sampleRate,
    usedSeconds: used === 0 ? 0 : Math.min(len / sampleRate, (used * hop + (n - hop)) / sampleRate),
    rmsDb: 10 * Math.log10(Math.max(sq / Math.max(1, len), EPS)),
    loudDb,
    peakDb: 20 * Math.log10(Math.max(peak, 1e-10)),
    clipRatio: len ? clipped / len : 0,
    spectrum: toPoints(acc, sampleRate, n),
    bandDb,
    lowReliable,
  };
}

// 録音の中で、天井に当たったサンプルの割合（analyzeTake の clipRatio と同じ数え方）。記録を開いたとき、端末にある録音から測り直すのに使う
export function clipRatioOf(pcm) {
  if (!pcm || !pcm.length) return 0;
  let n = 0;
  for (let i = 0; i < pcm.length; i++) if (isClipSample(pcm[i])) n++;
  return n / pcm.length;
}

// 録音中の割れの見張り（engine.js が使う）。直近 winSec 秒に受け取った音のうち、天井に当たったサンプルを数える。
//   push(chunk)：届いた音の塊を渡す（届いた順に）。total：これまでに受け取ったサンプルの数
//   ignoreUntil(at)：受け取ったサンプルの数が at になるまでの所は数えない（録るボタンを押した指がスマホを叩く音のため）。それまでの数は捨てる
//   clipping()：直近 winSec 秒の中で、天井に当たったサンプルが CLIP_RATIO を超えたか
export function createClipWatch(sampleRate, winSec = 0.5) {
  const win = Math.max(1, Math.round(winSec * sampleRate));
  let total = 0, from = -Infinity, hits = [];      // hits：[{ at：その塊を受け取り終えた位置, n：数 }]
  const w = {
    push(x) {
      let n = 0;
      for (let i = 0; i < x.length; i++) if (total + i >= from && isClipSample(x[i])) n++;
      total += x.length;
      if (n) hits.push({ at: total, n });
    },
    get total() { return total; },
    ignoreUntil(at) { from = at; hits = []; },
    count() {
      while (hits.length && hits[0].at <= total - win) hits.shift();
      let s = 0; for (const h of hits) s += h.n;
      return s;
    },
    clipping() { return w.count() > CLIP_RATIO * win; },
  };
  return w;
}

// 音量の言葉の境目（dBFS）。画面の音量計と、録音を受け取るかどうかの両方で使う。どれも仮の値で、実機で決め直す
//  floor＝音量計のいちばん下／quiet＝これより小さいと「小さい」。「大きすぎる」は割れ（clipping）のときだけ（12/22。ピーク −1dBFS では出さない）
export const LEVELS = { floor: -60, quiet: -45 };
// 録音そのものが比べる材料にならないとき（判定を出さずに録り直してもらう）
// 'silent'＝演奏が録れていない（マイクが切れている・ふさがっている・別のアプリに取られた、または鳴っていない）
//           内蔵マイクは静かな部屋でも小さな雑音を拾うので、「まったくの 0」ではなく音量で見る。
//           弾いている枠の音量が、音量計の「小さい」の境目よりさらに 5dB 小さければ、演奏は入っていないとみなす
// 'short' ＝弾いている時間が短すぎる（1〜2音しか入らず、帯の比べ方が偶然に左右される）
export const MIN_USED_SEC = { solo: 1.5, band: 3 };
export const SILENT_LOUD_DB = LEVELS.quiet - 5;      // これより小さいと、演奏が入っているか分からない（'quiet'）
export const DEAD_LOUD_DB = LEVELS.floor;            // これより小さいと、音が入っていない（'silent'）
// 'silent'＝音が入っていない／'quiet'＝とても小さく、演奏が入っているか分からない（使う人が「このまま使う」を選べる）／'short'＝短すぎる
export function takeProblem(a, kind) {
  if (!a || !(a.usedSeconds > 0) || !(a.loudDb > DEAD_LOUD_DB)) return 'silent';
  if (a.usedSeconds < (MIN_USED_SEC[kind] || MIN_USED_SEC.solo)) return 'short';
  if (!(a.loudDb > SILENT_LOUD_DB)) return 'quiet';
  return null;
}
// 判定からいちばん悪い帯を求める（埋もれている帯のうち、差が最大のもの。なければ null）
export function worstOf(bands) {
  let worst = null;
  bands.forEach((b, i) => { if (b.verdict === 'buried' && (worst === null || b.gapDb > bands[worst].gapDb)) worst = i; });
  return worst;
}

export function verdictOf(gapDb) {
  return gapDb <= THRESH.front ? 'front' : (gapDb <= THRESH.mixed ? 'mixed' : 'buried');
}

export function compareTakes(solo, band) {
  const bands = BANDS.map((b, i) => {
    const gapDb = band.bandDb[i] - solo.bandDb[i];
    return { id: b.id, name: b.name, lo: b.lo, hi: b.hi, gapDb, verdict: verdictOf(gapDb), share: Math.pow(10, -Math.max(gapDb, 0) / 20) };
  });
  const worst = worstOf(bands);
  const notes = [];
  // とても小さい音のまま使ったとき（判定は不確か）。いちばん先に出す
  if (!(solo.loudDb > SILENT_LOUD_DB)) notes.push('solo_quiet');
  if (!(band.loudDb > SILENT_LOUD_DB)) notes.push('band_quiet');
  if (solo.clipRatio > CLIP_RATIO) notes.push('solo_clipped');
  if (band.clipRatio > CLIP_RATIO) notes.push('band_clipped');
  if (solo.lowReliable === false) notes.push('low_unreliable');
  if (solo.usedSeconds < 3) notes.push('solo_short');
  if (band.usedSeconds < 5) notes.push('band_short');
  return { bands, worst, notes };
}

// ---- アンプの前で確かめる（同じスマホ・同じ距離で録った2つの録音を比べる） ----
// 境目（dB）。全体の音量をそろえたうえでの帯ごとの差が、これ以上なら「強い」、−これ以下なら「弱い」、その間は「同じくらい」。
// 仮の値（THRESH と同じく、実機で録った音で決め直す）。変えるときはここだけを直す
export const TONE = { same: 3 };
export const TONE_WORD = { more: '強い', same: '同じくらい', less: '弱い' };
export const TONE_KANJI = { more: '強', same: '同', less: '弱' };
// 小さい音・短い・割れ・低い音が拾えていない、の目安（客席チェックの compareTakes と同じ考え方）。短いの目安は単体と同じ 3 秒
const TONE_SHORT_SEC = 3;

export function toneVerdict(diffDb) {
  return diffDb >= TONE.same ? 'more' : (diffDb <= -TONE.same ? 'less' : 'same');
}

// 1つの録音についての注意。prefix は 'ref'（比べる相手）か 'cur'（いま録った音）
export function takeNotes(a, prefix) {
  const out = [];
  if (!a) return out;
  if (!(a.loudDb > SILENT_LOUD_DB)) out.push(prefix + '_quiet');
  if (a.clipRatio > CLIP_RATIO) out.push(prefix + '_clipped');
  if (a.lowReliable === false) out.push(prefix + '_low');
  if (a.usedSeconds < TONE_SHORT_SEC) out.push(prefix + '_short');
  return out;
}

// 記録に残す・比べる相手の写しに入れる分だけを取り出す（図の点は普通の配列にする）
export function summarizeTake(a) {
  return {
    bandDb: Array.from(a.bandDb), spectrum: Array.from(a.spectrum || []),
    loudDb: a.loudDb, rmsDb: a.rmsDb, peakDb: a.peakDb, clipRatio: a.clipRatio,
    usedSeconds: a.usedSeconds, duration: a.duration, lowReliable: a.lowReliable === undefined ? null : a.lowReliable,
  };
}

// 2つの録音の違い。ref＝比べる相手、cur＝いま録った音（どちらも analyzeTake の結果か summarizeTake の写し）
// raw_i = cur.bandDb[i] − ref.bandDb[i]、levelDiffDb = raw の中央値（全体の音量の差）、diffDb_i = raw_i − levelDiffDb（形の違い）
// 平均ではなく中央値にする：1〜2本の帯だけが違うとき、平均だと変わっていない帯にまで逆向きの差が付くため（変わっていない帯は 0 のまま）
export function median(xs) {
  const a = [...xs].sort((x, y) => x - y), n = a.length;
  return n % 2 ? a[(n - 1) / 2] : (a[n / 2 - 1] + a[n / 2]) / 2;
}
export function compareTone(ref, cur) {
  const raw = BANDS.map((b, i) => cur.bandDb[i] - ref.bandDb[i]);
  const levelDiffDb = median(raw);
  const bands = BANDS.map((b, i) => {
    const diffDb = raw[i] - levelDiffDb;
    return { id: b.id, name: b.name, lo: b.lo, hi: b.hi, diffDb, verdict: toneVerdict(diffDb) };
  });
  const notes = [...takeNotes(ref, 'ref'), ...takeNotes(cur, 'cur')];
  // とても小さい音のまま使ったときは、いちばん先に出す
  notes.sort((a, b) => (/_quiet$/.test(b) ? 1 : 0) - (/_quiet$/.test(a) ? 1 : 0));
  return { bands, levelDiffDb, focus: toneFocus(bands), notes };
}
// |diffDb| が最大で、かつ 'same' でない帯の番号。なければ null
export function toneFocus(bands) {
  let f = null;
  bands.forEach((b, i) => { if (b.verdict !== 'same' && (f === null || Math.abs(b.diffDb) > Math.abs(bands[f].diffDb))) f = i; });
  return f;
}

// 比べる相手がないとき：その録音の中でいちばん大きい帯を 0 として、各帯が何dB下か（判定の言葉は付けない）
export function shapeOf(a) {
  const top = Math.max(...a.bandDb);
  return BANDS.map((b, i) => ({ id: b.id, name: b.name, lo: b.lo, hi: b.hi, relDb: a.bandDb[i] - top }));
}
