// engine.js：マイクの取り込み・録音・再生（ブラウザ専用）。約束は API.md の Engine。
// 計算（スペクトル・帯の大きさ）は analysis.js の関数を使う。
import { analyzeTake, framePower, toPoints, fftSizeFor, BANDS, createClipWatch } from './analysis.js';

const MAX_TAKE_SEC = 120;
const LEVEL_HZ = 12;              // 'level' を流す回数（1秒あたり）
const SPEC_TAU = 1.0;             // 図の平均の時定数（秒）。直近約1秒の音になる
const RMS_WIN = 0.25;             // 'level' の rmsDb を測る長さ（秒）
const CLIP_WIN = 0.5;             // 'clipping' を見る長さ（秒）。割れの基準と割合は analysis.js（CLIP_LEVEL・CLIP_RATIO）
const CLIP_GRACE = 0.3;           // 録り始めてから、割れを数えない長さ（秒）。録るボタンを押した指がスマホを叩く音は、少し遅れて届く
// 録音の頭と尻を落とす長さ（秒）。録るボタン・止めるボタンを押した指の音を、計算と聴く音に混ぜない。
// 落としたあとに TRIM_MIN_KEEP 秒も残らない短い録音は落とさない
const TRIM_HEAD = 0.2, TRIM_TAIL = 0.25, TRIM_MIN_KEEP = 1;
const PLAY_PEAK = 0.89;           // 帯だけ聴くときに補ったあとのピークの上限（約 -1dBFS）
const PLAY_MAX_GAIN_DB = 30;      // 補う量の上限（雑音を持ち上げすぎない）
const LOOP_MIN = 0.5;             // くり返しの範囲の最小（秒）。これより短い範囲はくり返さない
// 8次バターワース（2次を4段）の各段の Q。θ = π(2k-1)/16 のとき Q = 1/(2cosθ)
const BUTTER8_Q = [0.5098, 0.6013, 0.9000, 2.5629];

function err(code, message, cause) {
  const e = new Error(message || code);
  e.code = code;
  if (cause) e.cause = cause;
  return e;
}

function mapGumError(e) {
  const name = e && e.name;
  if (name === 'NotAllowedError' || name === 'PermissionDeniedError' || name === 'SecurityError') return err('denied', 'マイクの使用が許可されませんでした', e);
  if (name === 'NotFoundError' || name === 'DevicesNotFoundError' || name === 'OverconstrainedError') return err('nodevice', 'マイクが見つかりません', e);
  return err('unknown', (e && e.message) || 'マイクを開けませんでした', e);
}

const dbOf = (x) => 20 * Math.log10(Math.max(x, 1e-10));

