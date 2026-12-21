// mock-engine.js：Engine（API.md）と同じ形の「見本の音」。マイクを使わず、合成した音を返す。
// 使う場面：?mock=1 のとき、getUserMedia が無い／使えない環境、engine.js が読めないとき。
// 確認用の入口（URL の case=）：clip（単体が割れる）／denied／insecure／nodevice（open() が失敗する）／agc（自動の音量調整が切れていない）
import { analyzeTake, BANDS, N_POINTS, isClipSample } from './analysis.js';

export const MOCK_SAMPLE_RATE = 24000;   // 見本は軽くするため 24kHz（帯の上端 2.5kHz より十分高い）
export const MOCK_SOLO_SEC = 12;
export const MOCK_BAND_SEC = 24;
// 見本の音の狙い（単体に対するバンドの差、dB）。判定が 前・前・埋・混・混 になるように選んだ見本の値
const TARGET_GAP = [1, 0.3, 12, 7, 8];

// 決まった乱数（毎回同じ音にする）
function rng(seed) {
  let s = seed >>> 0;
  return () => { s = (s + 0x6D2B79F5) >>> 0; let t = s; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

// ベースの音：開放弦あたりの音を順に弾く（倍音つき、弾くたびに減衰）
const NOTES = [41.2, 41.2, 55, 73.42, 55, 98, 73.42, 30.87, 41.2, 61.74, 55, 82.41];
// shape(f)：周波数ごとの大きさ（倍）。アンプの前の見本で、アンプやつまみの違いの代わりに使う
function bassLine(sec, sr, { rests, shape = null }) {
  const n = Math.round(sec * sr), out = new Float32Array(n), rand = rng(7);
  const noteLen = 0.5, restEvery = 4;   // 4音ごとに休み（単体のとき）
  let t = 0, idx = 0;
  while (t < sec) {
    const isRest = rests && idx % (restEvery + 1) === restEvery;
    const len = isRest ? 0.6 : noteLen;
    if (!isRest) {
      const f0 = NOTES[idx % NOTES.length], i0 = Math.round(t * sr), i1 = Math.min(n, Math.round((t + len) * sr));
      for (let k = 1; k <= 40; k++) {
        const f = f0 * k; if (f > sr / 2 - 200) break;
        const amp = 0.08 / Math.pow(k, 0.85) * (shape ? shape(f) : 1), ph = rand() * 2 * Math.PI, decay = 2 + k * 0.15;
        const w = 2 * Math.PI * f / sr;
        for (let i = i0; i < i1; i++) {
          const tt = (i - i0) / sr;
          const env = Math.min(1, tt / 0.004) * Math.exp(-decay * tt) * (i1 - i < sr * 0.01 ? (i1 - i) / (sr * 0.01) : 1);
          out[i] += amp * env * Math.sin(w * (i - i0) + ph);
        }
      }
      // 弾いた瞬間の雑音（ピックや指が弦に当たる音）。高い方へなだらかに下がる
      let lp = 0; const a = 1 - Math.exp(-2 * Math.PI * 2500 / sr);
      for (let i = i0; i < Math.min(i1, i0 + Math.round(0.05 * sr)); i++) {
        lp += a * ((rand() * 2 - 1) - lp);
        out[i] += 0.05 * lp * Math.exp(-(i - i0) / (0.012 * sr));
      }
    }
    t += len; idx++;
  }
  // ごく小さい場の雑音（静かな所の大きさを測れるように）
  for (let i = 0; i < n; i++) out[i] += (rand() * 2 - 1) * 2e-4;
  return out;
}

// ほかの楽器の代わり：帯ごとに大きさを決めた、たくさんの正弦波の束（雑音に近い）
function bandBed(sec, sr, powers /*帯ごとの平均パワー*/) {
  const n = Math.round(sec * sr), out = new Float32Array(n), rand = rng(99);
  BANDS.forEach((b, bi) => {
    const p = powers[bi]; if (!(p > 0)) return;
    const lo = b.lo * 1.08, hi = b.hi * 0.93, count = 16;
    const amp = Math.sqrt(2 * p / count);
    for (let c = 0; c < count; c++) {
      const f = lo * Math.pow(hi / lo, (c + rand() * 0.8) / count);
      const w = 2 * Math.PI * f / sr, ph = rand() * 2 * Math.PI;
      // 回転で作る（sin を毎回計算しない）
      let re = Math.cos(ph), im = Math.sin(ph); const cr = Math.cos(w), ci = Math.sin(w);
      for (let i = 0; i < n; i++) {
        out[i] += amp * im;
        const nr = re * cr - im * ci; im = re * ci + im * cr; re = nr;
        if ((i & 4095) === 0) { const m = Math.hypot(re, im); re /= m; im /= m; }
      }
    }
  });
  return out;
}

const fromDb = (d) => Math.pow(10, d / 10);
const MOCK_BAND_GAIN = 2;

// 見本の音を作る。→ { sampleRate, solo: Float32Array, band: Float32Array }
export function synthMockAudio(opts = {}) {
  const sr = MOCK_SAMPLE_RATE;
  let solo = bassLine(MOCK_SOLO_SEC, sr, { rests: true });
  if (opts.clip) {   // 単体を大きくしすぎて割る（バンドの見本はこの単体に合わせて作る）
    let peak = 0; for (let i = 0; i < solo.length; i++) peak = Math.max(peak, Math.abs(solo[i]));
    const g = 1.5 / peak;
    solo = solo.map((x) => Math.max(-1, Math.min(1, x * g)));
  }
  const bassInBand = bassLine(MOCK_BAND_SEC, sr, { rests: false });
  // シンバルの代わり：高い所だけの雑音（帯の上端より上）
  const cym = new Float32Array(bassInBand.length), rc = rng(5);
  { let prev = 0, hp = 0; const k = Math.exp(-2 * Math.PI * 4000 / sr);
    for (let i = 0; i < cym.length; i++) { const x = rc() * 2 - 1; hp = k * (hp + x - prev); prev = x; cym[i] = hp * 0.02 * (0.6 + 0.4 * Math.abs(Math.sin(i / sr * Math.PI * 2))); } }
  for (let i = 0; i < cym.length; i++) bassInBand[i] += cym[i];
  const aSolo = analyzeTake(solo, sr), aBass = analyzeTake(bassInBand, sr);
  // バンド全体の帯のパワー ＝ 単体の帯のパワー × 10^(差/10)。足りない分をほかの楽器で埋める
  const powers = BANDS.map((b, i) => {
    const want = fromDb(aSolo.bandDb[i] + TARGET_GAP[i]), have = fromDb(aBass.bandDb[i]);
    return Math.max(0, want - have);
  });
  const bed = bandBed(MOCK_BAND_SEC, sr, powers);
  const band = new Float32Array(bassInBand.length);
  for (let i = 0; i < band.length; i++) band[i] = Math.max(-1, Math.min(1, bassInBand[i] + bed[i]));   // マイクと同じく ±1 で頭打ち
  return { sampleRate: sr, solo, band };
}

// アンプの前の見本の音：録るたびに A → B → C → A …と替わる（見本で「強い」「弱い」「同じくらい」がすべて出るように）。
//  A＝基準のアンプ。B＝胴を持ち上げ、アタックを削ったアンプ（つまみを変えた後の代わり）。C＝A をそのまま 6dB 小さくしたもの（形は同じ）
export const AMP_SHAPES_DB = [[0, 0, 0, 0, 0], [0, 0, 9, 0, -7], [0, 0, 0, 0, 0]];
export const AMP_SCALE = [1, 1, 0.5];
export const MOCK_AMP_SEC = 10;
export function synthAmpAudio(i) {
  const n = ((i % 3) + 3) % 3, g = AMP_SHAPES_DB[n], sr = MOCK_SAMPLE_RATE;
  const shape = (f) => { const bi = BANDS.findIndex((b) => f >= b.lo && f < b.hi); return bi < 0 ? 1 : Math.pow(10, g[bi] / 20); };
  const pcm = bassLine(MOCK_AMP_SEC, sr, { rests: true, shape });
  if (AMP_SCALE[n] !== 1) for (let k = 0; k < pcm.length; k++) pcm[k] *= AMP_SCALE[n];
  return { sampleRate: sr, pcm };
}

// 再生の位置と範囲（engine.js と同じ決まり）。範囲が 0.5 秒より短ければくり返さない。offset が範囲の外なら start から
function playSpan(dur, opts) {
  let offset = Number(opts && opts.offset);
  if (!Number.isFinite(offset)) offset = 0;
  offset = Math.max(0, Math.min(dur, offset));
  let loop = null;
  const l = opts && opts.loop;
  if (l && Number.isFinite(+l.start) && Number.isFinite(+l.end)) {
    const s0 = Math.max(0, Math.min(dur, Math.min(+l.start, +l.end))), e0 = Math.max(0, Math.min(dur, Math.max(+l.start, +l.end)));
    if (e0 - s0 >= 0.5) loop = { start: s0, end: e0 };
  }
  if (loop && (offset < loop.start || offset >= loop.end)) offset = loop.start;
  return { offset, loop };
}

function mockError(code) {
  const msg = { denied: 'マイクの使用が許可されていません', insecure: 'https でないためマイクを使えません', nodevice: 'マイクが見つかりません' }[code] || 'マイクを開けません';
  const e = new Error(msg); e.code = code; return e;
}

export function createEngine(options = {}) {
  const params = new URLSearchParams((typeof location !== 'undefined' && location.search) || '');
  const testCase = options.case || params.get('case') || '';
  const listeners = { level: new Set(), play: new Set() };
  const emit = (ev, data) => { for (const cb of listeners[ev] || []) { try { cb(data); } catch (e) { console.error(e); } } };
  let audio = null;               // 合成した音（初回に作る）
  let opened = false, timer = null, takeKind = null, takeStart = 0, idleKind = 'solo';
  let takeAmp = false, ampN = 0, lastPlay = null;   // アンプの前の見本は、録るたびに替わる（synthAmpAudio）
  let sliceSpectra = null;        // 1秒ずつの図（'level' 用）
  let ctx = null, src = null, playTimer = null, levelTick = 0, playToken = 0, clock = null;

  function stopSilently() {
    let was = !!clock;
    playToken++; clock = null;
    if (src) { const s = src; src = null; try { s.onended = null; s.stop(); } catch (e) { /* 止まっている */ } was = true; }
    if (playTimer) { clearTimeout(playTimer); playTimer = null; was = true; }
    return was;
  }

  function ensureAudio() {
    if (!audio) audio = synthMockAudio({ clip: testCase === 'clip' });
    if (!sliceSpectra) {
      sliceSpectra = {};
      for (const k of ['solo', 'band']) {
        const pcm = audio[k], sr = audio.sampleRate, out = [];
        for (let s = 0; s + sr <= pcm.length && out.length < 8; s += sr) {
          const seg = pcm.subarray(s, s + sr), a = analyzeTake(seg, sr);
          let peak = 0, sq = 0, clip = 0;
          for (let i = 0; i < seg.length; i++) { const v = Math.abs(seg[i]); peak = Math.max(peak, v); sq += seg[i] * seg[i]; if (isClipSample(seg[i])) clip++; }
          out.push({ spectrum: a.spectrum, rmsDb: 10 * Math.log10(Math.max(sq / seg.length, 1e-20)), peakDb: 20 * Math.log10(Math.max(peak, 1e-10)), clipping: clip > 0 });
        }
        sliceSpectra[k] = out;
      }
    }
  }

  function tick() {
    levelTick++;
    const kind = takeKind || idleKind;
    const list = sliceSpectra[kind], s = list[Math.floor(levelTick / 12) % list.length];
    // 少し揺らす（いま聞こえている感じを出すため。値は見本）
    const wob = Math.sin(levelTick * 0.9) * 1.5 + Math.sin(levelTick * 2.3) * 1.0;
    const spectrum = new Float32Array(N_POINTS);
    for (let i = 0; i < N_POINTS; i++) spectrum[i] = s.spectrum[i] + Math.sin(i * 0.7 + levelTick * 0.5) * 0.8;
    const clipping = testCase === 'clip' && takeKind === 'solo';
    emit('level', { rmsDb: s.rmsDb + wob, peakDb: clipping ? 0 : s.peakDb + wob, clipping, spectrum });
    if (takeKind && engine.elapsed() >= engine.MAX_TAKE_SEC) emit('level', { autoStopped: true });
  }

  const engine = {
    MAX_TAKE_SEC: 120,
    isMock: true,
    async open() {
      if (testCase === 'denied' || testCase === 'insecure' || testCase === 'nodevice') throw mockError(testCase);
      ensureAudio();
      opened = true;
      if (!timer) timer = setInterval(tick, 1000 / 12);
      const agc = testCase === 'agc';
      return { sampleRate: audio.sampleRate, label: '見本の音（合成）', settings: { autoGainControl: agc, echoCancellation: false, noiseSuppression: false, channelCount: 1, sampleRate: audio.sampleRate } };
    },
    close() { opened = false; if (timer) { clearInterval(timer); timer = null; } engine.stop(); },
    on(ev, cb) { (listeners[ev] || (listeners[ev] = new Set())).add(cb); return () => listeners[ev].delete(cb); },
    async resume() { return opened; },
    isRunning() { return opened; },
    // opts.amp：アンプの前の録音（engine.js は opts を使わない。見本の音を替えるためだけ）
    startTake(kind, opts) {
      if (!opened) throw new Error('open() の前には録れません');
      takeKind = kind === 'band' ? 'band' : 'solo'; takeStart = performance.now();
      takeAmp = !!(opts && opts.amp);
    },
    elapsed() { return takeKind ? (performance.now() - takeStart) / 1000 : 0; },
    async stopTake() {
      const kind = takeKind || 'solo';
      takeKind = null; idleKind = kind === 'solo' ? 'band' : 'solo';
      ensureAudio();
      await new Promise((r) => setTimeout(r, 0));
      if (takeAmp) {
        takeAmp = false;
        const x = synthAmpAudio(ampN++);
        return { kind: 'solo', sampleRate: x.sampleRate, pcm: x.pcm, analysis: analyzeTake(x.pcm, x.sampleRate) };
      }
      const pcm = audio[kind];
      return { kind, sampleRate: audio.sampleRate, pcm, analysis: analyzeTake(pcm, audio.sampleRate) };
    },
    async play(take, opts = {}) {
      stopSilently();          // 前の再生は知らせずに止める（engine.js と同じ）
      const my = ++playToken;
      const bandId = opts.bandId || null;
      const dur = take && take.pcm ? take.pcm.length / take.sampleRate : 1;
      const span = playSpan(dur, opts);
      const info = { playing: true, kind: take && take.kind || null, bandId, duration: dur, offset: span.offset, loop: span.loop ? { ...span.loop } : null };
      lastPlay = { bandId, gainDb: Number.isFinite(opts.gainDb) ? opts.gainDb : null, bandGainDb: Number.isFinite(opts.bandGainDb) ? opts.bandGainDb : null };
      try {
        const AC = typeof window !== 'undefined' && (window.AudioContext || window.webkitAudioContext);
        if (!AC || !take || !take.pcm) throw new Error('no audio');
        if (!ctx) ctx = new AC();
        if (ctx.state === 'suspended') await ctx.resume().catch(() => {});
        if (my !== playToken) return;          // 待っている間に止められた・別の再生が始まった
        const buf = ctx.createBuffer(1, take.pcm.length, take.sampleRate);
        buf.copyToChannel(take.pcm, 0);
        src = ctx.createBufferSource(); src.buffer = buf;
        if (span.loop) { src.loop = true; src.loopStart = span.loop.start; src.loopEnd = span.loop.end; }
        let node = src;
        if (bandId) {
          const b = BANDS.find((x) => x.id === bandId);
          const hp = ctx.createBiquadFilter(); hp.type = 'highpass'; hp.frequency.value = b.lo; hp.Q.value = 0.707;
          const lp = ctx.createBiquadFilter(); lp.type = 'lowpass'; lp.frequency.value = b.hi; lp.Q.value = 0.707;
          const g = ctx.createGain(); g.gain.value = Number.isFinite(opts.bandGainDb) ? Math.pow(10, opts.bandGainDb / 20) : MOCK_BAND_GAIN;   // 帯だけだと小さいので補う（見本なので固定）
          node.connect(hp); hp.connect(lp); lp.connect(g); node = g;
        }
        if (Number.isFinite(opts.gainDb)) { const g2 = ctx.createGain(); g2.gain.value = Math.pow(10, opts.gainDb / 20); node.connect(g2); node = g2; }
        node.connect(ctx.destination);
        const me = src;
        src.onended = () => { if (src === me) { src = null; clock = null; emit('play', { playing: false, kind: null, bandId: null }); } };
        clock = { dur, offset: span.offset, loop: span.loop, now: () => ctx.currentTime, t0: ctx.currentTime };
        src.start(0, span.offset);
        emit('play', info);
      } catch (e) {
        // 鳴らせない環境では、鳴ったことにして 'play' だけ流す（くり返しのときは止めるまで続ける）
        if (my !== playToken) return;
        const now = () => performance.now() / 1000;
        clock = { dur, offset: span.offset, loop: span.loop, now, t0: now() };
        emit('play', info);
        if (!span.loop) playTimer = setTimeout(() => { playTimer = null; clock = null; emit('play', { playing: false, kind: null, bandId: null }); }, Math.max(0, dur - span.offset) * 1000);
      }
    },
    // 帯だけの音の補う量（見本なので固定）。engine.js と同じ形
    async bandInfo(take, bandId) {
      if (!BANDS.some((b) => b.id === bandId)) throw new Error('帯の指定が正しくありません: ' + bandId);
      return { gain: MOCK_BAND_GAIN, peak: 0 };
    },
    get _lastPlay() { return lastPlay; },
    // いま鳴っている位置（秒）。くり返しの折り返しも含める。鳴っていなければ null
    position() {
      const c = clock; if (!c) return null;
      let t = c.offset + Math.max(0, c.now() - c.t0);
      if (c.loop && t >= c.loop.end) { const L = c.loop.end - c.loop.start; t = c.loop.start + ((t - c.loop.start) % L); }
      return Math.max(0, Math.min(c.dur, t));
    },
    stop() {
      if (stopSilently()) emit('play', { playing: false, kind: null, bandId: null });
    },
  };
  return engine;
}
