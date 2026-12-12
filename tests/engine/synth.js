// synth.js：テスト用の合成音（決まった乱数で毎回同じ音になる）
export function rng(seed = 1) {
  let s = seed >>> 0;
  return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; };
}

// 正弦波
export function sine(freq, sec, sr, amp = 0.5) {
  const n = Math.round(sec * sr), x = new Float32Array(n);
  for (let i = 0; i < n; i++) x[i] = amp * Math.sin(2 * Math.PI * freq * i / sr);
  return x;
}

// 合成したベース単体：音符を順に弾く。倍音は 1/k、指数で減衰。基音は notes（Hz）
export function bass(sec, sr, { notes = [55, 55, 73.42, 82.41, 61.74, 55], noteSec = 0.5, amp = 0.35, harmonics = 40, minFreq = 0 } = {}) {
  const n = Math.round(sec * sr), x = new Float32Array(n), r = rng(7);
  const per = Math.round(noteSec * sr);
  for (let start = 0, j = 0; start < n; start += per, j++) {
    const f0 = notes[j % notes.length];
    const ph = Array.from({ length: harmonics }, () => r() * 2 * Math.PI);
    const end = Math.min(n, start + per);
    for (let i = start; i < end; i++) {
      const t = (i - start) / sr;
      const left = (end - i) / sr;   // 次の音の前に 10ms で消す（つなぎ目で「ぷつっ」と鳴らさない）
      const env = Math.min(1, t / 0.005) * Math.exp(-t / 0.8) * Math.min(1, left / 0.01);
      let v = 0;
      for (let k = 1; k <= harmonics; k++) {
        const f = f0 * k;
        if (f >= sr / 2 || f < minFreq) continue;
        v += Math.sin(2 * Math.PI * f * t + ph[k - 1]) / k;
      }
      x[i] = amp * env * v * 0.5;
    }
  }
  return x;
}

// 帯の中だけの音：lo〜hi の間に多数の正弦波（帯の外に漏れない）
export function bandTone(lo, hi, sec, sr, rmsAmp, count = 60, seed = 3) {
  const n = Math.round(sec * sr), x = new Float32Array(n), r = rng(seed);
  const fs = [], ps = [];
  for (let k = 0; k < count; k++) { fs.push(lo + (hi - lo) * r()); ps.push(r() * 2 * Math.PI); }
  const a = rmsAmp * Math.sqrt(2 / count);
  for (let k = 0; k < count; k++) {
    const w = 2 * Math.PI * fs[k] / sr;
    for (let i = 0; i < n; i++) x[i] += a * Math.sin(w * i + ps[k]);
  }
  return x;
}

// 白い雑音（dBFS の RMS）
export function noise(sec, sr, rmsDb, seed = 11) {
  const n = Math.round(sec * sr), x = new Float32Array(n), r = rng(seed);
  const a = Math.pow(10, rmsDb / 20) * Math.sqrt(3);
  for (let i = 0; i < n; i++) x[i] = a * (2 * r() - 1);
  return x;
}

export function mix(...xs) {
  const n = Math.max(...xs.map((x) => x.length)), y = new Float32Array(n);
  for (const x of xs) for (let i = 0; i < x.length; i++) y[i] += x[i];
  return y;
}

export function concat(...xs) {
  const y = new Float32Array(xs.reduce((s, x) => s + x.length, 0));
  let o = 0; for (const x of xs) { y.set(x, o); o += x.length; }
  return y;
}

export function rmsOf(x) { let s = 0; for (const v of x) s += v * v; return Math.sqrt(s / x.length); }

// 2次の高域通過（RBJ）を order/2 段重ねる。低い音が拾えないマイクのまね
export function highpass(x, sr, fc, order = 4) {
  let y = Float64Array.from(x);
  const w = 2 * Math.PI * fc / sr, cs = Math.cos(w), al = Math.sin(w) / (2 * Math.SQRT1_2);
  const b0 = (1 + cs) / 2, b1 = -(1 + cs), b2 = (1 + cs) / 2, a0 = 1 + al, a1 = -2 * cs, a2 = 1 - al;
  for (let s = 0; s < order / 2; s++) {
    let x1 = 0, x2 = 0, y1 = 0, y2 = 0;
    for (let i = 0; i < y.length; i++) {
      const xi = y[i], yi = (b0 * xi + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2) / a0;
      x2 = x1; x1 = xi; y2 = y1; y1 = yi; y[i] = yi;
    }
  }
  return Float32Array.from(y);
}

export function peakOf(x) { let m = 0; for (const v of x) m = Math.max(m, Math.abs(v)); return m; }
