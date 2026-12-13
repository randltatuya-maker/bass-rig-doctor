// store.js：端末の中の保存（IndexedDB）。使えないときは投げずにメモリ上で動く。約束は API.md。
const DB_NAME = 'brd-kyakuseki', DB_VER = 1;
let _dbp = null;
const mem = { sessions: new Map(), takes: new Map() };
// メモリ上でも IndexedDB と同じく「写し」を出し入れする（呼び出し側が書き換えても保存した中身が変わらないように）
const clone = (x) => (typeof structuredClone === 'function' ? structuredClone(x) : JSON.parse(JSON.stringify(x)));

function openDb() {
  if (_dbp) return _dbp;
  _dbp = new Promise((resolve) => {
    try {
      if (typeof indexedDB === 'undefined') return resolve(null);
      const req = indexedDB.open(DB_NAME, DB_VER);
      req.onupgradeneeded = () => {
        const d = req.result;
        if (!d.objectStoreNames.contains('sessions')) d.createObjectStore('sessions', { keyPath: 'id' });
        if (!d.objectStoreNames.contains('takes')) d.createObjectStore('takes');
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
      req.onblocked = () => resolve(null);
    } catch (e) { resolve(null); }
  });
  return _dbp;
}

function run(d, store, mode, fn) {
  return new Promise((resolve, reject) => {
    const tx = d.transaction(store, mode), req = fn(tx.objectStore(store));
    tx.oncomplete = () => resolve(req && req.result);
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error);
  });
}

// 記録の種類：'seat'＝客席（mode のない今までの記録も客席）／'amp'＝アンプの前
export function sessionMode(s) { return s && s.mode === 'amp' ? 'amp' : 'seat'; }
const withMode = (s) => (s ? { ...s, mode: sessionMode(s) } : s);
// 保存する前の録音（録りかけ）の置き場。客席とアンプの前で分ける（互いに消し合わない）。アンプの前は録音1本（kind 'solo'）
export const PENDING_IDS = { seat: 'pending', amp: 'pending-amp' };
export function pendingId(mode) { return mode === 'amp' ? PENDING_IDS.amp : PENDING_IDS.seat; }

function newId() {
  return 's' + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
}

export async function saveSession(session) {
  const s = { ...session, mode: sessionMode(session) };
  if (!s.id) s.id = newId();
  if (!s.createdAt) s.createdAt = Date.now();
  const d = await openDb();
  if (d) { try { await run(d, 'sessions', 'readwrite', (os) => os.put(s)); return s.id; } catch (e) { /* メモリへ */ } }
  mem.sessions.set(s.id, clone(s));
  return s.id;
}

export async function listSessions() {
  const d = await openDb();
  let all = [];
  if (d) { try { all = await run(d, 'sessions', 'readonly', (os) => os.getAll()); } catch (e) { all = []; } }
  for (const s of mem.sessions.values()) if (!all.some((x) => x.id === s.id)) all.push(clone(s));
  return all.map(withMode).sort((a, b) => (b.createdAt || 0) - (a.createdAt || 0));
}

export async function getSession(id) {
  if (mem.sessions.has(id)) return withMode(clone(mem.sessions.get(id)));
  const d = await openDb();
  if (!d) return null;
  try { return withMode((await run(d, 'sessions', 'readonly', (os) => os.get(id))) || null); } catch (e) { return null; }
}

export async function deleteSession(id) {
  mem.sessions.delete(id);
  for (const k of ['solo', 'band']) mem.takes.delete(id + ':' + k);
  const d = await openDb();
  if (!d) return;
  try {
    await run(d, 'sessions', 'readwrite', (os) => os.delete(id));
    await run(d, 'takes', 'readwrite', (os) => { os.delete(id + ':solo'); return os.delete(id + ':band'); });
  } catch (e) { /* 消せなくても落とさない */ }
}

export async function saveTakePcm(sessionId, kind, sampleRate, pcm) {
  const i16 = new Int16Array(pcm.length);
  for (let i = 0; i < pcm.length; i++) { const v = Math.max(-1, Math.min(1, pcm[i])); i16[i] = Math.round(v * 32767); }
  const rec = { sampleRate, pcm: i16, savedAt: Date.now() };
  const d = await openDb();
  if (d) { try { await run(d, 'takes', 'readwrite', (os) => os.put(rec, sessionId + ':' + kind)); return; } catch (e) { /* メモリへ */ } }
  mem.takes.set(sessionId + ':' + kind, rec);
}

export async function loadTakePcm(sessionId, kind) {
  let rec = mem.takes.get(sessionId + ':' + kind) || null;
  if (!rec) {
    const d = await openDb();
    if (d) { try { rec = (await run(d, 'takes', 'readonly', (os) => os.get(sessionId + ':' + kind))) || null; } catch (e) { rec = null; } }
  }
  if (!rec) return null;
  const f = new Float32Array(rec.pcm.length);
  for (let i = 0; i < f.length; i++) f[i] = rec.pcm[i] / 32767;
  return { sampleRate: rec.sampleRate, pcm: f, savedAt: rec.savedAt || 0 };
}

// 録音を1つだけ消す（保存する前の「録りかけ」を片づけるときに使う）
export async function deleteTakePcm(sessionId, kind) {
  mem.takes.delete(sessionId + ':' + kind);
  const d = await openDb();
  if (!d) return;
  try { await run(d, 'takes', 'readwrite', (os) => os.delete(sessionId + ':' + kind)); } catch (e) { /* 消せなくても落とさない */ }
}