export function createEngine() {
  let ctx = null, stream = null, track = null, srcNode = null, capNode = null, sink = null;
  let openInfo = null, opening = null;
  let sr = 48000, fftN = 8192;
  // 直近の音（輪の形のバッファ）
  let ring = null, ringPos = 0, ringFilled = 0, totalIn = 0, clipWatch = null;
  // 図の平均（パワー）
  let specAvg = null, frameBuf = null, levelTimer = null, lastTick = 0;
  // 録音
  let rec = null;          // { kind, chunks: Float32Array[], samples }
  let finished = null;     // 自動で止めた録音（stopTake が受け取る）
  let autoStopFlag = false;
  // 再生
  let player = null;       // { src, gain, kind, bandId }
  let playToken = 0;
  let lastPlay = null;     // 確認用：直近の再生の { kind, bandId, gain, peak }（peak は補ったあとのピーク）
  const BAND_KEEP = 2;
  const bandCache = new WeakMap();   // take → Map(bandId → { buffer, gain })
  const handlers = { level: new Set(), play: new Set(), lost: new Set() };
  let lastChunkAt = 0, recStartAt = 0, lostSent = false;   // 録音中に音が届かなくなったことを見つけるため

  function emit(ev, data) {
    for (const cb of handlers[ev] || []) { try { cb(data); } catch (e) { setTimeout(() => { throw e; }); } }
  }

  function ensureCtx() {
    if (!ctx || ctx.state === 'closed') {
      const AC = globalThis.AudioContext || globalThis.webkitAudioContext;
      if (!AC) throw err('unknown', 'この端末では音を扱えません（Web Audio なし）');
      ctx = new AC({ latencyHint: 'interactive' });
    }
    return ctx;
  }

  // 取り込んだ塊を受け取る
  function onChunk(x) {
    if (!ring) return;
    const n = x.length, L = ring.length;
    for (let i = 0; i < n; i++) {
      const v = x[i];
      ring[ringPos] = v;
      ringPos = ringPos + 1 === L ? 0 : ringPos + 1;
    }
    if (clipWatch) clipWatch.push(x);
    totalIn += n;
    lastChunkAt = performance.now();
    ringFilled = Math.min(L, ringFilled + n);
    if (rec) {
      const maxSamples = Math.round((api.MAX_TAKE_SEC || MAX_TAKE_SEC) * sr);
      const room = maxSamples - rec.samples;
      const take = Math.min(room, n);
      if (take > 0) { rec.chunks.push(take === n ? new Float32Array(x) : x.slice(0, take)); rec.samples += take; }
      if (rec.samples >= maxSamples) {
        finished = rec; rec = null; autoStopFlag = true;
        tick(true);
      }
    }
  }

  // 輪のバッファの直近 m サンプルを out へ（古い順）
  function recent(m, out) {
    const L = ring.length; m = Math.min(m, L);
    const o = out || new Float32Array(m);
    let p = (ringPos - m + L) % L;
    for (let i = 0; i < m; i++) { o[i] = ring[p]; p = p + 1 === L ? 0 : p + 1; }
    return o;
  }

  // マイクが止まった（着信、ほかのアプリ、機器が抜けた、音の処理が止められた）ことを1回だけ知らせる
  function lost(reason) {
    if (lostSent || !openInfo) return;
    lostSent = true;
    emit('lost', { reason, recording: !!rec });
  }

  function tick(force) {
    if (!ring) return;
    if (rec && !force) {
      const now0 = performance.now();
      // 録り始めてから2秒たっても、または途中で2秒、音が1つも届かなければ止まったとみなす
      if (now0 - Math.max(lastChunkAt, recStartAt) > 2000) { lost('stalled'); return; }
    }
    const now = performance.now();
    const dt = lastTick ? Math.min(1, (now - lastTick) / 1000) : 1 / LEVEL_HZ;
    lastTick = now;
    // 音量
    const mR = Math.min(ringFilled, Math.round(RMS_WIN * sr)), mP = Math.min(ringFilled, Math.round(CLIP_WIN * sr));
    let sq = 0, peak = 0;
    if (mP > 0) {
      const L = ring.length; let p = (ringPos - mP + L) % L;
      for (let i = 0; i < mP; i++) {
        const v = ring[p]; const a = v < 0 ? -v : v;
        if (a > peak) peak = a;
        if (i >= mP - mR) sq += v * v;
        p = p + 1 === L ? 0 : p + 1;
      }
    }
    const rmsDb = mR > 0 ? 10 * Math.log10(Math.max(sq / mR, 1e-20)) : -200;
    // 図：1回に1枠だけ FFT し、指数平均で直近約1秒にならす
    recent(fftN, frameBuf);
    const p = framePower(frameBuf, 0, fftN);
    const a = 1 - Math.exp(-dt / SPEC_TAU);
    if (!specAvg) specAvg = Float64Array.from(p);
    else for (let k = 0; k < p.length; k++) specAvg[k] += a * (p[k] - specAvg[k]);
    const data = {
      rmsDb,
      peakDb: dbOf(peak),
      clipping: clipWatch ? clipWatch.clipping() : false,
      spectrum: toPoints(specAvg, sr, fftN),
    };
    if (force && autoStopFlag) { data.autoStopped = true; autoStopFlag = false; }
    emit('level', data);
  }

  async function open() {
    if (openInfo) return openInfo;
    if (opening) return opening;
    opening = (async () => {
      if (globalThis.isSecureContext === false) throw err('insecure', 'https で開いていないため、マイクを使えません');
      const md = globalThis.navigator && navigator.mediaDevices;
      if (!md || !md.getUserMedia) throw err(globalThis.isSecureContext ? 'nodevice' : 'insecure', 'この画面ではマイクを使えません');
      // AudioContext は、画面にふれる前は止まったまま（suspended）のことがある（Chrome の自動再生の決まり）。
      // ここでは再開を待たない。待つと、ふれるまで open() が終わらず、録るボタンが効かなくなる。
      // 再開は resume()（画面にふれたとき）と startTake()（録るボタン）で行う。
      ensureCtx();
      if (ctx.state === 'suspended') ctx.resume().catch(() => {});
      try {
        stream = await md.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 }, video: false });
      } catch (e) { throw mapGumError(e); }
      track = stream.getAudioTracks()[0];
      if (!track) { stream.getTracks().forEach((t) => t.stop()); stream = null; throw err('nodevice', 'マイクが見つかりません'); }
      sr = ctx.sampleRate;
      fftN = fftSizeFor(sr);
      ring = new Float32Array(Math.max(fftN, Math.round(Math.max(1, CLIP_WIN) * sr)));
      ringPos = 0; ringFilled = 0; totalIn = 0; clipWatch = createClipWatch(sr, CLIP_WIN);
      frameBuf = new Float32Array(fftN); specAvg = null; lastTick = 0;
      srcNode = ctx.createMediaStreamSource(stream);
      sink = ctx.createGain(); sink.gain.value = 0;      // 音は出さない（処理を回すためだけにつなぐ）
      sink.connect(ctx.destination);
      let worklet = false;
      if (ctx.audioWorklet && typeof AudioWorkletNode !== 'undefined') {
        try {
          await ctx.audioWorklet.addModule(new URL('./capture-worklet.js', import.meta.url));
          capNode = new AudioWorkletNode(ctx, 'brd-capture', { numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1], channelCount: 1, channelCountMode: 'explicit', channelInterpretation: 'speakers' });
          capNode.port.onmessage = (e) => onChunk(e.data);
          worklet = true;
        } catch (e) { capNode = null; }
      }
      if (!worklet) {   // AudioWorklet が使えないとき
        capNode = ctx.createScriptProcessor(2048, 1, 1);
        capNode.onaudioprocess = (e) => onChunk(e.inputBuffer.getChannelData(0));
      }
      srcNode.connect(capNode);
      capNode.connect(sink);
      lostSent = false; lastChunkAt = 0;
      const myTrack = track, myCtx = ctx;
      myTrack.addEventListener('ended', () => { if (track === myTrack) lost('ended'); });
      myTrack.addEventListener('mute', () => { if (track === myTrack && rec) lost('muted'); });
      myCtx.addEventListener('statechange', () => {
        // 録音中に音の処理が止められた（着信など）。少し待っても戻らなければ知らせる
        if (ctx !== myCtx || !rec || myCtx.state === 'running') return;
        setTimeout(() => { if (ctx === myCtx && rec && myCtx.state !== 'running') lost('interrupted'); }, 1000);
      });
      levelTimer = setInterval(() => tick(false), Math.round(1000 / LEVEL_HZ));
      const settings = typeof track.getSettings === 'function' ? track.getSettings() : {};
      openInfo = { sampleRate: sr, label: track.label || '', settings, capture: worklet ? 'worklet' : 'script' };
      return openInfo;
    })();
    try { return await opening; }
    catch (e) { teardownInput(); throw e; }
    finally { opening = null; }
  }

  function teardownInput() {
    if (levelTimer) { clearInterval(levelTimer); levelTimer = null; }
    try { if (capNode && capNode.port) capNode.port.postMessage('stop'); } catch (e) { /* なし */ }
    for (const n of [srcNode, capNode, sink]) { try { n && n.disconnect(); } catch (e) { /* なし */ } }
    if (capNode && capNode.port) capNode.port.onmessage = null;
    if (capNode && 'onaudioprocess' in capNode) capNode.onaudioprocess = null;
    if (stream) stream.getTracks().forEach((t) => t.stop());
    stream = track = srcNode = capNode = sink = null;
    ring = null; specAvg = null; openInfo = null; clipWatch = null;
  }

  function close() {
    stop();
    rec = null; finished = null;
    teardownInput();
    if (ctx) { const c = ctx; ctx = null; c.close().catch(() => {}); }
  }

  // 画面にふれたときに呼ぶ。止まっていた音の処理を動かす。動いていれば true
  async function resume() {
    if (!ctx || ctx.state === 'closed') return false;
    if (ctx.state !== 'running') { try { await ctx.resume(); } catch (e) { /* 次の操作で */ } }
    return !!ctx && ctx.state === 'running';
  }
  function isRunning() { return !!ctx && ctx.state === 'running' && !!openInfo; }

  function on(ev, cb) {
    if (!handlers[ev]) handlers[ev] = new Set();
    handlers[ev].add(cb);
    return () => handlers[ev].delete(cb);
  }

  function startTake(kind) {
    if (!openInfo || !ring) throw err('notopen', 'マイクを開いてから録ってください');
    if (kind !== 'solo' && kind !== 'band') throw err('badkind', '録音の種類は solo か band です');
    if (ctx.state !== 'running') ctx.resume().catch(() => {});   // 録るボタン（利用者の操作）の中で再開する
    finished = null; autoStopFlag = false; lostSent = false;
    if (clipWatch) clipWatch.ignoreUntil(clipWatch.total + Math.round(CLIP_GRACE * sr));   // 押した指の音を、割れの印に数えない
    recStartAt = performance.now();
    rec = { kind, chunks: [], samples: 0 };
  }

  function elapsed() {
    const r = rec || finished;
    return r ? r.samples / sr : 0;
  }

  async function stopTake() {
    const r = rec || finished;
    if (!r) throw err('notrecording', '録音していません');
    const autoStopped = !rec;            // 上限で自動で止めた録音（止めるボタンを押していない）
    rec = null; finished = null;
    let pcm = new Float32Array(r.samples);
    let o = 0;
    for (const c of r.chunks) { pcm.set(c, o); o += c.length; }
    r.chunks = null;
    // 頭と尻を落とす（押した指の音）。自動で止めた録音は、尻に指の音がないので頭だけ。短い録音は落とさない
    const head = Math.round(TRIM_HEAD * sr), tail = autoStopped ? 0 : Math.round(TRIM_TAIL * sr);
    if (pcm.length - head - tail >= Math.round(TRIM_MIN_KEEP * sr)) pcm = pcm.slice(head, pcm.length - tail);
    await new Promise((res) => setTimeout(res, 0));   // 画面を一度描かせてから重い計算へ
    return { kind: r.kind, sampleRate: sr, pcm, analysis: analyzeTake(pcm, sr) };
  }

  // 帯だけの音を作る（BiquadFilter を重ねて OfflineAudioContext で描き出し、ピークと大きさを測る）
  // 控えは、作っている途中のもの（Promise）も入れる（続けて押されても同じ音を作り直さない）。
  // 長い録音では1つが大きいので、録音ごとに直近の BAND_KEEP 個だけ残す
  function renderBand(take, band) {
    let m = bandCache.get(take);
    if (!m) { m = new Map(); bandCache.set(take, m); }
    if (m.has(band.id)) { const hit = m.get(band.id); m.delete(band.id); m.set(band.id, hit); return hit; }
    const p = makeBand(take, band);
    m.set(band.id, p);
    p.catch(() => { if (m.get(band.id) === p) m.delete(band.id); });
    while (m.size > BAND_KEEP) m.delete(m.keys().next().value);
    return p;
  }
  async function makeBand(take, band) {
    const OAC = globalThis.OfflineAudioContext || globalThis.webkitOfflineAudioContext;
    const len = take.pcm.length, rate = take.sampleRate;
    const off = new OAC(1, len, rate);
    const buf = off.createBuffer(1, len, rate);
    buf.copyToChannel(take.pcm, 0);
    const src = off.createBufferSource(); src.buffer = buf;
    let node = src;
    for (const q of BUTTER8_Q) { const f = off.createBiquadFilter(); f.type = 'highpass'; f.frequency.value = band.lo; f.Q.value = q; node.connect(f); node = f; }
    for (const q of BUTTER8_Q) { const f = off.createBiquadFilter(); f.type = 'lowpass'; f.frequency.value = band.hi; f.Q.value = q; node.connect(f); node = f; }
    node.connect(off.destination);
    src.start();
    const out = await off.startRendering();
    const y = out.getChannelData(0);
    let peak = 0, sy = 0, sx = 0;
    for (let i = 0; i < len; i++) { const v = y[i]; const a = v < 0 ? -v : v; if (a > peak) peak = a; sy += v * v; const x = take.pcm[i]; sx += x * x; }
    // 元の録音と同じくらいの大きさへ。ただしピークが PLAY_PEAK を超えない範囲、上限 PLAY_MAX_GAIN_DB
    let g = sy > 0 ? Math.sqrt(sx / sy) : 1;
    g = Math.min(g, Math.pow(10, PLAY_MAX_GAIN_DB / 20));
    if (peak > 0) g = Math.min(g, PLAY_PEAK / peak);
    g = Math.max(g, 1e-3);
    return { buffer: out, gain: g, peak };
  }

  // 再生の位置と範囲：offset（秒）から鳴らす。loop = { start, end }（秒）があれば、その範囲をくり返す。
  // 範囲が LOOP_MIN 秒より短いときは、くり返しなしとして扱う。offset が範囲の外なら start から
  function playSpan(take, opts) {
    const dur = take.pcm.length / take.sampleRate;
    let offset = Number(opts && opts.offset);
    if (!Number.isFinite(offset)) offset = 0;
    offset = Math.max(0, Math.min(dur, offset));
    let loop = null;
    const l = opts && opts.loop;
    if (l && Number.isFinite(+l.start) && Number.isFinite(+l.end)) {
      const s0 = Math.max(0, Math.min(dur, Math.min(+l.start, +l.end))), e0 = Math.max(0, Math.min(dur, Math.max(+l.start, +l.end)));
      if (e0 - s0 >= LOOP_MIN) loop = { start: s0, end: e0 };
    }
    if (loop && (offset < loop.start || offset >= loop.end)) offset = loop.start;
    return { dur, offset, loop };
  }

  async function play(take, opts) {
    const bandId = (opts && opts.bandId) || null;
    if (!take || !take.pcm || !take.pcm.length || !take.sampleRate) throw err('notake', '聴く録音がありません');
    const band = bandId ? BANDS.find((b) => b.id === bandId) : null;
    if (bandId && !band) throw err('badband', '帯の指定が正しくありません: ' + bandId);
    const span = playSpan(take, opts);
    stopSilently();
    const my = ++playToken;
    ensureCtx();          // 記録から開いたときは、ここで初めて作る（操作の直後）
    const resumeP = ctx.state === 'suspended' ? ctx.resume() : null;
    let buffer, gainVal = 1, peakIn = 0;
    if (band) {
      try { const r = await renderBand(take, band); buffer = r.buffer; gainVal = r.gain; peakIn = r.peak; }
      catch (e) { throw err('unknown', '帯だけの音を作れませんでした', e); }
    } else {
      buffer = ctx.createBuffer(1, take.pcm.length, take.sampleRate);
      buffer.copyToChannel(take.pcm, 0);
      for (let i = 0; i < take.pcm.length; i++) { const a = Math.abs(take.pcm[i]); if (a > peakIn) peakIn = a; }
    }
    // 聴き比べ（アンプの前）：2つの録音の音量をそろえて鳴らすため、呼ぶ側が音量を決められる（どちらも省けば今までどおり）。
    // bandGainDb：帯だけのときの補う量（dB）。2つの録音で同じ量にすると、帯の大きさの違いが残る。割れないよう PLAY_PEAK で頭を押さえる
    // gainDb：最後に掛ける量（dB）。0 以下なら下げるだけ。上げるときは割れない所まで
    if (band && Number.isFinite(opts && opts.bandGainDb)) {
      gainVal = Math.pow(10, Math.min(opts.bandGainDb, PLAY_MAX_GAIN_DB) / 20);
      if (peakIn > 0) gainVal = Math.min(gainVal, PLAY_PEAK / peakIn);
    }
    let extraDb = 0;
    if (Number.isFinite(opts && opts.gainDb)) {
      let x = Math.pow(10, opts.gainDb / 20);
      if (x > 1 && peakIn * gainVal * x > PLAY_PEAK) x = Math.max(1, PLAY_PEAK / Math.max(1e-9, peakIn * gainVal));
      gainVal *= x; extraDb = 20 * Math.log10(x);
    }
    if (resumeP) { try { await resumeP; } catch (e) { /* なし */ } }
    if (my !== playToken || !ctx) return;    // 待っている間に止められた・別の再生が始まった
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    if (span.loop) { src.loop = true; src.loopStart = span.loop.start; src.loopEnd = span.loop.end; }
    const gain = ctx.createGain(); gain.gain.value = gainVal;
    src.connect(gain); gain.connect(ctx.destination);
    const p = { src, gain, kind: take.kind || null, bandId, dur: span.dur, offset: span.offset, loop: span.loop, t0: 0, ctx };
    src.onended = () => {
      if (player !== p) return;
      player = null;
      try { gain.disconnect(); } catch (e) { /* なし */ }
      emit('play', { playing: false, kind: null, bandId: null });
    };
    player = p;
    lastPlay = { kind: p.kind, bandId, gain: gainVal, peak: peakIn * gainVal, offset: span.offset, loop: span.loop, gainDb: extraDb };
    p.t0 = ctx.currentTime;
    src.start(0, span.offset);
    emit('play', { playing: true, kind: p.kind, bandId, duration: span.dur, offset: span.offset, loop: span.loop ? { ...span.loop } : null });
  }

  // 帯だけの音の、補う量（倍）と補う前のピーク。play と同じ控えを使う（2つの録音の補う量をそろえるため。続けて play しても作り直さない）
  async function bandInfo(take, bandId) {
    const band = BANDS.find((b) => b.id === bandId);
    if (!take || !take.pcm || !take.pcm.length) throw err('notake', '聴く録音がありません');
    if (!band) throw err('badband', '帯の指定が正しくありません: ' + bandId);
    const r = await renderBand(take, band);
    return { gain: r.gain, peak: r.peak };
  }

  // いま鳴っている位置（秒）。くり返しの折り返しも含める。鳴っていなければ null
  function position() {
    const p = player;
    if (!p || !p.ctx || p.ctx.state === 'closed') return null;
    let t = p.offset + Math.max(0, p.ctx.currentTime - p.t0);
    if (p.loop && t >= p.loop.end) { const L = p.loop.end - p.loop.start; t = p.loop.start + ((t - p.loop.start) % L); }
    return Math.max(0, Math.min(p.dur, t));
  }

  function stopSilently() {
    playToken++;
    const p = player; player = null;
    if (!p) return false;
    p.src.onended = null;
    try { p.src.stop(); } catch (e) { /* なし */ }
    try { p.gain.disconnect(); } catch (e) { /* なし */ }
    return true;
  }

  function stop() {
    if (stopSilently()) emit('play', { playing: false, kind: null, bandId: null });
  }

  // MAX_TAKE_SEC は API.md の約束どおり 120。確認用に書き換えられるよう、録音中はこの値を読む
  const api = { open, close, on, resume, isRunning, startTake, elapsed, stopTake, play, bandInfo, position, stop, MAX_TAKE_SEC,
    get _lastPlay() { return lastPlay; },
    _trim: { head: TRIM_HEAD, tail: TRIM_TAIL, minKeep: TRIM_MIN_KEEP } };   // 確認用：録音の頭と尻を落とす長さ
  return api;
}
