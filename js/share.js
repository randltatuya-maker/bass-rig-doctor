// share.js：家へ持ち帰る（録音は載せない）。約束は API.md。
// 形式：先頭1文字が方式（'z'＝deflate-raw で圧縮、'j'＝圧縮なし）、残りが base64url。
const MAX_LEN = 800;   // QR が細かくなりすぎないよう短めに（超えるなら図の点を間引く）

function b64urlEncode(bytes) {
  let s = '';
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}
function b64urlDecode(str) {
  const s = atob(str.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((str.length + 3) % 4));
  const out = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
  return out;
}
async function pipe(bytes, stream) {
  const w = stream.writable.getWriter();
  // 壊れたデータでは write/close も失敗する。ここで受け止めないと「処理されない拒否」がコンソールに出る
  const done = Promise.all([w.write(bytes), w.close()]).catch(() => {});
  const out = new Uint8Array(await new Response(stream.readable).arrayBuffer());
  await done;
  return out;
}

const VERDICT_CODE = { front: 'f', mixed: 'm', buried: 'b' };
const CODE_VERDICT = { f: 'front', m: 'mixed', b: 'buried' };
const r1 = (x) => Math.round(x * 10) / 10;
function thin(arr, step) { const out = []; for (let i = 0; i < arr.length; i += step) out.push(r1(arr[i])); return out; }

function pack(session, step) {
  const c = session.comparison || { bands: [], worst: null, notes: [] };
  return {
    v: 1, n: session.venue || '', d: session.date || '', t: session.createdAt || 0, m: session.mic || 'builtin',
    o: session.memo || '', ss: r1(session.soloSeconds || 0), bs: r1(session.bandSeconds || 0),
    g: c.bands.map((b) => r1(b.gapDb)), w: c.worst, k: c.notes || [],
    // 判定そのものも載せる（gapDb を小数1桁に丸めると、しきい値ちょうど付近で判定が変わるため）
    r: c.bands.map((b) => VERDICT_CODE[b.verdict] || '').join(''),
    x: session.mock ? 1 : 0,     // 見本の音の記録
    st: step, s: thin(session.soloSpectrum || [], step), b: thin(session.bandSpectrum || [], step),
  };
}

export async function encodeSession(session) {
  const enc = new TextEncoder();
  let best = '';
  for (const step of [1, 2, 3, 4, 6]) {
    const bytes = enc.encode(JSON.stringify(pack(session, step)));
    let code;
    if (typeof CompressionStream !== 'undefined') {
      try { code = 'z' + b64urlEncode(await pipe(bytes, new CompressionStream('deflate-raw'))); } catch (e) { code = null; }
    }
    if (!code) code = 'j' + b64urlEncode(bytes);
    best = code;
    if (code.length <= MAX_LEN) break;
  }
  return best;
}

export async function decodeSession(code) {
  try {
    if (typeof code !== 'string' || code.length < 2) return null;
    let bytes = b64urlDecode(code.slice(1));
    if (code[0] === 'z') bytes = await pipe(bytes, new DecompressionStream('deflate-raw'));
    else if (code[0] !== 'j') return null;
    const p = JSON.parse(new TextDecoder().decode(bytes));
    const mod = await import('./analysis.js');
    // 中身を確かめる：帯の数だけ、ふつうの大きさの数が並んでいること（途中で切れた・書き換えられたリンクは開かない）
    if (!p || p.v !== 1 || !Array.isArray(p.g) || p.g.length !== mod.BANDS.length) return null;
    if (!p.g.every((x) => typeof x === 'number' && Number.isFinite(x) && Math.abs(x) <= 120)) return null;
    const okSpec = (a) => a === undefined || (Array.isArray(a) && a.length <= mod.N_POINTS && a.every((x) => typeof x === 'number' && Number.isFinite(x)));
    if (!okSpec(p.s) || !okSpec(p.b)) return null;
    if (p.st !== undefined && !(Number.isInteger(p.st) && p.st >= 1 && p.st <= 12)) return null;
    const expand = (a, step) => {       // 間引いた点を直線でつないで元の点数に戻す
      if (!Array.isArray(a) || !a.length) return [];
      if (step <= 1) return a.map(Number);
      const out = [];
      for (let i = 0; i < mod.N_POINTS; i++) {
        const x = i / step, k = Math.min(Math.floor(x), a.length - 1), k2 = Math.min(k + 1, a.length - 1), t = x - k;
        out.push(a[k] * (1 - t) + a[k2] * t);
      }
      return out;
    };
    const bands = mod.BANDS.map((b, i) => {
      const gapDb = p.g[i];
      // 判定は差から求め直す。載せてある判定（p.r）を使うのは、差を小数1桁に丸めたせいで境目をまたいだかもしれないときだけ
      // （リンクを書き換えて、差と食い違う判定を出させないため）
      const saved = typeof p.r === 'string' ? CODE_VERDICT[p.r[i]] : null;
      // 使えるのは、その境目の両側の判定だけ（3dB の境目なら 前／混、10dB の境目なら 混／埋）
      const near = (edge) => Math.abs(gapDb - edge) <= 0.051;
      const allowed = near(mod.THRESH.front) ? ['front', 'mixed'] : near(mod.THRESH.mixed) ? ['mixed', 'buried'] : [];
      const verdict = saved && allowed.includes(saved) ? saved : mod.verdictOf(gapDb);
      return { id: b.id, name: b.name, lo: b.lo, hi: b.hi, gapDb, verdict, share: Math.pow(10, -Math.max(gapDb, 0) / 20) };
    });
    return {
      id: null, venue: String(p.n || ''), date: String(p.d || ''), createdAt: Number(p.t) || Date.now(),
      mic: p.m === 'external' ? 'external' : 'builtin', memo: String(p.o || ''), mock: p.x === 1,
      soloSeconds: Number(p.ss) || 0, bandSeconds: Number(p.bs) || 0,
      comparison: { bands, worst: mod.worstOf(bands), notes: Array.isArray(p.k) ? p.k.map(String) : [] },
      soloSpectrum: expand(p.s, p.st || 1), bandSpectrum: expand(p.b, p.st || 1),
    };
  } catch (e) { return null; }
}

export function shareUrl(code) {
  return location.origin + location.pathname + '#d=' + code;
}
