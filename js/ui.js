// ui.js：1画面のまま状態が切り替わる画面。約束は API.md の「画面」の節。
// 画面に出す数値は analysis.js の計算結果だけ。帯の名前・区切り・判定の言葉も analysis.js から読む。
import { BANDS, F_MIN, F_MAX, N_POINTS, VERDICT_KANJI, VERDICT_WORD, compareTakes, takeProblem, analyzeTake, LEVELS, MIN_USED_SEC,
  compareTone, shapeOf, summarizeTake, takeNotes, TONE_WORD, TONE_KANJI, clipRatioOf, CLIP_RATIO } from './analysis.js';
import { saveSession, listSessions, getSession, deleteSession, saveTakePcm, loadTakePcm, deleteTakePcm, pendingId, sessionMode } from './store.js';
import { encodeSession, decodeSession, shareUrl } from './share.js';
import qrcode from './vendor/qrcode.mjs';
import * as M from './motion.js';
import { illustSvg, ILLUST_LABEL } from './illust.js';
import { encodeWav, exportList } from './wav.js';

const VIEW_KEY = 'kyakuseki.view', VENUE_KEY = 'kyakuseki.venue', SHARED_KEY = 'kyakuseki.shared';
// アンプの前：どちらに置くか（客席／アンプの前）、比べる相手（記録の id）、録りかけのアンプの名前
const PLACE_KEY = 'kyakuseki.place', AMPREF_KEY = 'kyakuseki.ampRef', AMPNAME_KEY = 'kyakuseki.ampName';
// 保存する前の録音（録りかけ）。読み込み直しや戻る操作で消えないよう、端末の中に一時的に置く。客席とアンプの前で置き場を分ける
const PENDING = pendingId('seat'), PENDING_AMP = pendingId('amp'), PENDING_MAX_MS = 6 * 60 * 60 * 1000;
const PROBLEM_TEXT = {
  silent: '音が入っていませんでした。マイクをふさいでいないか、ほかのアプリがマイクを使っていないか確かめて、もう一度録ってください。',
  quiet: '音がとても小さく、演奏が入っているか分かりませんでした。スマホをステージに近づけるか、少し大きく弾いて、もう一度録ってください。',
  quietAmp: '音がとても小さく、演奏が入っているか分かりませんでした。アンプの音量を少し上げるか、少し大きく弾いて、もう一度録ってください。',
  short: {
    solo: `ベースを弾いている時間が${MIN_USED_SEC.solo}秒より短かったので、使いませんでした。10秒くらい弾いて録ってください。`,
    band: `演奏している時間が${MIN_USED_SEC.band}秒より短かったので、使いませんでした。1コーラスくらい録ってください。`,
  },
};
const C = { ground: '#121110', paper: '#EFE9DC', blue: '#6C86FF', blueDeep: '#1D2552', red: '#FF4A1C', weak: '#A8A297', line: '#3B3935', grid: '#262421' };
const NUMF = "'Big Shoulders','Roboto Condensed','Arial Narrow',sans-serif";
// 図の横の目盛り：開放弦 B E A D G と、その上の高さ
const OPEN_STRINGS = [['B', 30.87], ['E', 41.2], ['A', 55], ['D', 73.42], ['G', 98]];
const HZ_MARKS = [['200', 200], ['500', 500], ['1k', 1000], ['2k', 2000]];
// 図の縦の幅（dB）と、音量の言葉の境目。見た目のための仮の値で、画面には数字として出さない
const GRAPH_RANGE_DB = 60;
// 時間のバー：棒の数（録音ごとに1回だけ計算して控える）、くり返しの最小の長さ（秒。engine と同じ）、なぞったとみなす動き（px）
const SCRUB_BARS = 96, LOOP_MIN = 0.5, DRAG_PX = 8, SCRUB_FLOOR_DB = 48;
const METER_FLOOR_DB = LEVELS.floor, METER_QUIET_DB = LEVELS.quiet;   // 境目は analysis.js にまとめてある。「大きすぎる」は割れ（clipping）のときだけ

const NOTE_TEXT = {
  solo_quiet: '単体の音がとても小さいまま使っています。判定は不確かです',
  band_quiet: 'バンドの音がとても小さいまま使っています。判定は不確かです',
  solo_clipped: '単体の録音が割れていました。スピーカーから離して録り直すと、判定が確かになります',
  band_clipped: 'バンドの録音が割れていました。スピーカーから離して録り直すと、判定が確かになります',
  low_unreliable: '低い音がほとんど拾えていません。土台の判定は当てになりません',
  solo_short: '単体で弾いた時間が短く、判定が不確かです。もう少し長く録ると、判定が確かになります',
  band_short: 'バンドで演奏した時間が短く、判定が不確かです。もう少し長く録ると、判定が確かになります',
  // アンプの前（ref＝比べる相手、cur＝いま録った音）
  ref_quiet: '比べる相手の音がとても小さいまま使っています。判定は不確かです',
  cur_quiet: 'いま録った音がとても小さいまま使っています。判定は不確かです',
  cur_quiet_shape: 'いま録った音がとても小さいまま使っています。形は不確かです',
  ref_clipped: '比べる相手の録音が割れていました。スピーカーから離して録り直すと、確かになります',
  cur_clipped: 'いま録った音が割れていました。スピーカーから少し離して録り直すと、確かになります',
  ref_low: '比べる相手の録音で、低い音がほとんど拾えていません。土台の差は当てになりません',
  cur_low: '低い音がほとんど拾えていません。土台の差は当てになりません',
  ref_short: '比べる相手の録音は弾いた時間が短く、差が不確かです',
  cur_short: '弾いた時間が短く、差が不確かです。もう少し長く録ると、確かになります',
};
const AMP_SAME_TRY = '同じ距離のまま、少し大きく弾いて、<br>もう一度録って比べる。';
const ERROR_TEXT = {
  denied: { lead: 'マイクを使う許可が<br>ありません。', steps: ['アドレス欄の左の印を押す（欄がないときは、スマホの設定でこのアプリのマイクを許可する）', '「マイク」を「許可」にする', 'この画面に戻って「もう一度試す」を押す'] },
  insecure: { lead: 'このページでは<br>マイクを使えません。', steps: ['アドレスの先頭を https:// にして開き直す', 'それでも出るときは、ブラウザーを新しい版にする'] },
  nodevice: { lead: 'マイクが<br>見つかりません。', steps: ['外付けのマイクなら、差し直す', 'ほかのアプリがマイクを使っていたら閉じる', 'この画面に戻って「もう一度試す」を押す'] },
  unknown: { lead: 'マイクを<br>開けませんでした。', steps: ['ページを読み込み直す', 'ほかのアプリがマイクを使っていたら閉じる'] },
};

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const mmss = (sec) => { const s = Math.max(0, Math.round(sec || 0)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
const dbText = (g) => { const r = Math.round(g); return String(Object.is(r, -0) ? 0 : r); };
const hzText = (f) => (f >= 1000 ? (f / 1000).toString() + 'k' : String(f));
const today = () => { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
const shortDate = (iso) => { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || ''); return m ? (+m[2]) + '/' + (+m[3]) : ''; };
const xOf = (f, W) => W * Math.log(f / F_MIN) / Math.log(F_MAX / F_MIN);
const micKind = (label) => (/usb|headset|external|bluetooth|lightning|irig|shure|rode|zoom|line|外部|外付け/i.test(label || '') ? 'external' : 'builtin');
let uid = 0;
// 見出しの行を1行ずつ包む（行ごとに少しずらして出すため）。改行は <br> のまま
const lines = (html) => html.split('<br>').map((l) => `<span class="ln">${l}</span>`).join('<br>');
// 符号つきの dB（＋5、−4、0）。マイナスは全角の幅の「−」
const signedDb = (g) => { const r = Math.round(g); return r > 0 ? '+' + r : (r < 0 ? '−' + Math.abs(r) : '0'); };
const isAmpRes = (r) => !!(r && r.mode === 'amp');
// 差のバー（中央が 0、右が強い・左が弱い。±12dB で端）。見た目のための幅で、画面に数字としては出さない
const DIFF_FULL_DB = 12, SHAPE_RANGE_DB = 30;
const diffScale = (d) => Math.max(-1, Math.min(1, d / DIFF_FULL_DB));
const shapeScale = (rel) => Math.max(0.02, Math.min(1, 1 + rel / SHAPE_RANGE_DB));
// 比べる相手の呼び名（名前がなければ日付）。見本の音の記録には「・見本の音」を付ける（本物の録音と取り違えないように）
const refLabel = (ref) => (ref ? (ref.name || `${shortDate(ref.date)}の記録`) + (ref.mock ? '・見本の音' : '') : '');

// 小さな絵（文字ではない）
const ICON = {
  back: '<svg class="icon" width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><path d="M11.5 3 L5.5 9 L11.5 15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="butt" stroke-linejoin="miter"/></svg>',
  dot: (fill) => `<svg class="icon" width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6" fill="${fill}"/></svg>`,
  play: '<svg class="icon" width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><path d="M4 2 L16 9 L4 16 Z" fill="currentColor"/></svg>',
  stop: (n = 18) => `<svg class="icon" width="${n}" height="${n}" viewBox="0 0 20 20" aria-hidden="true"><rect x="3" y="3" width="14" height="14" fill="currentColor"/></svg>`,
  down: '<svg class="icon" width="20" height="20" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 2 V12 M5.5 7.5 L10 12 L14.5 7.5 M3 14 V17 H17 V14" fill="none" stroke="currentColor" stroke-width="2"/></svg>',
  save: '<svg class="icon" width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><path d="M3 2 H15 V16 L9 12 L3 16 Z" fill="none" stroke="currentColor" stroke-width="2"/></svg>',
  blueSwatch: () => { const id = 'sw' + (++uid); return `<svg class="icon" width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><defs><pattern id="${id}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="${C.blueDeep}"/><rect width="2" height="6" fill="${C.blue}"/></pattern></defs><rect width="16" height="16" fill="url(#${id})"/><rect x="0.75" y="0.75" width="14.5" height="14.5" fill="none" stroke="${C.blue}" stroke-width="1.5"/></svg>`; },
};
// 見当（トンボ）
function marks(W, H) {
  let s = '';
  for (const [x, y] of [[0, 0], [W, 0], [0, H], [W, H]]) s += `<path d="M${x - 7} ${y} H${x + 7} M${x} ${y - 7} V${y + 7}" stroke="${C.paper}" stroke-width="1" fill="none"/><circle cx="${x}" cy="${y}" r="3.5" stroke="${C.paper}" stroke-width="1" fill="none"/>`;
  return s;
}
// 客席の注意のうち、割れの2つだけを差し替える（並びは compareTakes と同じ。知らない注意は後ろにそのまま）
const SEAT_NOTE_ORDER = ['solo_quiet', 'band_quiet', 'solo_clipped', 'band_clipped', 'low_unreliable', 'solo_short', 'band_short'];
function withClipNotes(notes, clip) {
  const has = (k) => (k in clip ? clip[k] : notes.includes(k));
  return [...SEAT_NOTE_ORDER.filter(has), ...notes.filter((k) => !SEAT_NOTE_ORDER.includes(k))];
}
function linePoints(spec, W, top, H) {
  const pts = [];
  for (let i = 0; i < N_POINTS; i++) {
    const x = (i / (N_POINTS - 1)) * W;
    const v = spec && Number.isFinite(spec[i]) ? spec[i] : top - GRAPH_RANGE_DB;
    const y = Math.max(0, Math.min(H, ((top - v) / GRAPH_RANGE_DB) * H));
    pts.push(x.toFixed(1) + ' ' + y.toFixed(1));
  }
  return pts;
}
function topOf(...specs) {
  let m = -Infinity;
  for (const s of specs) if (s) for (let i = 0; i < s.length; i++) if (Number.isFinite(s[i]) && s[i] > m) m = s[i];
  return Number.isFinite(m) ? m + 3 : 0;
}

export function createUI(root, deps) {
  const S = {
    mode: 'boot', view: 'B', engine: null, isMock: false, opening: false, mic: null, agcOn: false,
    solo: null, band: null, recKind: null, clipping: false, wave: [], liveSpec: null, level: null,
    res: null, sel: 0, listenKind: 'band', playing: { playing: false, kind: null, bandId: null },
    venue: '', errorCode: null, items: [], confirmDel: null, share: null, status: '', enter: false, returnTo: null,
    // 動きのための控え：録り直す前の比べた結果（数字とバーを前の値から動かす）／結果の動きを始めるまでの待ち／置く前の画面の合図
    prevComparison: null, enterDelay: 0, cue: null,
    // 聴く：最後に使った鳴らし方（'band'＝選んでいる帯だけ／'all'＝全体）と、いま鳴らしている（準備中を含む）録音
    lastStyle: 'band', nowTake: null,
    // アンプの前：どちらに置くか／いま録った音（保存前）／アンプの名前／比べる相手（記録）とその録音の控え／知らせの1行／残したあとにすること
    place: 'seat', ampTake: null, ampName: '', ampRef: null, refPcm: null, info: '', afterSave: null, prevTone: null,
  };
  try { const p = localStorage.getItem(PLACE_KEY); if (p === 'amp' || p === 'seat') S.place = p; } catch (e) { /* 使えなくても客席のまま */ }
  function savePlace() { try { localStorage.setItem(PLACE_KEY, S.place); } catch (e) { /* 覚えられなくてもよい */ } }
  try { const v = localStorage.getItem(VIEW_KEY); if (v === 'A' || v === 'B') S.view = v; } catch (e) { /* 使えなくても B のまま */ }
  let offLevel = null, offPlay = null, offLost = null, timeTimer = null, ro = null;

  // ---- engine ----
  async function ensureEngine() {
    if (S.engine) return S.engine;
    const got = await deps.getEngine();
    if (got.error) { S.errorCode = got.error; S.isMock = false; setMode('error'); return null; }
    S.engine = got.engine; S.isMock = !!got.isMock;
    offLevel = S.engine.on('level', onLevel);
    offPlay = S.engine.on('play', (p) => {
      const was = S.playing;
      S.playing = p || { playing: false };
      if (!S.playing.playing) {
        // 自分で止めたのではなく、最後まで鳴り終わった：次は頭から
        if (was && was.playing && !selfStop && S.nowTake) scrubOf(S.nowTake).pos = 0;
        if (!S.playWait) S.nowTake = null;
      }
      if (S.mode === 'result') { updateListen(); drawScrubState(); }      // 範囲の1行（くり返し中／くり返す範囲）と線も合わせる
    });
    try { offLost = S.engine.on('lost', onLost); } catch (e) { offLost = null; }
    return S.engine;
  }
  let openP = null;
  async function openMic() {
    const eng = await ensureEngine();
    if (!eng) return false;
    if (S.mic) return true;
    if (openP) return openP;            // 開いている途中なら、その結果を待つ（押したのに何も起きない、を防ぐ）
    S.opening = true;
    openP = (async () => {
      try {
        const info = await eng.open();
        S.mic = { label: info.label || '', kind: micKind(info.label), sampleRate: info.sampleRate };
        const st = info.settings || {};
        S.agcOn = st.autoGainControl === true;
        return true;
      } catch (e) {
        S.errorCode = ERROR_TEXT[e && e.code] ? e.code : 'unknown';
        setMode('error');
        return false;
      } finally { S.opening = false; openP = null; }
    })();
    return openP;
  }
  // マイクを閉じる（結果や記録を見ている間は使わない。マイク使用中の表示と電池のため）
  function releaseMic() {
    if (!S.mic || !S.engine) return;
    try { S.engine.close(); } catch (e) { /* 閉じられなくてよい */ }
    S.mic = null; S.level = null; S.liveSpec = null;
  }
  // 音の処理が止まっているか（画面にふれる前は止まったままのことがある）
  function micWaiting() {
    return !!(S.mic && S.engine && typeof S.engine.isRunning === 'function' && !S.engine.isRunning());
  }
  function onLost() {
    if (S.mode === 'rec') {
      clearInterval(timeTimer); timeTimer = null;
      try { const q = S.engine.stopTake(); if (q && q.catch) q.catch(() => {}); } catch (e) { /* 録音は捨てる */ }
      releaseMic();
      S.clipping = false;
      S.status = '録音の途中でマイクが止まりました（着信やほかのアプリなど）。もう一度録ってください。';
      const ghost = M.snapshot(root);                // 朱の幕は、入ってきた上へ戻る
      if (S.res) { setMode('result'); M.recede(root, ghost); return; }     // 録り直しの途中だったときは、前の結果のまま
      setMode('idle'); M.recede(root, ghost);
      openMic().then((ok) => { if (ok && S.mode === 'idle') render(); });
    } else if (S.mode === 'idle') {
      releaseMic();
      S.status = 'マイクが止まりました。録るボタンを押すと、もう一度開きます。';
      render();
    } else releaseMic();
  }
  async function switchToMock() {
    if (offLevel) offLevel(); if (offPlay) offPlay(); if (offLost) offLost();
    try { S.engine && S.engine.close(); } catch (e) { /* 閉じられなくてよい */ }
    S.engine = null; S.mic = null;
    deps.preferMock();
    if (await ensureEngine()) await loadRef();       // 比べる相手は見本の音の置き場から読み直す
    await startIdle();
  }

  function onLevel(lv) {
    if (!lv) return;
    if (lv.autoStopped) { if (S.mode === 'rec') stopTake(true); return; }
    S.level = lv;
    if (lv.spectrum) S.liveSpec = lv.spectrum;
    if (S.mode === 'idle') { drawLive(); drawMeter(); drawWait(); }
    else if (S.mode === 'rec') {
      S.wave.push(lv.rmsDb); if (S.wave.length > 44) S.wave.shift();
      drawMeter(); drawWave();
      const c = !!lv.clipping;
      if (c !== S.clipping) { S.clipping = c; drawClip(); }
    }
  }

  // ---- 状態の切り替え ----
  // 戻るボタン（Android）でアプリの外へ出て、保存していない結果を失わないようにする。
  // 置く前の画面より奥にいる間は、履歴に印を1つ置く。戻るが押されたら、印が外れたことで分かる。
  let ignorePop = false;
  // 持ち帰りのリンク（#d=…）は、開いたらすぐアドレスから外す（履歴のどこにも残さない。戻る・進むで同じリンクが勝手に開かないように）。
  // 読み込み直しても同じ結果が出るよう、開いているリンクの中身はこのタブの中（sessionStorage）に覚えておき、閉じたら消す
  function stripHash() {
    try { if (location.hash) history.replaceState(history.state, '', location.pathname + location.search); } catch (e) { /* なくてもよい */ }
  }
  function rememberShared(code) {
    try { if (code) sessionStorage.setItem(SHARED_KEY, code); else sessionStorage.removeItem(SHARED_KEY); } catch (e) { /* なくてもよい */ }
  }
  function rememberedShared() { try { return sessionStorage.getItem(SHARED_KEY) || null; } catch (e) { return null; } }
  const isDeep = (m) => !(m === 'idle' || m === 'boot' || m === 'error');
  function hasMark() { try { return !!(history.state && history.state.brd); } catch (e) { return false; } }
  // Chrome は、利用者がふれる前に足された履歴を「戻る」で飛ばすことがある。印は、ふれたあとにだけ置く
  // （読み込み直しで戻した結果や、リンクから開いた結果では、最初にふれたときに置く）
  function touched() { try { const ua = navigator.userActivation; return !ua || ua.hasBeenActive; } catch (e) { return true; } }
  function syncHistory(m) {
    try {
      if (isDeep(m) && !hasMark()) { if (touched()) history.pushState({ brd: 1 }, ''); }
      else if (!isDeep(m) && hasMark()) { ignorePop = true; history.back(); }
    } catch (e) { /* 履歴を使えない画面でも動く */ }
  }
  function setMode(m) {
    S.mode = m;
    if (m !== 'result') S.backWarned = false;
    document.documentElement.classList.toggle('is-rec', m === 'rec');
    if (deps.onRecording) deps.onRecording(m === 'rec');
    if (m !== 'idle' && m !== 'rec') releaseMic();
    if (m !== 'result') { S.playWait = null; engStop(); }   // 聴いたまま別の画面へ行かない
    if (m !== 'idle' && m !== 'result' && m !== 'rec') S.held = null;
    syncHistory(m);
    render();
  }
  function onBack() {
    if (S.mode === 'rec') { syncHistory('rec'); return; }                 // 録音中は、戻るでは抜けない（止めるボタンで止める）
    if (S.mode === 'save' || S.mode === 'share') { act('back'); return; }
    if (S.mode === 'list' || S.mode === 'pick') { act('back'); return; }
    if (S.mode === 'result') {
      const r = S.res;
      if (r && r.live && !r.saved && !S.backWarned) {
        S.backWarned = true; S.status = 'まだ記録に残していません。もう一度戻ると、この結果と録音を捨てて、最初に戻ります。';
        syncHistory('result'); render(); return;
      }
      if (r && r.source === 'list') { S.res = null; act('list').then(() => { S.returnTo = 'idle'; }); return; }
      act('new');       // 録った結果なら録音と録りかけを片づけて最初へ。持ち帰った結果なら、リンクを外して元の画面へ
    }
  }
  if (typeof window !== 'undefined') {
    window.addEventListener('popstate', (e) => {
      if (ignorePop) { ignorePop = false; return; }
      if (e.state && e.state.brd) return;      // 進むで印の所に来ただけ
      // アドレスの #d=… が別のリンクに変わっただけ（戻るではない）。開くのは hashchange に任せる
      if (/^#d=/.test(location.hash || '')) return;
      if (isDeep(S.mode)) onBack();
    });
  }
  // 見ている結果が入れ替わるときは、鳴っている音も準備中の音も止める（前の録音が鳴り続けないように）
  function stopPlayback() {
    S.playWait = null;
    engStop();
  }
  // 再生を止める。鳴っていた位置は、その録音の位置として覚えておく（もう一度押すとそこから）
  let selfStop = false;
  function engStop() {
    if (!S.engine || !S.engine.stop) return;
    if (S.nowTake && S.playing.playing && typeof S.engine.position === 'function') {
      const p = S.engine.position(); if (p !== null && p !== undefined) scrubOf(S.nowTake).pos = p;
    }
    selfStop = true;
    try { S.engine.stop(); } catch (e) { /* 止まっていてよい */ } finally { selfStop = false; }
    S.nowTake = null;
  }
  // 持ち帰った結果や一覧から開いた結果を閉じる。その前に見ていた「保存していない結果」があれば、そこへ戻る
  function closeToBase(status = '') {
    stopPlayback();
    const back = S.stash || (S.res && S.res.live ? S.res : null);
    S.stash = null;
    if (back) {
      S.res = back; S.sel = defaultSelOf(back); S.listenKind = listenDefault(back);
      S.place = isAmpRes(back) ? 'amp' : 'seat'; savePlace();
      S.status = status || (back.saved ? '' : '録った結果に戻りました。まだ記録に残していません。');
      return setMode('result');
    }
    return startIdle(status);
  }
  async function startIdle(status = '') {
    S.res = null; S.status = status;
    if (S.mode !== 'idle') setMode('idle'); else render();
    const ok = await openMic();
    if (ok && S.mode === 'idle') render();
  }
  // kind：'solo'・'band'（客席）／'amp'（アンプの前。録音は1本で、engine には 'solo' として頼む）
  async function startTake(kind) {
    if (!(await openMic())) return;
    engStop();
    S.recKind = kind; S.wave = []; S.clipping = false; S.status = ''; S.held = null; S.info = '';
    try { if (kind === 'amp') S.engine.startTake('solo', { amp: true }); else S.engine.startTake(kind); } catch (e) { console.warn(e); return; }
    // 朱の画面が、上から幕のように降りてくる（前の画面の写しを下に置く）。録音は動きを待たずに始まっている
    const ghost = M.snapshot(root);
    setMode('rec');
    M.reveal(root, ghost);
    clearInterval(timeTimer);
    timeTimer = setInterval(drawTime, 250);
  }
  let stopping = false;
  async function stopTake(auto = false) {
    if (stopping || S.mode !== 'rec') return; stopping = true;
    const wasAmp = S.recKind === 'amp';
    clearInterval(timeTimer); timeTimer = null;
    const btn = root.querySelector('[data-act=stop]');
    if (btn) { btn.disabled = true; const t = btn.querySelector('span'); if (t) M.swapIn(t); if (t) t.textContent = '計算しています'; }   // 長い録音は計算に数秒かかる
    try {
      const take = await S.engine.stopTake();
      if (wasAmp) take.place = 'amp';
      // 朱の幕が入ってきた上へ戻ってから、次の画面の動きを始める（録音中の画面の写しを上に置く）
      const ghost = M.snapshot(root);
      S.enterDelay = ghost ? Math.round(M.ms('recede') * 0.8) : 0;
      const leave = () => M.recede(root, ghost);
      S.clipping = false;
      const bad = takeProblem(take.analysis, take.kind);
      if (bad) {               // 比べる材料にならない録音は受け取らない（判定を出さない）
        S.status = bad === 'short' ? PROBLEM_TEXT.short[take.kind === 'band' ? 'band' : 'solo'] : PROBLEM_TEXT[bad === 'quiet' && wasAmp ? 'quietAmp' : bad];
        S.held = bad === 'quiet' ? take : null;   // とても小さいだけなら、使う人が「このまま使う」を選べる
        S.heldText = S.status;
        setMode(S.res ? 'result' : 'idle');      // 録り直しがだめだったときは、前の結果のまま
        leave(); return;
      }
      await acceptTake(take, auto);
      leave();
    } finally { stopping = false; S.enterDelay = 0; }
  }
  function acceptTake(take, auto) {
    if (take.place === 'amp') return acceptAmpTake(take, auto);
    {
      stopPlayback();
      S.held = null;
      if (take.kind === 'band') S.band = take; else S.solo = take;
      if (take.kind !== 'band' && !S.res) S.band = null;      // 置く前の画面で単体を録り直したら、前のバンドとは組み合わせない
      syncPending(take.kind === 'band' ? 'band' : 'solo');
      const autoText = auto ? '2分たったので、自動で止めました。' : '';
      if (S.solo && S.band) { buildLiveResult(); S.enter = true; S.status = autoText; setMode('result'); }
      else { S.status = autoText; if (take.kind !== 'band') S.cue = 'solo-done'; setMode('idle'); }
    }
  }
  // ---- 録りかけを端末に置く・戻す ----
  // 端末に置いてある録りかけが、いま手元にある録音と同じかどうか（同じでないものは書き直す・消す）
  const pendingHas = { solo: false, band: false };
  function syncPending(changed) {
    if (S.isMock) return;        // 見本の音は置かない
    if (changed === 'solo' && S.band) pendingHas.band = false;     // 単体のあとに、バンドも書き直す
    for (const k of ['solo', 'band']) {
      const t = k === 'solo' ? S.solo : S.band;
      if (!t) { if (pendingHas[k] || changed) { pendingHas[k] = false; deleteTakePcm(PENDING, k).catch(() => {}); } continue; }
      if (pendingHas[k] && k !== changed) continue;
      pendingHas[k] = true;
      saveTakePcm(PENDING, k, t.sampleRate, t.pcm).catch(() => { pendingHas[k] = false; });
    }
    try { localStorage.setItem(VENUE_KEY, S.venue || ''); } catch (e) { /* なくてもよい */ }
  }
  function clearPending() {
    if (S.isMock) return;        // 見本の音で動かしているときは、本物の録りかけに触らない
    pendingHas.solo = pendingHas.band = false;
    deleteTakePcm(PENDING, 'solo').catch(() => {}); deleteTakePcm(PENDING, 'band').catch(() => {});
    try { localStorage.removeItem(VENUE_KEY); } catch (e) { /* なくてもよい */ }
  }
  async function restorePending() {
    if (S.isMock) return false;
    try {
      const fresh = (x) => x && x.pcm && x.pcm.length && Date.now() - (x.savedAt || 0) < PENDING_MAX_MS;
      const toTake = (x, kind) => ({ kind, sampleRate: x.sampleRate, pcm: x.pcm, analysis: analyzeTake(x.pcm, x.sampleRate) });
      const a = await loadTakePcm(PENDING, 'solo');
      if (!fresh(a)) { clearPending(); return false; }       // 単体がない・古いなら、バンドだけ残っていても使わない
      const solo = toTake(a, 'solo');
      const unusable = (t, k) => { const pr = takeProblem(t.analysis, k); return pr === 'silent' || pr === 'short'; };   // とても小さいだけの録音は、使う人が「このまま使う」を選んだもの
      if (unusable(solo, 'solo')) { clearPending(); return false; }
      S.solo = solo; pendingHas.solo = true;
      try { S.venue = localStorage.getItem(VENUE_KEY) || ''; } catch (e) { /* なくてもよい */ }
      const b = await loadTakePcm(PENDING, 'band');
      // バンドは、単体より後に録ったものだけ組み合わせる（別の回の録音と混ぜない）
      if (fresh(b) && (b.savedAt || 0) >= (a.savedAt || 0)) { const band = toTake(b, 'band'); if (!unusable(band, 'band')) { S.band = band; pendingHas.band = true; } }
      if (!S.band) deleteTakePcm(PENDING, 'band').catch(() => {});
      return true;
    } catch (e) { return false; }
  }
  // ---- アンプの前：録りかけ・比べる相手・結果 ----
  function syncPendingAmp() {
    if (S.isMock) return;        // 見本の音は置かない
    const t = S.ampTake;
    if (!t) { deleteTakePcm(PENDING_AMP, 'solo').catch(() => {}); return; }
    saveTakePcm(PENDING_AMP, 'solo', t.sampleRate, t.pcm).catch(() => {});
    try { localStorage.setItem(AMPNAME_KEY, S.ampName || ''); } catch (e) { /* なくてもよい */ }
  }
  function clearPendingAmp() {
    if (S.isMock) return;
    deleteTakePcm(PENDING_AMP, 'solo').catch(() => {});
    try { localStorage.removeItem(AMPNAME_KEY); } catch (e) { /* なくてもよい */ }
  }
  async function restorePendingAmp() {
    if (S.isMock) return false;
    try {
      const a = await loadTakePcm(PENDING_AMP, 'solo');
      if (!(a && a.pcm && a.pcm.length && Date.now() - (a.savedAt || 0) < PENDING_MAX_MS)) { if (a) clearPendingAmp(); return false; }
      const t = { kind: 'solo', place: 'amp', sampleRate: a.sampleRate, pcm: a.pcm, analysis: analyzeTake(a.pcm, a.sampleRate) };
      const pr = takeProblem(t.analysis, 'solo');
      if (pr === 'silent' || pr === 'short') { clearPendingAmp(); return false; }   // とても小さいだけの録音は、使う人が「このまま使う」を選んだもの
      S.ampTake = t;
      try { S.ampName = localStorage.getItem(AMPNAME_KEY) || ''; } catch (e) { /* なくてもよい */ }
      return true;
    } catch (e) { return false; }
  }
  // 比べる相手（アンプの前の記録の id）を端末に覚える。覚え場所は見本の音と本物で分ける（見本の音のときは本物の設定に触らない）
  const refKey = () => (S.isMock ? AMPREF_KEY + '.mock' : AMPREF_KEY);
  // 比べる相手の候補になるか：本物のマイクのときは、見本の音の記録を候補にしない
  const refCandidate = (sess) => !!(sess && sessionMode(sess) === 'amp' && sess.take && (S.isMock || !sess.mock));
  function setRef(sess) {
    S.ampRef = refCandidate(sess) ? sess : null;
    try { if (S.ampRef) localStorage.setItem(refKey(), S.ampRef.id); else localStorage.removeItem(refKey()); } catch (e) { /* なくてもよい */ }
  }
  async function loadRef() {
    let id = null; try { id = localStorage.getItem(refKey()); } catch (e) { id = null; }
    const sess = id ? await getSession(id) : null;
    setRef(sess);
  }
  // 起動したとき（読み込み直し・持ち帰りのリンクから開いたときも）に、比べる相手と、客席・アンプの前の録りかけを戻す（1か所にまとめる）。
  // 戻った録った結果は S.res に置く。いま選んでいる置き場所の結果を先にする。→ 'amp' | 'seat'（結果あり）| 'seat-solo'（単体だけ）| null
  async function restoreLive() {
    await loadRef();
    const seatOk = await restorePending(), ampOk = await restorePendingAmp(), seatFull = seatOk && S.solo && S.band;
    if (ampOk && (S.place === 'amp' || !seatFull)) { S.place = 'amp'; savePlace(); await buildAmpResult(S.ampTake); return 'amp'; }
    if (seatFull) { S.place = 'seat'; savePlace(); buildLiveResult(); return 'seat'; }
    return seatOk ? 'seat-solo' : null;
  }
  // 比べる相手の録音（端末にあれば）。記録ごとに1つだけ控える
  async function refPcmOf(ref) {
    if (!ref || !ref.id) return null;
    if (S.refPcm && S.refPcm.id === ref.id) return S.refPcm.take;
    const p = await loadTakePcm(ref.id, 'solo');
    const take = p ? { kind: 'solo', sampleRate: p.sampleRate, pcm: p.pcm } : null;
    S.refPcm = { id: ref.id, take };
    return take;
  }
  // いま録った音（take）と、いまの比べる相手から結果を作る。録り直した結果・比べる相手を変えた結果は、いつも新しい記録
  async function buildAmpResult(take) {
    const ref = S.ampRef;
    const refCopy = ref ? { id: ref.id, name: ref.name || '', date: ref.date || '', mock: !!ref.mock, ...ref.take } : null;
    const refTake = refCopy ? await refPcmOf(refCopy) : null;
    // 比べる相手の割れは、録音が端末にあれば録音から測り直す（12/21 までの記録は、天井の手前の音まで割れと数えていたため）
    if (refCopy && refTake && refTake.pcm) refCopy.clipRatio = clipRatioOf(refTake.pcm);
    const cur = summarizeTake(take.analysis);
    const tone = refCopy ? compareTone(refCopy, cur) : null;
    stopPlayback();
    S.prevTone = isAmpRes(S.res) && S.res.live && S.res.tone && tone ? S.res.tone : null;
    S.res = {
      mode: 'amp', live: true, id: null, name: S.ampName, date: today(), memo: '', mock: S.isMock,
      mic: S.mic ? S.mic.kind : 'builtin', createdAt: Date.now(),
      take: cur, seconds: take.analysis.duration, ref: refCopy, tone, shape: shapeOf(cur),
      takes: { cur: take, ref: refTake }, source: 'live', saved: false,
    };
    S.sel = defaultSelOf(S.res); S.listenKind = 'cur';
  }
  async function acceptAmpTake(take, auto) {
    stopPlayback();
    S.held = null; S.info = '';
    S.ampTake = take; S.place = 'amp'; savePlace();
    syncPendingAmp();
    await buildAmpResult(take);
    S.enter = true; S.status = auto ? '2分たったので、自動で止めました。' : '';
    setMode('result');
  }
  function ampSessionOf(r) {
    return { id: r.id || undefined, mode: 'amp', name: r.name || '', date: r.date || today(), createdAt: r.createdAt || Date.now(), mic: r.mic || 'builtin',
      memo: r.memo || '', mock: !!r.mock, take: r.take, seconds: r.seconds || 0, ref: r.ref || null, tone: r.tone || null };
  }
  // 比べる相手にして、置く前の画面へ（保存していない録った結果があれば、そこへ戻る）
  async function useAsRef(id) {
    const sess = await getSession(id); if (!refCandidate(sess)) return;
    setRef(sess);
    const msg = `比べる相手：${refLabel(sess)}。別のアンプで、またはつまみを変えて録ると、違いが出ます。`;
    stopPlayback();
    if (S.res && S.res.live && isAmpRes(S.res)) S.ampTake = null;      // 残してあるので、録りかけは片づけてよい
    S.res = null;
    // 取っておいた録った結果：まだ残していなければ、そこへ戻る（失わないように）。残してあれば片づけて、アンプの前の置く前へ
    if (S.stash && !S.stash.saved) return closeToBase(msg);
    if (S.stash) { if (isAmpRes(S.stash)) S.ampTake = null; else { S.solo = null; S.band = null; } S.stash = null; }
    S.place = 'amp'; savePlace(); S.info = msg;
    return startIdle();
  }
  // 結果の帯（客席は判定、アンプの前は差か形）と、選んでいる帯
  function bandsOf(r) { return isAmpRes(r) ? (r.tone ? r.tone.bands : r.shape) : r.comparison.bands; }
  function selBand(r) { return bandsOf(r)[S.sel]; }
  function defaultSelOf(r) {
    if (!isAmpRes(r)) return defaultSel(r.comparison);
    if (r.tone) {
      if (r.tone.focus !== null && r.tone.focus !== undefined) return r.tone.focus;
      let m = 0; r.tone.bands.forEach((b, i) => { if (Math.abs(b.diffDb) > Math.abs(r.tone.bands[m].diffDb)) m = i; }); return m;
    }
    let m = 0; r.shape.forEach((b, i) => { if (b.relDb > r.shape[m].relDb) m = i; }); return m;
  }
  const listenDefault = (r) => (isAmpRes(r) ? 'cur' : 'band');

  function buildLiveResult() {
    const comparison = compareTakes(S.solo.analysis, S.band.analysis);
    // 録り直したときは、前の結果の値から新しい値へ数字とバーを動かす（作り直す前に取っておく）
    S.prevComparison = S.res && S.res.live && S.res.comparison ? S.res.comparison : null;
    // 録り直した結果は、いつも新しい記録として扱う（前に残した記録を上書きしない。変える前と後を比べられるように）
    S.res = {
      live: true, id: null, venue: S.venue, date: today(), memo: '', mock: S.isMock,
      mic: S.mic ? S.mic.kind : 'builtin', createdAt: Date.now(),
      comparison, soloSpectrum: Array.from(S.solo.analysis.spectrum), bandSpectrum: Array.from(S.band.analysis.spectrum),
      soloSeconds: S.solo.analysis.duration, bandSeconds: S.band.analysis.duration,
      takes: { solo: S.solo, band: S.band }, source: 'live', saved: false,
    };
    S.sel = defaultSel(comparison);
    S.listenKind = 'band';
  }
  function defaultSel(cmp) {
    if (cmp.worst !== null && cmp.worst !== undefined) return cmp.worst;
    let best = 0; cmp.bands.forEach((b, i) => { if (b.gapDb > cmp.bands[best].gapDb) best = i; }); return best;
  }
  function sessionOf(res) {
    return { id: res.id || undefined, mode: 'seat', venue: res.venue || '', date: res.date || today(), createdAt: res.createdAt || Date.now(), mic: res.mic || 'builtin',
      comparison: res.comparison, soloSpectrum: Array.from(res.soloSpectrum || []), bandSpectrum: Array.from(res.bandSpectrum || []),
      soloSeconds: res.soloSeconds || 0, bandSeconds: res.bandSeconds || 0, memo: res.memo || '', mock: !!res.mock };
  }
  async function openSession(sess, source) {
    stopPlayback();
    if (S.res && S.res.live) S.stash = S.res;       // 録った結果（保存前でも）は取っておき、閉じたら戻す
    if (source !== 'shared') rememberShared(null);
    const toTk = (x) => (x ? { kind: 'solo', sampleRate: x.sampleRate, pcm: x.pcm } : null);
    if (sessionMode(sess) === 'amp') {
      // アンプの前の記録：比べる相手の写しがあれば、写しから差を出す（元の記録を消していても見られる）
      const ref = sess.ref && sess.ref.bandDb ? sess.ref : null;
      S.res = { ...sess, mode: 'amp', live: false, source, saved: source === 'list', takes: null,
        ref, tone: ref ? compareTone(ref, sess.take) : null, shape: shapeOf(sess.take) };
      if (sess.id) {
        const [a, b] = await Promise.all([loadTakePcm(sess.id, 'solo'), ref && ref.id ? loadTakePcm(ref.id, 'solo') : null]);
        if (a) S.res.takes = { cur: toTk(a), ref: toTk(b) };
        // 割れの注意は、端末にある録音から測り直す（12/21 までの記録は、天井の手前の音まで割れと数えていた）
        if (a || b) {
          if (a && S.res.take) S.res.take = { ...S.res.take, clipRatio: clipRatioOf(a.pcm) };
          if (b && S.res.ref) S.res.ref = { ...S.res.ref, clipRatio: clipRatioOf(b.pcm) };
          if (S.res.ref && S.res.take) S.res.tone = compareTone(S.res.ref, S.res.take);
        }
      }
    } else {
      S.res = { ...sess, live: false, source, saved: source === 'list', takes: null };
      if (source === 'list' && sess.id) {
        const [a, b] = await Promise.all([loadTakePcm(sess.id, 'solo'), loadTakePcm(sess.id, 'band')]);
        if (a && b) S.res.takes = { solo: { kind: 'solo', sampleRate: a.sampleRate, pcm: a.pcm }, band: { kind: 'band', sampleRate: b.sampleRate, pcm: b.pcm } };
        // 割れの注意は、端末にある録音から測り直す（12/21 までの記録は、天井の手前の音まで割れと数えていた）
        if (a && b && S.res.comparison && Array.isArray(S.res.comparison.notes)) {
          S.res.comparison = { ...S.res.comparison, notes: withClipNotes(S.res.comparison.notes, { solo_clipped: clipRatioOf(a.pcm) > CLIP_RATIO, band_clipped: clipRatioOf(b.pcm) > CLIP_RATIO }) };
        }
      }
    }
    S.sel = defaultSelOf(S.res); S.listenKind = listenDefault(S.res); S.status = '';
    S.enter = true; setMode('result');
  }
  async function openShared(code) {
    stripHash();
    if (S.mode === 'rec') return;        // 録音中にアドレスが変わっても、録音を捨てない
    const sess = await decodeSession(code);
    if (!sess) {
      rememberShared(null);
      await closeToBase('持ち帰り用のリンクを読めませんでした。リンクが途中で切れていないか確かめてください。');
      return;
    }
    rememberShared(code);
    await openSession(sess, 'shared');
  }

  // ---- 描画 ----
  // 見出しの帯の名前：アンプの前の結果・記録、またはアンプの前に置いているときは「アンプ前チェック」
  function brandName() {
    const r = S.res, inRes = (S.mode === 'result' || S.mode === 'save' || S.mode === 'share') && r;
    return (inRes ? isAmpRes(r) : S.place === 'amp') ? 'アンプ前チェック' : '客席チェック';
  }
  function headerSub(l2) {
    const r = S.res, inRes = (S.mode === 'result' || S.mode === 'save' || S.mode === 'share') && r;
    const venue = inRes ? (isAmpRes(r) ? r.name : r.venue) : (S.place === 'amp' ? S.ampName : S.venue);
    const date = inRes ? shortDate(r.date) : shortDate(today());
    const v = venue && venue.length > 16 ? venue.slice(0, 16) + '…' : venue;
    const l1 = S.mode === 'list' ? `${S.items.length}件` : [v || '', date].filter(Boolean).join(' ');
    return `<div class="hd-sub"><span>${esc(l1)}</span><span>${esc(l2)}</span></div>`;
  }
  function mockLine(fallback) { return S.isMock ? '見本の音（合成）' : fallback; }

  let lastMode = null, lastConfirm = null, shownNotes = new Set(), pageT0 = 0, inRender = false;
  function render() {
    if (ro) { ro.disconnect(); ro = null; }
    root.className = S.mode === 'rec' ? 'rec' + (S.clipping ? ' clipping' : '') : S.mode;
    root.toggleAttribute('data-scroll-y', S.mode === 'idle');     // 置く前の画面は、入りきらない分を縦に送る箱（css の .idle）
    const fn = { boot: renderBoot, idle: renderIdle, rec: renderRec, result: renderResult, list: renderList, pick: renderPick, save: renderSave, share: renderShare, error: renderError }[S.mode];
    root.innerHTML = fn();
    const prevMode = lastMode, modeChanged = lastMode !== S.mode; lastMode = S.mode;
    inRender = true;
    try { afterRender(); } finally { inRender = false; }
    afterRenderMotion(modeChanged, prevMode);
  }
  function renderBoot() { return `<header class="hd"><div class="brand">${brandName()}</div>${headerSub('準備しています')}</header>`; }
  // 置く前の画面の上の切り替え（客席／アンプの前）。見た目と下線の動きは、聴く録音のタブと同じ
  // 2行目は、その使い方の目的（客席＝バンドの中での聞こえ方／アンプの前＝アンプやつまみの違い）
  function placeTabs() {
    const one = (k, label, aim) => `<button type="button" class="src-tab place-tab" aria-pressed="${S.place === k}" data-act="place-${k}"><span class="pl-name">${label}</span><span class="pl-aim">${aim}</span></button>`;
    return `<div class="src-tabs place-tabs" role="group" aria-label="スマホを置く場所" data-on="${S.place}">${one('seat', '客席', 'バンドの中での聞こえ方')}${one('amp', 'アンプの前', 'アンプやつまみの違い')}<i class="src-ind" aria-hidden="true"></i></div>`;
  }
  // 置き方の絵（js/illust.js）。中の SVG は、箱の実寸が決まってから drawIllust が描く
  function illustHtml() {
    if (S.place === 'seat' && (S.solo || S.band)) return '';     // もう置いてある：手順の「済み」と次の手順を見せる方が大事
    return `<div class="illust" data-illust="${S.place}" role="img" aria-label="${esc(ILLUST_LABEL[S.place])}"></div>`;
  }
  function micLabelText() { return S.mic ? (S.isMock ? 'マイク：使っていない（見本）' : (S.mic.kind === 'external' ? 'マイク：外付け' : 'マイク：内蔵')) : 'マイク：準備中'; }
  function liveHtml() {
    return `<section class="live" aria-label="いま聞こえている音">
  <div class="live-hd"><span>いま聞こえている音</span><span class="mic">${esc(micLabelText())}</span></div>
  <div class="graph-box" data-graph="live"><p class="live-wait" data-live-wait${micWaiting() ? '' : ' hidden'}>画面にふれると、<br>いまの音がここに出る</p></div>
  <div class="meter-row"><span>音量</span>${meterHtml()}<span class="meter-word" data-meter-word>—</span></div>
  ${S.agcOn ? '<p class="note agc">自動の音量調整が切れていません。判定がずれることがあります</p>' : ''}
</section>`;
  }
  // アンプの前・置く前の画面
  function renderIdleAmp() {
    const ref = S.ampRef;
    const refText = ref ? `<span class="ref-name">${esc(refLabel(ref))}</span>${ref.name ? `<span class="num">${esc(shortDate(ref.date))}</span>` : ''}` : '<span class="ref-name">なし</span>';
    return `
<header class="hd"><div class="brand" role="heading" aria-level="1">アンプ前チェック</div>${headerSub(mockLine('録音は端末の中だけに残る'))}<button type="button" class="hd-btn" data-act="list">記録</button></header>
${placeTabs()}
${illustHtml()}
<h1 class="lead idle-lead" data-fit-lead>${lines('アンプの前に<br>置いて、録る。')}</h1>
${S.info ? `<p class="info phrase" role="status">${esc(S.info)}</p>` : ''}
${S.status ? `<p class="note">${esc(S.status)}</p>` : ''}${S.held && S.status === S.heldText ? '<button type="button" class="btn-line held" data-act="use-held">このまま使う（判定は不確か）</button>' : ''}
<div class="ref-row" data-ref-row><span class="ref-k">比べる相手</span><span class="ref-v">${refText}</span><button type="button" class="btn-line" data-act="ref-pick">${ref ? '変える' : '選ぶ'}</button></div>
${liveHtml()}
<ol class="steps"><li class="step one"><div class="t"><b>ベースだけ弾く</b><span>10秒くらい。低い弦から高い弦まで</span></div></li></ol>
<label class="venue wide"><span>アンプの名前</span><input class="field" id="amp-name" type="text" inputmode="text" enterkeyhint="done" autocomplete="off" maxlength="40" placeholder="例：スタジオのアンプ" value="${esc(S.ampName)}"></label>
<div class="foot">
  <button type="button" class="btn-rec" data-act="rec-amp">${ICON.dot(C.ground)}<span>アンプの音を録る</span></button>
  <p class="hint phrase">スピーカーの正面、50cmくらいに置く。<br>比べるときは、毎回同じ距離で。</p>
</div>`;
  }

  function meterHtml(n = 20) { let s = ''; for (let i = 0; i < n; i++) s += '<i></i>'; return `<div class="meter" aria-hidden="true">${s}</div>`; }

  function renderIdle() {
    if (S.place === 'amp') return renderIdleAmp();
    const done = !!S.solo, next = done ? 2 : 1;
    const st = (k) => {
      const t = k === 'solo' ? S.solo : S.band;
      if (t) return `<div class="s">済み<span class="num">${mmss(t.analysis.duration)}</span></div>`;
      return `<div class="s">${(k === 'solo' ? 1 : 2) === next ? '次' : 'まだ'}</div>`;
    };
    return `
<header class="hd"><div class="brand" role="heading" aria-level="1">客席チェック</div>${headerSub(mockLine('録音は端末の中だけに残る'))}<button type="button" class="hd-btn" data-act="list">記録</button></header>
${placeTabs()}
${illustHtml()}
<h1 class="lead idle-lead" data-fit-lead>${lines(done ? 'つぎは、<br>バンドで録る。' : '客席に置いて、<br>2回録る。')}</h1>
${S.status ? `<p class="note">${esc(S.status)}</p>` : ''}${S.held && S.status === S.heldText ? '<button type="button" class="btn-line held" data-act="use-held">このまま使う（判定は不確か）</button>' : ''}
${liveHtml()}
<ol class="steps">
  <li class="step${S.solo ? ' done' : ''}"><div class="n">1</div><div class="t"><b>ベースだけ弾く</b><span>10秒くらい。いつもの音量で</span></div>${st('solo')}</li>
  <li class="step${S.band ? ' done' : ''}"><div class="n">2</div><div class="t"><b>バンドで合わせる</b><span>1コーラスくらい</span></div>${st('band')}</li>
</ol>
<label class="venue"><span>会場名</span><input class="field" id="venue" type="text" inputmode="text" enterkeyhint="done" autocomplete="off" maxlength="40" placeholder="例：リハの会場" value="${esc(S.venue)}"></label>
<div class="foot">
  <button type="button" class="btn-rec" data-act="rec-${done ? 'band' : 'solo'}">${ICON.dot(C.ground)}<span class="n" data-step-n>${next}</span><span>${done ? 'バンド全体を録る' : 'ベース単体を録る'}</span></button>
  ${done ? `<button type="button" class="btn-line" data-act="rec-solo">${ICON.dot(C.red)}<span>1 を録り直す</span></button>` : ''}
  <p class="hint">画面はつけたまま、マイクをステージに向けて置く。</p>
</div>`;
  }

  function renderRec() {
    const k = S.recKind, pid = 'stripe' + (++uid), lid = 'stripeL' + uid;
    const clipText = S.clipping ? 'いま音が割れている。スマホをスピーカーから離す。' : '割れると、画面がこのしま模様になる。';
    return `
<div class="rec-bg" aria-hidden="true"><svg preserveAspectRatio="none"><defs><pattern id="${pid}" width="24" height="24" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="24" height="24" fill="${C.red}"/><rect width="12" height="24" fill="${C.ground}"/></pattern></defs><rect data-recbg width="100%" height="100%" fill="${S.clipping ? `url(#${pid})` : C.red}" data-pid="${pid}"/></svg></div>
<header class="hd blk"><div class="brand">${S.clipping ? '音割れ' : '録音中'}</div>${headerSub(mockLine('画面はつけたまま'))}</header>
<div class="rec-what blk">${k === 'amp' ? '<span>アンプの音</span>' : `<span class="num">${k === 'band' ? 2 : 1}</span><span>${k === 'band' ? 'バンド全体' : 'ベース単体'}</span>`}</div>
<div class="rec-time blk"><svg viewBox="0 0 358 200" preserveAspectRatio="xMinYMid meet" role="img" aria-label="録音している秒数"><text data-time x="-4" y="190" textLength="346" lengthAdjust="spacingAndGlyphs" font-family="${NUMF}" font-weight="900" font-size="216" fill="${C.ground}">0:00</text></svg></div>
<div class="meter-row blk"><span>音量</span>${meterHtml()}<span class="meter-word" data-meter-word>—</span></div>
<div class="wave blk" aria-hidden="true" data-wave></div>
<div class="clip-row blk"><svg class="icon" width="56" height="24" viewBox="0 0 56 24" aria-hidden="true"><defs><pattern id="${lid}" width="12" height="12" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="12" height="12" fill="${C.red}"/><rect width="6" height="12" fill="${C.ground}"/></pattern></defs><rect width="56" height="24" fill="url(#${lid})"/><rect x="1" y="1" width="54" height="22" fill="none" stroke="${C.ground}" stroke-width="2"/></svg><span data-clip-text>${clipText}</span></div>
<div class="foot blk" style="margin-top:auto">
  <button type="button" class="btn-stop" data-act="stop">${ICON.stop(20)}<span>止める</span></button>
  <p class="hint">${k === 'amp' || k === 'band' || (S.res && S.res.live) || S.band ? '止めると、結果が出る。' : '止めると、2回目の準備に戻る。'}</p>
</div>`;
  }

  // ---- 結果 ----
  // 「◯Hzで、バンドの音がベース単体を◯dB上回る」。上回っていなければ数字を出さずにそう書く
  function gapSentence(b, numHtml) {
    const r = Math.round(b.gapDb), hz = `${hzText(b.lo)}–${hzText(b.hi)}Hzで、`;
    if (r <= 0) return hz + 'バンドの音がベース単体を上回っていない';
    return hz + 'バンドの音がベース単体を' + (numHtml ? numHtml(dbText(b.gapDb)) : dbText(b.gapDb) + 'dB') + '上回る';
  }
  function allFrontSub(b) {
    const r = Math.round(b.gapDb), nm = `差がいちばん大きい${esc(b.name)}（${hzText(b.lo)}–${hzText(b.hi)}Hz）でも、`;
    return r <= 0 ? nm + 'バンドの音はベース単体を上回っていない' : nm + `バンドの音がベース単体を上回るのは${dbText(b.gapDb)}dBだけ`;
  }
  function leadHtml(cmp) {
    const allFront = cmp.bands.every((b) => b.verdict === 'front');
    const i = defaultSel(cmp), b = cmp.bands[i];
    if ((cmp.notes || []).some((n) => n === 'solo_quiet' || n === 'band_quiet')) {
      return { lead: '音が小さく、<br>判定は不確か。', sub: gapSentence(b), tryText: 'スマホをステージに近づけるか、音量を上げて、<br>もう一度録って比べる。', b };
    }
    if (allFront) return { lead: 'どの帯も、<br>前に出ている。', sub: allFrontSub(b), tryText: '動かす必要がありそうな帯はない。<br>気になる帯だけ聴いて確かめる。', b };
    return { lead: `${esc(b.name)}が、<br>${esc(VERDICT_WORD[b.verdict])}。`, sub: gapSentence(b), tryText: 'この帯を少し持ち上げる。<br>上げたら、もう一度バンドで録って比べる。', b };
  }
  function srcTabs(r) {
    const playable = !!r.takes;
    const one = (k) => {
      const on = S.listenKind === k, sec = k === 'solo' ? r.soloSeconds : r.bandSeconds;
      const inner = `${k === 'solo' ? '<span class="sw solo" aria-hidden="true"></span>' : ICON.blueSwatch()}<span>${k === 'solo' ? 'ベース単体' : 'バンド全体'}</span><span class="num">${mmss(sec)}</span>`;
      return playable ? `<button type="button" class="src-tab" aria-pressed="${on}" data-act="src-${k}">${inner}</button>` : `<div class="src-tab">${inner}</div>`;
    };
    return `<div class="src-tabs" role="group" aria-label="${playable ? '聴く録音を選ぶ' : '色の見方'}"${playable ? ` data-on="${S.listenKind}"` : ''}>${one('solo')}${one('band')}${playable ? '<i class="src-ind" aria-hidden="true"></i>' : ''}</div>`;
  }
  function listenHtml(r) {
    if (!r.takes || (isAmpRes(r) && !r.takes.cur)) {
      const why = r.source === 'shared' ? '持ち帰った記録には録音が入っていないため、ここでは聴けません。' : 'この記録には録音が残っていないため、聴けません。';
      return `<p class="no-audio">${why}</p>`;
    }
    const L = listenState(r);
    // アンプの前：比べる相手の録音がこの端末にないときは、いま録った音だけ聴ける
    const noRef = isAmpRes(r) && r.tone && !r.takes.ref ? '<p class="no-audio" data-no-ref>比べる相手の録音は、この端末にありません。聴けるのは、いま録った音だけです。</p>' : '';
    return `${noRef}${scrubHtml()}<div class="listen" data-listen data-playing="${esc(playingAttr())}" data-kind="${esc(S.listenKind)}" data-gain-db="" data-band-gain-db="">
  <button type="button" class="btn-paper" data-act="play-band">${L.bandInner}</button>
  <button type="button" class="btn-outline" data-act="play-all">${L.allInner}</button>
</div>`;
  }
  function listenState(r) {
    const b = selBand(r), p = S.playing, w = S.playWait;
    const bandPlaying = !!(p.playing && p.bandId === b.id), allPlaying = !!(p.playing && !p.bandId);
    // 押してから鳴るまで（帯の音を作っている間）は「準備しています」
    const bandWait = !bandPlaying && !!w && w.bandId === b.id, allWait = !allPlaying && !!w && !w.bandId;
    const bandText = bandPlaying ? '止める' : bandWait ? '準備中' : b.name + 'だけ聴く';
    return { bandPlaying, allPlaying, bandLabel: bandText,
      bandInner: `${bandPlaying ? ICON.stop(18) : ICON.play}<span>${esc(bandText)}</span>`,
      allInner: `<span>${allPlaying ? '止める' : allWait ? '準備中' : '全体を聴く'}</span>` };
  }
  // 録った音をファイルにする（結果の中の、いちばん下）。録音が端末にあるときだけ
  function exportHtml(r) {
    if (!exportList(r).length) return '';
    return `<div class="export"><button type="button" class="btn-line" data-act="export">${ICON.down}<span>録った音をファイルにする</span></button><p class="small weak">WAV ファイル。スマホの「ダウンロード」に入る。ほかへ送るかは、あなたが決める</p></div>`;
  }
  function noteHtml(cmp) {
    return (cmp.notes || []).filter((k) => NOTE_TEXT[k]).slice(0, 2).map((n) => `<p class="note" data-note="${n}">${NOTE_TEXT[n]}</p>`).join('');
  }
  function statusRowHtml(r) {
    return S.status ? `<div class="status-row"><p class="status" role="status">${esc(S.status)}</p>${S.held && S.status === S.heldText ? '<button type="button" class="btn-line" data-act="use-held">このまま使う</button>' : (S.mode === 'result' && r.saved ? '<button type="button" class="btn-line" data-act="list">一覧を見る</button>' : '')}</div>` : '';
  }
  // アンプの前の結果の下のボタン（「家へ持ち帰る」は付けない）
  function footAmpHtml(r) {
    const dot = ICON.dot(C.red);
    const save = `<button type="button" class="btn-line" data-act="save">${ICON.save}<span>${r.saved ? '記録を直す' : '記録に残す'}</span></button>`;
    const rec = `<button type="button" class="btn-line" data-act="rec-amp">${dot}<span>録り直す</span></button>`;
    let rows;
    if (r.live && !r.tone) rows = `<button type="button" class="btn-line" data-act="ref-this"><span>この音を、比べる相手にする</span></button><div class="row2">${rec}${save}</div>`;
    else if (r.live) rows = `<div class="row2">${rec}<button type="button" class="btn-line" data-act="ref-pick"><span>比べる相手を変える</span></button></div>${save}`;
    else {
      const isRef = !!(S.ampRef && r.id && S.ampRef.id === r.id);
      const back = S.stash ? '<button type="button" class="btn-line" data-act="new"><span>録った結果に戻る</span></button>' : `<button type="button" class="btn-line" data-act="new">${dot}<span>新しく録る</span></button>`;
      // 本物のマイクのときは、見本の音の記録を比べる相手にできない
      const refBtn = isRef ? '<button type="button" class="btn-line" data-act="ref-none"><span>比べる相手から外す</span></button>'
        : (refCandidate(r) ? '<button type="button" class="btn-line" data-act="ref-this"><span>比べる相手にする</span></button>' : '');
      rows = `<div class="row2">${back}${refBtn}</div>${save}`;
    }
    return `<div class="foot2">${rows}
  ${statusRowHtml(r)}
</div>`;
  }
  function footHtml(r) {
    if (isAmpRes(r)) return footAmpHtml(r);
    const saveLabel = r.saved ? '記録を直す' : (r.source === 'shared' ? 'この端末に残す' : '記録に残す');
    const top = r.live
      ? `<div class="row2"><button type="button" class="btn-line" data-act="rec-solo">${ICON.dot(C.red)}<span>単体を録り直す</span></button><button type="button" class="btn-line" data-act="rec-band">${ICON.dot(C.red)}<span>バンドを録り直す</span></button></div>`
      : (S.stash ? `<button type="button" class="btn-line" data-act="new"><span>録った結果に戻る</span></button>`
        : `<button type="button" class="btn-line" data-act="new">${ICON.dot(C.red)}<span>新しく録る</span></button>`);
    return `<div class="foot2">${top}
  <div class="row2"><button type="button" class="btn-line" data-act="save">${ICON.save}<span>${saveLabel}</span></button><button type="button" class="btn-line" data-act="share">${ICON.down}<span>家へ持ち帰る</span></button></div>
  ${statusRowHtml(r)}
</div>`;
  }
  function resultSubLine(r) {
    if (r.source === 'shared') return r.mock ? '持ち帰った見本の記録' : '持ち帰った記録';
    if (r.source === 'list') return r.mock ? '見本の音の記録' : '記録から開いた結果';
    if (isAmpRes(r)) return S.isMock ? '見本の音の結果' : 'この場で録った音';
    return S.isMock ? '見本の音の結果' : 'この場で録った結果';
  }

  // ---- アンプの前の結果 ----
  // 見出し・下の文・全体の音量の1行・試す候補
  function ampLead(r) {
    const t = r.tone;
    // 比べる相手がないとき：スマホのマイクのくせも入った形なので「このアンプの音」とは言い切らない
    const next = { tryLabel: 'つぎ', tryText: 'この音を比べる相手にしてから、<br>別のアンプか、つまみを変えて録る。' };
    const shapeSub = 'スマホのマイクのくせも入った形です。同じ置き方で録った音どうしを比べると、違いが分かります。';
    if (!t && takeNotes(r.take, 'cur').includes('cur_quiet')) return { lead: '音が小さく、<br>形は不確か。', sub: shapeSub, ...next };
    if (!t) return { lead: '録った音の形。', sub: shapeSub, ...next };
    const who = esc(refLabel(r.ref)), b = t.bands[defaultSelOf(r)], d = Math.round(b.diffDb), hz = `${hzText(b.lo)}–${hzText(b.hi)}Hz`;
    const lv = Math.round(t.levelDiffDb);
    const level = lv === 0 ? '全体の音量は、比べる相手とほぼ同じ。' : `全体の音量は、比べる相手より ${Math.abs(lv)}dB ${lv > 0 ? '大きい' : '小さい'}。`;
    // 見出しの下は1文だけ（何と比べたか）。全体の音量をそろえたことと、全体の音量の差は、帯の行の下の注記へ
    const diffSub = d === 0 ? `比べる相手（${who}）と、${hz} の差はない。` : `比べる相手（${who}）より、${hz} が ${Math.abs(d)}dB ${d > 0 ? '強い' : '弱い'}。`;
    if (t.notes.some((n) => /_quiet$/.test(n))) return { lead: '音が小さく、<br>判定は不確か。', sub: diffSub, level, tryLabel: '試す候補', tryText: AMP_SAME_TRY };
    if (t.focus === null || t.focus === undefined) return { lead: 'どの帯も、<br>同じくらい。', sub: Math.abs(d) === 0 ? `比べる相手（${who}）と比べて、どの帯も差は 0dB。` : `比べる相手（${who}）と比べて、いちばん違う${esc(b.name)}（${hz}）でも ${Math.abs(d)}dB。`, level };
    return { lead: `${esc(b.name)}が、<br>${TONE_WORD[b.verdict]}。`, sub: diffSub, level, tryLabel: '試す候補',
      tryText: `アンプのつまみで、この帯を少し${b.verdict === 'more' ? '下げる' : '上げる'}。<br>変えたら、もう一度録って比べる。` };
  }
  // 聴く録音のタブ（紙白＝比べる相手、青＝いま録った音）。比べる相手の録音がないときは、色の見方だけ
  function ampTabs(r) {
    const playable = !!(r.takes && r.takes.cur && r.takes.ref);
    const one = (k) => {
      const on = S.listenKind === k, sec = k === 'ref' ? (r.ref && r.ref.duration) || 0 : r.seconds;
      const inner = `${k === 'ref' ? '<span class="sw solo" aria-hidden="true"></span>' : ICON.blueSwatch()}<span>${k === 'ref' ? '比べる相手' : 'いま録った音'}</span><span class="num">${mmss(sec)}</span>`;
      return playable ? `<button type="button" class="src-tab" aria-pressed="${on}" data-act="src-${k}">${inner}</button>` : `<div class="src-tab">${inner}</div>`;
    };
    return `<div class="src-tabs" role="group" aria-label="${playable ? '聴く録音を選ぶ' : '色の見方'}"${playable ? ` data-on="${S.listenKind}"` : ''}>${one('ref')}${one('cur')}${playable ? '<i class="src-ind" aria-hidden="true"></i>' : ''}</div>`;
  }
  function ampRows(r) {
    if (r.tone) {
      return r.tone.bands.map((b, i) => `<button type="button" class="band-row" aria-pressed="${i === S.sel}" data-act="sel" data-i="${i}" data-verdict="${b.verdict}">
  <span class="nm"><b>${esc(b.name)}</b><span class="num">${hzText(b.lo)}–${hzText(b.hi)}</span></span>
  <span class="dbar" aria-hidden="true"><i class="d" style="transform:scaleX(${diffScale(b.diffDb).toFixed(3)})"></i></span>
  <span class="gap">${signedDb(b.diffDb)}<small>dB</small></span>
  <span class="vw${b.verdict === 'same' ? '' : ' strong'}" data-kanji="${TONE_KANJI[b.verdict]}">${TONE_WORD[b.verdict]}</span>
</button>`).join('');
    }
    const top = defaultSelOf(r);
    return r.shape.map((b, i) => `<button type="button" class="band-row" aria-pressed="${i === S.sel}" data-act="sel" data-i="${i}">
  <span class="nm"><b>${esc(b.name)}</b><span class="num">${hzText(b.lo)}–${hzText(b.hi)}</span></span>
  <span class="lvl" aria-hidden="true"><i class="b" style="transform:scaleX(${shapeScale(b.relDb).toFixed(3)})"></i></span>
  <span class="gap${i === top ? ' top' : ''}">${i === top ? 'いちばん大きい' : `${signedDb(b.relDb)}<small>dB</small>`}</span>
</button>`).join('');
  }
  // 比べる相手がない結果には判定がないので、とても小さい音の注意は「形は不確か」の文にする
  function ampNotes(r) { return r.tone ? r.tone.notes : takeNotes(r.take, 'cur').map((n) => (n === 'cur_quiet' ? 'cur_quiet_shape' : n)); }
  // 結果の画面の帯の左のボタン：端末の「戻る」と同じ動き（onBack）。録った結果なら最初の画面へ（まだ残していなければ、1回目は注意だけ）、
  // 一覧から開いた記録なら一覧へ、持ち帰った結果なら元の画面へ。言葉は、広い画面でだけ添える（狭い画面では帯の2行が読めなくなるため）
  function hdBackHtml(r) {
    const to = r && r.source === 'list' ? ['記録の一覧に戻る', '一覧へ'] : (r && r.source === 'shared' ? ['この結果を閉じる', '閉じる'] : ['最初の画面に戻る', '最初へ']);
    return `<button type="button" class="hd-btn hd-back" data-act="hd-back" aria-label="${to[0]}" title="${to[0]}">${ICON.back}<span class="hd-back-t" aria-hidden="true">${to[1]}</span></button>`;
  }
  function renderResultAmp(r) {
    const L = ampLead(r);
    return `<header class="hd">${hdBackHtml(r)}<div class="brand">アンプ前チェック</div>${headerSub(resultSubLine(r))}</header>
<div class="res-scroll res-amp" data-scroll-y>
  <h1 class="lead amp-lead" data-fit-lead>${L.lead.split('<br>').map((l) => `<span class="ln">${l}</span>`).join('')}</h1>
  <p class="lead-sub phrase">${L.sub}</p>
  ${noteHtml({ notes: ampNotes(r) })}
  ${L.tryText ? `<div class="try"><b>${L.tryLabel}</b><span class="phrase">${L.tryText}</span></div>` : ''}
  <div class="graph-box" data-graph="amp"></div>
  ${r.tone ? ampTabs(r) : ''}
  <div class="rows ${r.tone ? 'tone' : 'shape'}" role="group" aria-label="帯を選ぶ">${ampRows(r)}</div>
  ${L.level ? `<p class="small weak phrase amp-note" data-level>全体の音量をそろえて比べています。${L.level}</p>` : ''}
  <p class="small weak phrase amp-note">${r.tone ? '帯の区切りと「同じくらい」の幅は仮のもの。' : '数字は、いちばん大きい帯から何dB小さいか。'}</p>
  ${exportHtml(r)}
</div>
${listenHtml(r)}
${footHtml(r)}`;
  }
  function renderResult() {
    if (isAmpRes(S.res)) return renderResultAmp(S.res);
    const r = S.res, cmp = r.comparison, L = leadHtml(cmp);
    const head = `<header class="hd">${hdBackHtml(r)}<div class="brand">${brandName()}</div>${headerSub(resultSubLine(r))}<button type="button" class="hd-btn" data-act="view">${S.view === 'B' ? '図で見る' : '言葉で見る'}</button></header>`;
    if (S.view === 'B') {
      const rows = cmp.bands.map((b, i) => `<button type="button" class="band-row" aria-pressed="${i === S.sel}" data-act="sel" data-i="${i}" data-verdict="${b.verdict}">
  <span class="nm"><b>${esc(b.name)}</b><span class="num">${hzText(b.lo)}–${hzText(b.hi)}</span></span>
  <span class="bar" aria-hidden="true"><i class="w" style="width:${(b.share * 100).toFixed(1)}%"></i><i class="b" style="transform:translateX(${(b.share * 100).toFixed(1)}%)"></i></span>
  <span class="gap">${dbText(b.gapDb)}<small>dB</small></span>
  <span class="vw${b.verdict === 'buried' ? ' strong' : ''}" data-kanji="${VERDICT_KANJI[b.verdict]}">${VERDICT_WORD[b.verdict]}</span>
</button>`).join('');
      return `${head}
<div class="res-scroll res-b" data-scroll-y>
  <h1 class="lead">${lines(L.lead)}</h1>
  <p class="lead-sub">${L.sub}</p>
  ${noteHtml(cmp)}
  <div class="try"><b>試す候補</b><span>${L.tryText}</span></div>
  <div class="graph-box" data-graph="overlay-b"></div>
  ${srcTabs(r)}
  <div class="rows" role="group" aria-label="帯を選ぶ">${rows}</div>
  <p class="small weak" style="margin-top:4px">帯の区切りと判定の境目は仮のもの</p>
  ${exportHtml(r)}
</div>
${listenHtml(r)}
${footHtml(r)}`;
    }
    const legend = Object.keys(VERDICT_KANJI).map((k) => `${VERDICT_KANJI[k]}＝${VERDICT_WORD[k]}`).join('　');
    const sb = cmp.bands[S.sel];
    return `${head}
<div class="res-scroll res-a" data-scroll-y>
  ${srcTabs(r)}
  <div class="graph-box" data-graph="overlay-a"><div class="over-note">青がはみ出した分が、<br>ほかの楽器に覆われている量</div></div>
  <div class="cards" data-cards role="group" aria-label="帯を選ぶ"></div>
  <p class="legend">${legend}<br>帯の区切りと判定の境目は仮のもの</p>
  <div class="say">${sayHtml(sb)}</div>
  ${noteHtml(cmp)}
  ${exportHtml(r)}
</div>
${listenHtml(r)}
${footHtml(r)}`;
  }

  function sayHtml(sb) {
    return `<b>${esc(sb.name)}が、${sb.verdict === 'front' ? '' : 'バンドに'}${esc(VERDICT_WORD[sb.verdict])}。</b><p>${gapSentence(sb, (n) => `<span class="num" data-say-db> ${n}dB </span>`)}</p>`;
  }

  // ---- 記録の一覧 ----
  function chipsHtml(cmp) {
    return `<span class="chips" aria-label="${cmp.bands.map((b) => b.name + ' ' + VERDICT_WORD[b.verdict]).join('、')}">${cmp.bands.map((b) => `<span class="chip">${chipFill(b.verdict)}<span>${VERDICT_KANJI[b.verdict]}</span></span>`).join('')}</span>`;
  }
  function chipFill(v) {
    if (v === 'front') return `<i style="left:0;right:0;background:${C.paper}"></i>`;
    if (v === 'buried') return `<i style="left:0;right:0;background:${C.blue}"></i>`;
    return `<i style="left:0;width:50%;background:${C.paper}"></i><i style="right:0;width:50%;background:${C.blue}"></i>`;
  }
  // アンプの前の差の札（強・同・弱）。客席の札（前・混・埋）の塗りと取り違えないよう、塗りは使わず字と枠だけ
  function toneChipsHtml(t) {
    return `<span class="chips" aria-label="${t.bands.map((b) => b.name + ' ' + TONE_WORD[b.verdict]).join('、')}">${t.bands.map((b) => `<span class="chip tone ${b.verdict}"><span>${TONE_KANJI[b.verdict]}</span></span>`).join('')}</span>`;
  }
  function renderList() {
    const items = S.items.map((s) => {
      const amp = s.mode === 'amp', isRef = amp && S.ampRef && S.ampRef.id === s.id;
      const title = amp ? (s.name || '名前なし') : (s.venue || '会場名なし');
      const sub = (amp ? [isRef ? 'いまの比べる相手' : '', s.mock ? '見本の音' : '', s.date, s.memo]
        : [s.mock ? '見本の音' : '', s.date, s.memo]).filter(Boolean).join('　');
      // 比べる相手は自分の行に。長い名前は後ろを「…」で詰める（fitLines）
      const refLine = amp && s.ref ? `<span class="item-ref" data-fit>比べる相手：${esc(refLabel(s.ref))}</span>` : '';
      const canTone = amp && s.ref && Array.isArray(s.ref.bandDb) && s.take && Array.isArray(s.take.bandDb);   // 比べる相手の写しが壊れている・古い形のときは、比べずに「形だけ」として出す（一覧を止めない）
      const chips = amp ? (canTone ? toneChipsHtml(compareTone(s.ref, s.take)) : '<span class="chips-none">形だけ</span>') : chipsHtml(s.comparison);
      const confirm = S.confirmDel === s.id
        ? `<div class="confirm" role="alert"><p>「${esc(title)}」の記録を消します。元に戻せません。${isRef ? 'いまの比べる相手なので、比べる相手なしになります。' : ''}</p><div class="row2"><button type="button" class="btn-danger" data-act="del-yes" data-id="${esc(s.id)}">消す</button><button type="button" class="btn-line" data-act="del-no">やめる</button></div></div>`
        : `<div class="row2"><button type="button" class="btn-line" data-act="open" data-id="${esc(s.id)}">開く</button><button type="button" class="btn-line" data-act="del" data-id="${esc(s.id)}">消す</button></div>`;
      return `<li class="item${amp ? ' amp' : ''}" data-mode="${amp ? 'amp' : 'seat'}"><div class="item-top"><div class="item-main"><b>${amp ? '<span class="tag-amp">アンプ</span>' : ''}${esc(title)}</b><span>${esc(sub)}</span></div>${chips}</div>${refLine}${confirm}</li>`;
    }).join('');
    return `<header class="hd"><div class="brand">${brandName()}</div>${headerSub('この端末の中だけ')}<button type="button" class="hd-btn" data-act="back">戻る</button></header>
<div class="page" data-scroll-y>
  <h1 class="page-title">記録の一覧</h1>
  ${S.status ? `<p class="page-text" role="status">${esc(S.status)}</p>` : ''}
  ${items ? `<ul class="items">${items}</ul>` : '<p class="page-text weak">まだ記録はありません。結果の画面で「記録に残す」を押すと、ここに並びます。</p>'}
</div>`;
  }

  // ---- 比べる相手を選ぶ（アンプの前の記録から） ----
  function renderPick() {
    const cur = S.ampRef && S.ampRef.id, fromResult = S.returnTo === 'result' && S.res;
    const items = S.items.filter((s) => s.mode === 'amp' && refCandidate(s)).map((s) => {
      const on = s.id === cur, title = s.name || 'アンプの名前なし';
      const sub = [s.mock ? '見本の音' : '', s.date, s.memo].filter(Boolean).join('　');
      return `<li class="item" data-id="${esc(s.id)}"><div class="item-top"><div class="item-main"><b>${esc(title)}</b><span>${esc(sub)}</span></div>${on ? '<span class="tag-now">いまの比べる相手</span>' : ''}</div>${on ? '' : `<div class="row2"><button type="button" class="btn-line" data-act="ref-set" data-id="${esc(s.id)}"><span>これと比べる</span></button></div>`}</li>`;
    }).join('');
    return `<header class="hd"><div class="brand">アンプ前チェック</div>${headerSub('比べる相手を選ぶ')}<button type="button" class="hd-btn" data-act="back">戻る</button></header>
<div class="page" data-scroll-y>
  <h1 class="page-title">比べる相手を選ぶ</h1>
  <p class="page-text weak phrase">アンプの前で録って残した記録から選びます。同じスマホ・同じ距離で録った物どうしを比べます。</p>
  ${items ? `<ul class="items">${items}</ul>` : `<p class="page-text">アンプの前の記録は、まだありません。</p><p class="page-text"><b>まず1回録って、記録に残す。</b></p><div class="form"><button type="button" class="btn-line" data-act="back"><span>${fromResult ? '戻る' : '戻って録る'}</span></button></div>`}
  ${cur ? '<div class="form"><button type="button" class="btn-line" data-act="ref-none"><span>比べる相手なしにする</span></button></div>' : ''}
</div>`;
  }

  // ---- 記録に残す ----
  function renderSaveAmp(r) {
    const ref = S.afterSave === 'ref';
    return `<header class="hd"><div class="brand">アンプ前チェック</div>${headerSub('記録に残す')}<button type="button" class="hd-btn" data-act="back">やめる</button></header>
<div class="page" data-scroll-y>
  <h1 class="page-title">記録に残す</h1>
  <p class="page-text weak">この端末の中だけに残ります。${r.takes && r.takes.cur ? '録音も一緒に残すので、あとで聴けます。' : ''}</p>
  ${ref ? '<p class="page-text">残すと、この音が比べる相手になります。</p>' : ''}
  <div class="form">
    <label>アンプの名前（なくてもよい）<input class="field" id="f-name" type="text" autocomplete="off" maxlength="40" placeholder="例：スタジオのアンプ" value="${esc(r.name || S.ampName)}"></label>
    <label>日付<input class="field" id="f-date" type="date" value="${esc(r.date || today())}"></label>
    <label>メモ<textarea class="field" id="f-memo" maxlength="200" placeholder="例：BASS を2つ上げた後">${esc(r.memo || '')}</textarea></label>
    <button type="button" class="btn-paper" data-act="save-do">${ICON.save}<span>${ref ? '残して、比べる相手にする' : '保存する'}</span></button>
  </div>
</div>`;
  }
  function renderSave() {
    const r = S.res;
    if (isAmpRes(r)) return renderSaveAmp(r);
    return `<header class="hd"><div class="brand">客席チェック</div>${headerSub('記録に残す')}<button type="button" class="hd-btn" data-act="back">やめる</button></header>
<div class="page" data-scroll-y>
  <h1 class="page-title">記録に残す</h1>
  <p class="page-text weak">この端末の中だけに残ります。${r.takes ? '録音も一緒に残すので、あとで聴けます。' : ''}</p>
  <div class="form">
    <label>会場名<input class="field" id="f-venue" type="text" autocomplete="off" maxlength="40" placeholder="例：リハの会場" value="${esc(r.venue || S.venue)}"></label>
    <label>日付<input class="field" id="f-date" type="date" value="${esc(r.date || today())}"></label>
    <label>メモ<textarea class="field" id="f-memo" maxlength="200" placeholder="例：アンプのつまみを動かす前">${esc(r.memo || '')}</textarea></label>
    <button type="button" class="btn-paper" data-act="save-do">${ICON.save}<span>保存する</span></button>
  </div>
</div>`;
  }

  // ---- 家へ持ち帰る ----
  function qrSvg(text) {
    const q = qrcode(0, 'L'); q.addData(text, 'Byte'); q.make();
    const n = q.getModuleCount(), m = 4, size = n + m * 2;
    let d = '';
    for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (q.isDark(r, c)) d += `M${c + m} ${r + m}h1v1h-1z`;
    return `<svg viewBox="0 0 ${size} ${size}" role="img" aria-label="持ち帰るリンクのQRコード" shape-rendering="crispEdges"><rect width="${size}" height="${size}" fill="${C.paper}"/><path d="${d}" fill="${C.ground}"/></svg>`;
  }
  function renderShare() {
    const sh = S.share;
    let qr = '';
    if (sh && sh.url) { try { qr = qrSvg(sh.url); } catch (e) { qr = '<p class="page-text weak">リンクが長すぎてQRコードにできませんでした。リンクのコピーを使ってください。</p>'; } }
    return `<header class="hd"><div class="brand">客席チェック</div>${headerSub('家へ持ち帰る')}<button type="button" class="hd-btn" data-act="back">戻る</button></header>
<div class="page" data-scroll-y>
  <h1 class="page-title">家へ持ち帰る</h1>
  <p class="page-text">このリンクを家で開くと、同じ結果が見られます。録音は入りません（判定と図だけ）。</p>
  ${sh ? `<div class="qr-wrap" data-qr>${qr}</div><p class="link-box" data-link="${esc(sh.url)}"><span class="num">${esc(sh.url.slice(0, 48))}</span><span>…（全体で${sh.url.length}文字）</span></p>` : '<p class="page-text weak">リンクを作っています</p>'}
  <div class="form" style="margin-top:16px"><button type="button" class="btn-paper" data-act="copy"${sh ? '' : ' disabled'}><span>リンクをコピーする</span></button></div>
  ${S.status ? `<p class="page-text" role="status" data-copy-status>${esc(S.status)}</p>` : ''}
</div>`;
  }

  // ---- エラー ----
  function renderError() {
    const code = S.errorCode || 'unknown', t = ERROR_TEXT[code] || ERROR_TEXT.unknown;
    const retry = code === 'insecure' ? '' : '<button type="button" class="btn-paper" data-act="retry"><span>もう一度試す</span></button>';
    return `<header class="hd"><div class="brand">客席チェック</div>${headerSub('マイクを使えません')}<button type="button" class="hd-btn" data-act="list">記録</button></header>
<div class="page err" data-scroll-y data-error="${esc(code)}">
  <div class="err-mark" aria-hidden="true"></div>
  <h1 class="lead">${t.lead}</h1>
  <ol class="err-steps">${t.steps.map((s, i) => `<li><span class="num">${i + 1}</span><span>${esc(s)}</span></li>`).join('')}</ol>
  <div class="form">${retry}<button type="button" class="btn-line" data-act="use-mock"><span>見本の音で使い方を試す</span></button></div>
</div>`;
  }

  // ---- 描いた後：図・カード・入力 ----
  // 選んでいる帯の行が、送れる範囲の外に隠れていたら、見える所まで送る（小さい画面で、注目する行が見えるように）
  function revealSel(smooth = false, el = null) {
    const box = root.querySelector('.res-scroll'); if (!box) return;
    el = el || box.querySelector('.band-row[aria-pressed="true"]'); if (!el) return;
    const b = box.getBoundingClientRect(), r = el.getBoundingClientRect();
    let dy = 0;
    if (r.bottom > b.bottom) dy = r.bottom - b.bottom + 4;
    else if (r.top < b.top) dy = -(b.top - r.top + 4);
    if (!dy) return;
    // 送る量は最小限。結果が出た瞬間の合図に合わせるときは、なめらかに（動きを減らす設定では、すぐに）
    if (smooth && !M.reduced() && typeof box.scrollTo === 'function') box.scrollTo({ top: box.scrollTop + dy, behavior: 'smooth' });
    else box.scrollTop += dy;
  }
  // 見出しの帯の小さな2行は、それぞれ1行に収める。収まらなければ後ろを「…」で詰める（アンプの名前・会場名が長いとき、狭い画面で）
  function fitHeader() {
    fitLead();
    root.querySelectorAll('.hd-sub > span, [data-fit]').forEach((el) => {
      const full = el.dataset.full ?? el.textContent;
      el.dataset.full = full; el.textContent = full; el.removeAttribute('title');
      let t = full;
      while (t.length > 1 && el.scrollHeight > el.clientHeight + 1) { t = t.slice(0, -1); el.textContent = t.replace(/\s+$/, '') + '…'; }
      if (t !== full) el.title = full;
    });
  }
  // アンプの前の見出し：「胴が、」「強い。」は折れない固まり。1行に収まれば1行、収まらなければ「、」の後ろで折る（折れた所に改行を置く）
  function fitLead() {
    root.querySelectorAll('[data-fit-lead]').forEach((h) => {
      h.querySelectorAll('br').forEach((b) => b.remove());
      const ln = [...h.querySelectorAll('.ln')];
      for (let i = 1; i < ln.length; i++) if (ln[i].offsetTop > ln[i - 1].offsetTop + 2) ln[i].before(document.createElement('br'));
    });
  }
  if (typeof window !== 'undefined') {
    window.addEventListener('resize', fitHeader);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(fitHeader).catch(() => {});
  }
  function afterRender() {
    fitHeader();
    const boxes = root.querySelectorAll('[data-graph], [data-illust]');
    if (boxes.length && typeof ResizeObserver !== 'undefined') {
      ro = new ResizeObserver(() => drawGraphs());
      boxes.forEach((b) => ro.observe(b));
    }
    drawGraphs();
    if (S.mode === 'idle') {
      drawMeter(); drawWait();
      const v = root.querySelector('#venue'); if (v) v.addEventListener('input', () => { S.venue = v.value; });
      const n = root.querySelector('#amp-name'); if (n) n.addEventListener('input', () => { S.ampName = n.value; });
    }
    if (S.mode === 'rec') { drawTime(); drawMeter(); drawWave(); }
    // 選んでいる帯の行が隠れていたら送る。アンプの前の結果が出た瞬間は、見出しを読む時間のあと、いちばん違う帯の合図に合わせて送る（playEnterAmp）
    if (S.mode === 'result' && !(isAmpRes(S.res) && S.enter)) revealSel();
    if (S.mode === 'result') { updateListen(true); drawScrubState(); }
  }
  function drawGraphs() {
    root.querySelectorAll('[data-illust]').forEach((box) => drawIllust(box));
    root.querySelectorAll('[data-graph]').forEach((box) => {
      const kind = box.dataset.graph;
      if (kind === 'live') drawLive(box);
      else if (kind === 'amp') drawAmp(box);
      else drawOverlay(box, kind === 'overlay-a');
    });
  }
  // 置き方の絵：箱の大きさが変わったときだけ描き直す（入ってくる動きの途中で作り直さない）
  function drawIllust(box) {
    const W = Math.round(box.clientWidth), H = Math.round(box.clientHeight);
    if (!W || !H) { box.innerHTML = ''; box.dataset.size = ''; return; }     // とても低い画面では絵を省く（css）
    if (box.dataset.size === W + 'x' + H && box.firstElementChild) return;
    box.dataset.size = W + 'x' + H;
    box.innerHTML = illustSvg(box.dataset.illust, W, H);
    box.querySelectorAll('[data-ox]').forEach((e) => { e.style.transformBox = 'view-box'; e.style.transformOrigin = `${e.dataset.ox}px ${e.dataset.oy}px`; });
    if (!inRender) illustDrawn(box);     // 描いている最中（render）なら、afterRenderMotion が動きを決める
  }
  function axisLabels(W, y, fill) {
    let s = '';
    for (const [t, f] of OPEN_STRINGS) s += `<text x="${xOf(f, W).toFixed(1)}" y="${y}" text-anchor="middle" font-family="${NUMF}" font-weight="900" font-size="15" fill="${fill}">${t}</text>`;
    for (const [t, f] of HZ_MARKS) s += `<text x="${xOf(f, W).toFixed(1)}" y="${y}" text-anchor="middle" font-family="${NUMF}" font-weight="700" font-size="13" fill="${fill}">${t}</text>`;
    return s;
  }
  function drawLive(box) {
    box = box || root.querySelector('[data-graph="live"]'); if (!box) return;
    const W = Math.round(box.clientWidth), H = Math.round(box.clientHeight); if (!W || !H) return;
    const labelH = 24, GH = H - labelH;
    let path = box.querySelector('[data-live-path]');
    if (!path || box.dataset.size !== W + 'x' + H) {
      const gid = 'g' + (++uid);
      box.dataset.size = W + 'x' + H;
      const keep = box.querySelector('[data-live-wait]');     // ふれる前の案内は残す
      box.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="いまマイクに聞こえている音の、高さごとの大きさ"><defs><pattern id="${gid}" width="16" height="16" patternUnits="userSpaceOnUse"><path d="M16 0H0V16" fill="none" stroke="${C.grid}" stroke-width="1"/></pattern></defs><rect width="${W}" height="${GH}" fill="url(#${gid})"/><path data-live-path d="" fill="none" stroke="${C.paper}" stroke-width="2"/>${axisLabels(W, H - 6, C.weak)}${marks(W, GH)}</svg>`;
      if (keep) box.appendChild(keep);
      path = box.querySelector('[data-live-path]');
    }
    const spec = S.liveSpec;
    if (!spec) { path.setAttribute('d', ''); return; }
    path.setAttribute('d', 'M' + linePoints(spec, W, topOf(spec), GH).join(' L'));
  }
  // 重ね刷りの図。図そのものは大きさが変わったときだけ描き直す（動きの途中で作り直さない）。
  // 選んだ帯の2本の破線は、描き直さずに横へずらす（updateSelLines）
  function drawOverlay(box, big) {
    const r = S.res; if (!r) return;
    const W = Math.round(box.clientWidth), H = Math.round(box.clientHeight); if (!W || !H) return;
    if (box._res === r && box.dataset.size === W + 'x' + H && box.querySelector('svg')) return;
    box._res = r; box.dataset.size = W + 'x' + H; box.dataset.w = W;
    const id = ++uid, hid = 'h' + id, gid = 'g' + id;
    const floor = big ? 28 : 0, GH = H - floor;   // 図Aは下に目盛りの帯（紙白の地）を残す
    const top = topOf(r.soloSpectrum, r.bandSpectrum);
    const sp = linePoints(r.soloSpectrum, W, top, GH), bp = linePoints(r.bandSpectrum, W, top, GH);
    const area = (pts) => 'M' + pts.join(' L') + ` L${W} ${H} L0 ${H} Z`;
    const b = r.comparison.bands[S.sel];
    const sel = [b.lo, b.hi].map((f, k) => `<path data-sel-line="${k}" d="M0 0 V${H}" stroke="#FFFFFF" stroke-width="1.5" stroke-dasharray="5 4" style="mix-blend-mode:difference;transform:translateX(${xOf(f, W).toFixed(1)}px)"/>`).join('');
    const note = box.querySelector('.over-note');
    box.querySelectorAll('svg').forEach((s) => s.remove());
    box.insertAdjacentHTML('afterbegin', `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="ベース単体とバンド全体の重ね刷り。青がはみ出した所が、ほかの楽器に覆われている量"><defs><pattern id="${hid}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="${C.blueDeep}"/><rect width="2" height="6" fill="${C.blue}"/></pattern><pattern id="${gid}" width="16" height="16" patternUnits="userSpaceOnUse"><path d="M16 0H0V16" fill="none" stroke="${C.grid}" stroke-width="1"/></pattern></defs>
<rect width="${W}" height="${H}" fill="url(#${gid})"/>
<g class="reg-b"><path d="${area(bp)}" fill="url(#${hid})"/><path d="M${bp.join(' L')}" fill="none" stroke="${C.blue}" stroke-width="2"/></g>
<g class="reg-w"><path d="${area(sp)}" fill="${C.paper}"/></g>
${sel}${big ? axisLabels(W, H - 8, C.ground) : ''}${marks(W, H)}</svg>`);
    if (note) box.appendChild(note);
    if (big) drawCards(W);
    if (S.playing.playing && S.playing.bandId) breathe(true);
  }
  // アンプの前の図。比べる相手があれば重ね刷り（紙白＝比べる相手、青＝いま録った音。いま録った音は全体の音量をそろえて描く）。
  // なければ青の1色（いま録った音の形だけ）
  function drawAmp(box) {
    const r = S.res; if (!r || !r.take) return;
    const W = Math.round(box.clientWidth), H = Math.round(box.clientHeight); if (!W || !H) return;
    if (box._res === r && box.dataset.size === W + 'x' + H && box.querySelector('svg')) return;
    box._res = r; box.dataset.size = W + 'x' + H; box.dataset.w = W;
    const id = ++uid, hid = 'h' + id, gid = 'g' + id;
    const shift = r.tone ? r.tone.levelDiffDb : 0;
    const curSp = Array.from(r.take.spectrum || [], (v) => v - shift), refSp = r.tone && r.ref ? r.ref.spectrum : null;
    const top = topOf(curSp, refSp);
    const cp = linePoints(curSp, W, top, H), rp = refSp ? linePoints(refSp, W, top, H) : null;
    const area = (pts) => 'M' + pts.join(' L') + ` L${W} ${H} L0 ${H} Z`;
    const b = selBand(r);
    const sel = [b.lo, b.hi].map((f, k) => `<path data-sel-line="${k}" d="M0 0 V${H}" stroke="#FFFFFF" stroke-width="1.5" stroke-dasharray="5 4" style="mix-blend-mode:difference;transform:translateX(${xOf(f, W).toFixed(1)}px)"/>`).join('');
    const label = rp ? '比べる相手（紙白）と、いま録った音（青）の重ね刷り。全体の音量をそろえて描いている' : 'いま録った音の、高さごとの大きさ';
    box.querySelectorAll('svg').forEach((x) => x.remove());
    box.insertAdjacentHTML('afterbegin', `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${label}"><defs><pattern id="${hid}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="${C.blueDeep}"/><rect width="2" height="6" fill="${C.blue}"/></pattern><pattern id="${gid}" width="16" height="16" patternUnits="userSpaceOnUse"><path d="M16 0H0V16" fill="none" stroke="${C.grid}" stroke-width="1"/></pattern></defs>
<rect width="${W}" height="${H}" fill="url(#${gid})"/>
<g class="reg-b"><path d="${area(cp)}" fill="url(#${hid})"/><path d="M${cp.join(' L')}" fill="none" stroke="${C.blue}" stroke-width="2"/></g>
${rp ? `<g class="reg-w"><path d="${area(rp)}" fill="${C.paper}"/></g><g class="reg-l"><path d="M${cp.join(' L')}" fill="none" stroke="${C.blue}" stroke-width="2"/></g>` : ''}
${sel}${marks(W, H)}</svg>`);
    if (S.playing.playing && S.playing.bandId) breathe(true);
  }
  function updateSelLines() {
    const b = selBand(S.res);
    root.querySelectorAll('[data-graph^=overlay], [data-graph=amp]').forEach((box) => {
      const W = +box.dataset.w; if (!W) return;
      box.querySelectorAll('[data-sel-line]').forEach((l) => { l.style.transform = `translateX(${xOf(+l.dataset.selLine ? b.hi : b.lo, W).toFixed(1)}px)`; });
    });
  }
  function drawCards(W) {
    const el = root.querySelector('[data-cards]'); if (!el) return;
    const cmp = S.res.comparison;
    // 帯の横位置を図に合わせる。押す所は 44px 以上にしたいので、狭い帯は広げて右へ送る
    let x = xOf(BANDS[0].lo, W);
    const html = cmp.bands.map((b, i) => {
      const w0 = xOf(b.hi, W) - xOf(b.lo, W);
      const left = Math.max(x, xOf(b.lo, W)), w = Math.max(44, w0 - (left - xOf(b.lo, W)));
      x = left + w;
      return `<div class="card" style="left:${left.toFixed(1)}px;width:${w.toFixed(1)}px;padding:0 1px"><button type="button" aria-pressed="${i === S.sel}" data-act="sel" data-i="${i}" data-verdict="${b.verdict}" aria-label="${esc(b.name)} ${b.lo}から${b.hi}ヘルツ ${VERDICT_WORD[b.verdict]}">${chipFill(b.verdict)}<span data-kanji>${VERDICT_KANJI[b.verdict]}</span></button><div class="cn${i === S.sel ? ' sel' : ''}">${esc(b.name)}</div><div class="cr">${hzText(b.lo)}–${hzText(b.hi)}</div></div>`;
    }).join('');
    // 枠がすべっている途中で描き直すとき（図の大きさが変わったなど）は、いまの位置から続けてすべらせる
    const of = el.querySelector('.card-frame');
    const moving = of && of.getAnimations().length ? of.getBoundingClientRect() : null;
    el.innerHTML = html + '<i class="card-frame" aria-hidden="true"></i>';
    placeFrame(!!moving, moving);
  }
  // 選んだ札の枠。animate のときは、いまの位置と幅から新しい札へすべらせる（FLIP）
  function placeFrame(animate, from) {
    const el = root.querySelector('[data-cards]'), f = el && el.querySelector('.card-frame'); if (!f) return null;
    const btn = el.querySelectorAll('.card button')[S.sel]; if (!btn) return null;
    const cr = el.getBoundingClientRect(), br = btn.getBoundingClientRect();
    const left = br.left - cr.left - 4, width = br.width + 8;
    const was = animate ? (from || f.getBoundingClientRect()) : null;
    f.style.left = left.toFixed(1) + 'px'; f.style.width = width.toFixed(1) + 'px';
    if (!was || !was.width) return null;
    const dx = was.left - (cr.left + left), sx = was.width / width;
    return M.anim(f, [{ transform: `translateX(${dx.toFixed(1)}px) scaleX(${sx.toFixed(3)})` }, { transform: 'none' }], { dur: M.ms('slide'), easing: 'in-out' });
  }
  function drawWait() {
    const w = root.querySelector('[data-live-wait]'); if (!w) return;
    const wait = micWaiting();
    if (w.hidden !== wait) return;
    if (wait) { w.hidden = false; return; }
    // 案内は、消えるときにふわっと消える（その間も下の図は動いている）
    if (w._fading) return;
    w._fading = true;
    const a = M.anim(w, [{ opacity: 1 }, { opacity: 0 }], { dur: M.ms('fade') });
    const done = () => { w._fading = false; w.hidden = !micWaiting(); };
    if (a) a.finished.then(done, done); else done();
  }
  function drawMeter() {
    const m = root.querySelector('.meter'); if (!m) return;
    const lv = micWaiting() ? null : S.level, n = m.children.length;
    const on = lv ? Math.max(0, Math.min(n, Math.round(((lv.rmsDb - METER_FLOOR_DB) / -METER_FLOOR_DB) * n))) : 0;
    for (let i = 0; i < n; i++) m.children[i].classList.toggle('on', i < on);
    const w = root.querySelector('[data-meter-word]');
    if (w) w.textContent = !lv ? '—' : lv.clipping ? '大きすぎる' : lv.rmsDb < METER_QUIET_DB ? '小さい' : 'ちょうどいい';
  }
  function drawWave() {
    const w = root.querySelector('[data-wave]'); if (!w) return;
    if (w.children.length !== 44) { let s = ''; for (let i = 0; i < 44; i++) s += '<i style="height:2px"></i>'; w.innerHTML = s; }
    const off = 44 - S.wave.length;
    for (let i = 0; i < 44; i++) {
      const v = i >= off ? S.wave[i - off] : null;
      const h = v === null ? 0.02 : Math.max(0.06, Math.min(1, (v - METER_FLOOR_DB) / -METER_FLOOR_DB));
      w.children[i].style.height = (h * 100).toFixed(0) + '%';
    }
  }
  function drawTime() {
    const t = root.querySelector('[data-time]'); if (!t || !S.engine) return;
    t.textContent = mmss(Math.floor(S.engine.elapsed()));
  }
  function drawClip() {
    root.classList.toggle('clipping', S.clipping);
    const r = root.querySelector('[data-recbg]'); if (r) r.setAttribute('fill', S.clipping ? `url(#${r.dataset.pid})` : C.red);
    const t = root.querySelector('[data-clip-text]'); if (t) t.textContent = S.clipping ? 'いま音が割れている。スマホをスピーカーから離す。' : '割れると、画面がこのしま模様になる。';
    const b = root.querySelector('.brand'); if (b) b.textContent = S.clipping ? '音割れ' : '録音中';
  }
  // 「聴く」の2つのボタンを、その場で書き換える（作り直さない。文字が変わったら入れ替わる動き）。
  // 帯だけ聴いている間は、図の破線がゆっくり脈打つ
  function updateListen(fresh) {
    const l = root.querySelector('[data-listen]'); if (!l || !S.res || !S.res.takes) { breathe(false); return; }
    const L = listenState(S.res);
    const bb = l.querySelector('[data-act=play-band]'), ab = l.querySelector('[data-act=play-all]');
    const allLabel = L.allPlaying ? '止める' : '全体を聴く';
    l.dataset.playing = playingAttr(); l.dataset.kind = S.listenKind;
    for (const [btn, inner, label] of [[bb, L.bandInner, L.bandLabel], [ab, L.allInner, allLabel]]) {
      if (fresh || btn.textContent === label) continue;
      btn.querySelectorAll('.pulse-ring').forEach((x) => x.remove());
      btn.innerHTML = inner;
      M.swapIn(btn.querySelector('span'));
    }
    // 再生の位置は、時間のバーの線で示す（ボタンの下の線は二重になるのでなくした）
    if (S.playing.playing) runHead();
    breathe(L.bandPlaying);
  }
  // 帯だけ聴いている間だけ、図の上の破線をゆっくり脈打たせる
  let breaths = [];
  function breathe(on) {
    breaths = breaths.filter((a) => { const keep = on && a.effect && a.effect.target && a.effect.target.isConnected; if (!keep) a.cancel(); return keep; });
    if (!on) return;
    root.querySelectorAll('[data-sel-line]').forEach((l) => {
      if (breaths.some((a) => a.effect.target === l)) return;
      const a = M.anim(l, [{ opacity: 1 }, { opacity: 0.3 }], { dur: M.ms('breathe'), easing: 'in-out', iterations: Infinity, direction: 'alternate' });
      if (a) breaths.push(a);
    });
  }

  // ---- 時間のバー（聴く場所を選ぶ・同じ所をくり返す） ----
  // 位置とくり返しの範囲は録音ごとに覚える（録り直すと録音が新しくなるので、位置と範囲も消える）
  const scrubMem = new WeakMap(), envMem = new WeakMap();
  function scrubOf(take) { let m = scrubMem.get(take); if (!m) { m = { pos: 0, loop: null }; scrubMem.set(take, m); } return m; }
  function curTake() { const r = S.res; return r && r.takes ? r.takes[S.listenKind] || null : null; }
  const takeDur = (t) => t.pcm.length / t.sampleRate;
  // 試験と読み上げのため：いま鳴っている音（帯の id／all／空）
  function playingAttr() { const p = S.playing; return p && p.playing ? (p.bandId || 'all') : ''; }
  // その録音がいま鳴っている・準備中か。そのときの鳴らし方（帯の id か null）
  function activeStyle(take) {
    if (S.nowTake !== take) return { on: false, playing: false, bandId: null };
    if (S.playWait) return { on: true, playing: false, bandId: S.playWait.bandId || null };
    if (S.playing.playing) return { on: true, playing: true, bandId: S.playing.bandId || null };
    return { on: false, playing: false, bandId: null };
  }
  // 選んでいる録音を、覚えている位置・範囲から鳴らす。bandId があればその帯だけ
  async function startPlay(bandId) {
    const take = curTake(); if (!take) return;
    if (!S.engine && !(await ensureEngine())) return;      // engine があれば待たずに進む（表示をこの場で「切り替え中」にするため）
    const st = scrubOf(take), dur = takeDur(take);
    if (st.pos >= dur - 0.05) st.pos = st.loop ? st.loop.start : 0;
    S.lastStyle = bandId ? 'band' : 'all';
    const wait = { bandId: bandId || null };
    S.playWait = wait; S.nowTake = take;
    S.playing = { playing: false, kind: null, bandId: null };     // 前の音は engine が知らせずに止める。表示もここで止めた形にする
    // 「準備中」の表示は、すぐ鳴らせなかったときだけ（控えのある帯や全体は、描く前に鳴り始める）
    requestAnimationFrame(() => { if (S.playWait === wait && S.mode === 'result') updateListen(); });
    placeHead();
    const opts = { offset: st.pos, loop: st.loop ? { start: st.loop.start, end: st.loop.end } : null };
    if (bandId) opts.bandId = bandId;
    try {
      // アンプの前の聴き比べ：2つの音量をそろえて鳴らす（差は levelDiffDb だけ補う。小さい方を割れない所まで先に上げ、足りない分だけ大きい方を下げる＝matchGains）。
      // 帯だけのときは、2つの録音で補う量を同じにする（小さい方の補う量。帯の大きさの違いが残る）
      const r = S.res;
      if (isAmpRes(r) && r.tone && r.takes && r.takes.cur && r.takes.ref) {
        let pRef = peakOf(r.takes.ref), pCur = peakOf(r.takes.cur);
        if (bandId && typeof S.engine.bandInfo === 'function') {
          const [a, b] = await Promise.all([S.engine.bandInfo(r.takes.ref, bandId), S.engine.bandInfo(r.takes.cur, bandId)]);
          if (S.playWait !== wait) return;          // 準備している間に止められた・別の音に変わった
          const G = Math.max(1e-6, Math.min(a.gain, b.gain));
          opts.bandGainDb = 20 * Math.log10(G);
          pRef = a.peak * G; pCur = b.peak * G;
        }
        const g = matchGains(r.tone.levelDiffDb, pRef, pCur);
        opts.gainDb = S.listenKind === 'ref' ? g.ref : g.cur;
      }
      const l = root.querySelector('[data-listen]');
      if (l) { l.dataset.gainDb = Number.isFinite(opts.gainDb) ? opts.gainDb.toFixed(2) : ''; l.dataset.bandGainDb = Number.isFinite(opts.bandGainDb) ? opts.bandGainDb.toFixed(2) : ''; }
      await S.engine.play(take, opts);
    }
    catch (e) { console.warn(e); }
    finally { if (S.playWait === wait) { S.playWait = null; if (!S.playing.playing && S.nowTake === take) S.nowTake = null; if (S.mode === 'result') updateListen(); } }
  }
  // 聴き比べの音量合わせ：2つの差を必ず levelDiffDb（L ＝ いま録った音 − 比べる相手）だけ補う。
  // 小さい方を割れない所（ピーク MATCH_PEAK）まで上げる方を先に使い、足りない分だけ大きい方を下げる（2つとも小さく鳴らないように）
  const MATCH_PEAK = 0.88, peakMem = new WeakMap();
  function peakOf(take) {
    let p = peakMem.get(take); if (p !== undefined) return p;
    p = 0; const x = take.pcm; for (let i = 0; i < x.length; i++) { const a = x[i] < 0 ? -x[i] : x[i]; if (a > p) p = a; }
    peakMem.set(take, p); return p;
  }
  function matchGains(L, pRef, pCur) {
    const need = Math.abs(L), quietIsRef = L > 0, pq = quietIsRef ? pRef : pCur;
    const room = pq > 0 ? Math.max(0, 20 * Math.log10(MATCH_PEAK / pq)) : need;
    const up = Math.min(need, room), down = need - up;
    return quietIsRef ? { ref: up, cur: -down } : { ref: -down, cur: up };
  }
  // 音の大きさの形：棒の数ぶんの RMS（dB）を、録音ごとに1回だけ計算して控える
  function envelope(take) {
    let e = envMem.get(take); if (e) return e;
    const t0 = performance.now();
    const x = take.pcm, n = x.length, out = new Float32Array(SCRUB_BARS), db = new Float32Array(SCRUB_BARS);
    let top = -200;
    for (let b = 0; b < SCRUB_BARS; b++) {
      const i0 = Math.floor(b * n / SCRUB_BARS), i1 = Math.max(i0 + 1, Math.floor((b + 1) * n / SCRUB_BARS));
      let sq = 0;
      for (let i = i0; i < i1 && i < n; i++) { const v = x[i]; sq += v * v; }
      db[b] = 10 * Math.log10(Math.max(sq / (i1 - i0), 1e-20));
      if (db[b] > top) top = db[b];
    }
    // いちばん大きい所を1として、そこから SCRUB_FLOOR_DB 下までを高さにする（見た目のための値。画面に数字は出さない）
    for (let b = 0; b < SCRUB_BARS; b++) out[b] = Math.max(0.06, Math.min(1, (db[b] - (top - SCRUB_FLOOR_DB)) / SCRUB_FLOOR_DB));
    envMem.set(take, out);
    try { performance.measure('brd-scrub-env', { start: t0, end: performance.now() }); } catch (err) { /* なくてもよい */ }
    return out;
  }
  function barsPath(env) {
    let d = '';
    for (let i = 0; i < env.length; i++) { const h = env[i] * 100, y = (100 - h) / 2; d += `M${(i + 0.18).toFixed(2)} ${y.toFixed(1)}h0.64v${h.toFixed(1)}h-0.64z`; }
    return d;
  }
  function scrubInner(take) {
    // 色：客席は 紙白＝単体・青＝バンド、アンプの前は 紙白＝比べる相手・青＝いま録った音
    const amp = isAmpRes(S.res), env = envelope(take), d = barsPath(env), dur = takeDur(take);
    const k = amp ? (S.listenKind === 'ref' ? 'solo' : 'band') : (take.kind === 'solo' ? 'solo' : 'band');
    const who = amp ? (S.listenKind === 'ref' ? '比べる相手' : 'いま録った音') : (k === 'solo' ? 'ベース単体' : 'バンド全体');
    const svg = (cls) => `<svg class="${cls}" viewBox="0 0 ${SCRUB_BARS} 100" preserveAspectRatio="none" aria-hidden="true"><path d="${d}" fill="currentColor"/></svg>`;
    return `<div class="scrub-row">
    <span class="num scrub-t">0:00</span>
    <div class="scrub-bar k-${k}" data-scrub-bar role="slider" tabindex="0" aria-label="${who}の聴く場所。押すとそこから鳴り、なぞるとその範囲をくり返す" aria-valuemin="0" aria-valuemax="${dur.toFixed(1)}" aria-valuenow="0" aria-valuetext="0:00">
      ${svg('sb-dim')}${svg('sb-on')}<i class="scrub-sel" aria-hidden="true" hidden></i><i class="scrub-ph" aria-hidden="true"></i>
    </div>
    <span class="num scrub-t">${mmss(dur)}</span>
  </div>
  <div class="scrub-foot" data-scrub-foot></div>`;
  }
  function scrubHtml() {
    const take = curTake(); if (!take) return '';
    return `<div class="scrub" data-scrub>${scrubInner(take)}</div>`;
  }
  // バーを、選んでいる録音の物に描き替える（タブを変えたとき）
  function drawScrub() {
    const box = root.querySelector('[data-scrub]'), take = curTake(); if (!box || !take) return;
    box.innerHTML = scrubInner(take);
    drawScrubState();
  }
  // 範囲（棒を濃く・外を薄く・枠）と、下の1行。range があればそれを仮の範囲として出す（なぞっている途中）
  let footKey = null;
  function drawScrubState(range) {
    const bar = root.querySelector('[data-scrub-bar]'), take = curTake(); if (!bar || !take) return;
    const st = scrubOf(take), dur = takeDur(take), L = range || st.loop;
    const on = bar.querySelector('.sb-on'), sel = bar.querySelector('.scrub-sel');
    const wasShown = !sel.hidden;
    if (L) {
      const a = (L.start / dur) * 100, b = (L.end / dur) * 100;
      on.style.clipPath = `inset(0 ${(100 - b).toFixed(2)}% 0 ${a.toFixed(2)}%)`;
      sel.style.left = a.toFixed(2) + '%'; sel.style.width = Math.max(0, b - a).toFixed(2) + '%';
      sel.hidden = false;
      if (!wasShown && !range) M.anim(sel, [{ opacity: 0 }, { opacity: 1 }], { dur: M.ms('fade') });
    } else { on.style.clipPath = ''; sel.hidden = true; }
    bar.classList.toggle('looped', !!L);
    // 下の1行：範囲がなければ使い方、あれば「◯–◯ をくり返し中」と「くり返しをやめる」
    const foot = root.querySelector('[data-scrub-foot]');
    const key = st.loop ? `${loopLabel(st.loop)}${loopPlaying(take) ? '' : '|止'}` : '';
    if (foot && (foot.dataset.key !== key || !foot.firstChild)) {
      const first = !foot.firstChild;
      foot.dataset.key = key;
      foot.innerHTML = st.loop
        ? `<p class="scrub-msg on" data-loop-line><span class="num">${loopLabel(st.loop)}</span> ${loopWord(take)}</p><button type="button" class="btn-line" data-act="loop-off">くり返しをやめる</button>`
        : '<p class="scrub-msg">押すとそこから鳴る。なぞると範囲をくり返す。</p>';
      if (footKey !== null && footKey !== key) M.anim(foot, [{ opacity: 0 }, { opacity: 1 }], { dur: M.ms('fade') });
      if (!first || !(isAmpRes(S.res) && S.enter)) revealSel();       // 行の高さが変わって、選んでいる帯の行が隠れたら、見える所まで送る（アンプの前の結果が出た瞬間は、合図に合わせて送る）
    }
    footKey = key;
    placeHead();
  }
  // 範囲の表示：始まりは切り捨て、終わりは切り上げ（「0:03–0:03」のように同じ数字にならないように）
  function loopLabel(L) { return `${mmss(Math.floor(L.start))}–${mmss(Math.max(Math.floor(L.start) + 1, Math.ceil(L.end)))}`; }
  // 鳴っている間だけ「くり返し中」。止まっている間は「くり返す範囲」
  function loopPlaying(take) { return !!(S.playing && S.playing.playing && S.nowTake === take); }
  function loopWord(take) { return loopPlaying(take) ? 'をくり返し中' : 'がくり返す範囲'; }
  // 再生位置の線（transform で動かす）。鳴っていないときは覚えている位置に置く
  function placeHead() {
    const bar = root.querySelector('[data-scrub-bar]'), take = curTake(); if (!bar || !take) return;
    const ph = bar.querySelector('.scrub-ph'); if (!ph) return;
    const dur = takeDur(take), pos = Math.max(0, Math.min(dur, scrubOf(take).pos || 0)), W = bar.clientWidth;
    ph.style.transform = `translateX(${((pos / dur) * W).toFixed(1)}px)`;      // 幅が変わったら置き直す（下の resize）
    bar.setAttribute('aria-valuenow', pos.toFixed(1));
    const st = scrubOf(take);
    const txt = `${mmss(Math.floor(pos))} / ${mmss(dur)}` + (st.loop ? `、${loopLabel(st.loop)} ${loopWord(take)}` : '');
    if (bar.getAttribute('aria-valuetext') !== txt) bar.setAttribute('aria-valuetext', txt);
  }
  // ウィンドウの大きさや画面の向きが変わったら、線を新しい幅で置き直す（止めている間に古い位置のまま残らないように）
  if (typeof window !== 'undefined') window.addEventListener('resize', () => { if (S.mode === 'result') placeHead(); });
  // 鳴っている間は、毎フレーム engine.position() を読んで線を動かす（動きを減らす設定でも動かす。情報なので）
  let headRaf = 0;
  function runHead() {
    if (headRaf) return;
    const step = () => {
      headRaf = 0;
      if (S.mode !== 'result' || !S.playing.playing || !S.engine || typeof S.engine.position !== 'function') { placeHead(); return; }
      const p = S.engine.position();
      if (p !== null && p !== undefined && S.nowTake) scrubOf(S.nowTake).pos = p;
      placeHead();
      headRaf = requestAnimationFrame(step);
    };
    headRaf = requestAnimationFrame(step);
  }
  // 押す（その場所へ移る）。鳴っていればそこから続け、鳴っていなければ最後に使った鳴らし方で鳴らす
  function seekTo(t, { silent = false } = {}) {
    const take = curTake(); if (!take) return;
    const st = scrubOf(take), dur = takeDur(take);
    t = Math.max(0, Math.min(Math.max(0, dur - 0.5), t));       // 右端を押したら、最後の 0.5 秒から（頭に戻さない）
    if (st.loop && (t < st.loop.start || t >= st.loop.end)) st.loop = null;     // 範囲の外を押したら、範囲を消してそこから
    st.pos = t;
    drawScrubState();
    const a = activeStyle(take);
    if (a.on) return startPlay(a.bandId);
    if (silent) return;
    return startPlay(S.lastStyle === 'all' ? null : selBand(S.res).id);
  }
  // なぞった範囲をくり返す
  function loopRange(t0, t1) {
    const take = curTake(); if (!take) return;
    const st = scrubOf(take), dur = takeDur(take);
    const a = Math.max(0, Math.min(t0, t1)), b = Math.min(dur, Math.max(t0, t1));
    if (b - a < LOOP_MIN) return seekTo(t0);           // 短すぎる範囲は「押す」として扱う
    st.loop = { start: a, end: b }; st.pos = a;
    drawScrubState();
    const act0 = activeStyle(take);
    return startPlay(act0.on ? act0.bandId : (S.lastStyle === 'all' ? null : selBand(S.res).id));
  }
  // 指・マウスで動かす：setPointerCapture、2本目の指は無視、8px 以上動いたら「なぞる」
  let drag = null;
  const timeAt = (bar, x) => { const r = bar.getBoundingClientRect(), take = curTake(); return Math.max(0, Math.min(1, (x - r.left) / Math.max(1, r.width))) * takeDur(take); };
  root.addEventListener('pointerdown', (ev) => {
    const bar = ev.target.closest && ev.target.closest('[data-scrub-bar]');
    if (!bar || !root.contains(bar) || drag || !ev.isPrimary || (ev.pointerType === 'mouse' && ev.button !== 0)) return;
    try { bar.setPointerCapture(ev.pointerId); } catch (e) { /* なくてもよい */ }
    drag = { id: ev.pointerId, bar, x0: ev.clientX, moved: false };
  });
  root.addEventListener('pointermove', (ev) => {
    if (!drag || ev.pointerId !== drag.id) return;
    if (!drag.moved && Math.abs(ev.clientX - drag.x0) >= DRAG_PX) drag.moved = true;
    if (drag.moved && drag.bar.isConnected) { const a = timeAt(drag.bar, drag.x0), b = timeAt(drag.bar, ev.clientX); drawScrubState({ start: Math.min(a, b), end: Math.max(a, b) }); }
  });
  const endDrag = (ev, commit) => {
    if (!drag || ev.pointerId !== drag.id) return;
    const d = drag; drag = null;
    if (!d.bar.isConnected || S.mode !== 'result') return;
    if (!commit) { drawScrubState(); return; }
    const t0 = timeAt(d.bar, d.x0);
    if (d.moved) loopRange(t0, timeAt(d.bar, ev.clientX)); else seekTo(t0);
  };
  root.addEventListener('pointerup', (ev) => endDrag(ev, true));
  root.addEventListener('pointercancel', (ev) => endDrag(ev, false));
  root.addEventListener('lostpointercapture', (ev) => { if (drag && ev.pointerId === drag.id) endDrag(ev, false); });
  // キーボード：左右の矢印で1秒ずつ（鳴っていれば、そこから続ける）
  root.addEventListener('keydown', (ev) => {
    const bar = ev.target.closest && ev.target.closest('[data-scrub-bar]'); if (!bar) return;
    const take = curTake(); if (!take) return;
    const step = ev.key === 'ArrowRight' || ev.key === 'ArrowUp' ? 1 : ev.key === 'ArrowLeft' || ev.key === 'ArrowDown' ? -1 : 0;
    if (!step) return;
    ev.preventDefault();
    const a = activeStyle(take), st = scrubOf(take);
    if (a.playing && typeof S.engine.position === 'function') { const p = S.engine.position(); if (p !== null && p !== undefined) st.pos = p; }
    seekTo(st.pos + step, { silent: true });
  });

  // ---- 動き（決まりは js/motion.js の先頭） ----
  // 描いた直後に、その場面の動きを付ける
  function afterRenderMotion(modeChanged, prevMode) {
    const m = S.mode;
    if (m === 'idle') illustMotion(modeChanged, prevMode);
    // 注意の1行・知らせは、新しく出たものだけ 4px 下から出す
    const notes = new Set();
    root.querySelectorAll('.note, .status, [role=status]').forEach((n) => {
      const k = n.textContent; notes.add(k);
      if (!shownNotes.has(k)) M.rise(n, { y: 4, dur: M.ms('fade') });
    });
    shownNotes = notes;
    if (m === 'result') {
      if (S.enter) { S.enter = false; playEnter(S.enterDelay || 0); }
      else if (modeChanged) M.rise(root.querySelector('.res-scroll'), { y: 12 });
      return;
    }
    S.prevComparison = null; S.prevTone = null;
    if (m === 'idle' && S.cue === 'solo-done') { S.cue = null; playSoloDone(S.enterDelay || 0); }
    if (m === 'list' || m === 'pick' || m === 'save' || m === 'share' || m === 'error') {
      const now = performance.now();
      // ページが出る途中で中身だけ描き直したとき（持ち帰るのリンクができたなど）は、続きから動かす
      const since = modeChanged ? 0 : now - pageT0;
      if (modeChanged) pageT0 = now;
      if (modeChanged || since < M.ms('enter') + 8 * M.ms('stagger-item')) pageIn(since);
      if (m === 'list' && S.confirmDel && S.confirmDel !== lastConfirm) {
        M.anim(root.querySelector('.confirm'), [{ opacity: 0, transform: 'translateY(-4px)' }, { opacity: 1, transform: 'none' }], { dur: M.ms('fade') });
      }
      lastConfirm = S.confirmDel;
    }
  }
  // 置き方の絵の動き（入ったとき・タブを切り替えたときに1回だけ。くり返さない）：
  // ①場面がふわっと出る → ②スマホが位置へすべって入る → ③寸法線（客席は床の目盛り）が伸びる → ④音の波が2〜3本、順に出て、薄く残る。
  // 録音から戻ったときは動かさない（同じ画面を見たばかりなので）。動きの途中で画面を描き直したときは、続きから動かす
  const IL = { swapLead: 100, total: 1300 };
  let ilT0 = -1e9, ilKind = null, ilSwap = false;
  let ilPending = false;
  function illustMotion(modeChanged, prevMode) {
    const box = root.querySelector('[data-illust]');
    const sw = S.illustSwap; S.illustSwap = null;
    if (!box) return;
    if (!box.firstElementChild) {     // 箱の大きさがまだ決まっていない（読み込みの途中など）：描けたときに始める（illustDrawn）
      ilPending = !!sw || (modeChanged && prevMode !== 'rec');
      return;
    }
    ilPending = false;
    const now = performance.now();
    if (sw) {
      ilT0 = now; ilKind = S.place; ilSwap = !!sw.old;
      if (sw.old) swapIllust(box, sw.old, sw.dir);
      playIllust(box, { delay: ilSwap ? IL.swapLead : 0, skipScene: ilSwap });
      return;
    }
    if (modeChanged) {
      if (prevMode === 'rec') return;
      ilT0 = now; ilKind = S.place; ilSwap = false;
      playIllust(box, {});
      return;
    }
    if (ilKind === S.place && now - ilT0 < IL.total) playIllust(box, { delay: ilSwap ? IL.swapLead : 0, skipScene: ilSwap, since: now - ilT0 });
  }
  // 絵を描き直したとき（箱の大きさが決まった・変わった）：待っていた入りの動きを始めるか、動きの途中なら続きから動かす
  function illustDrawn(box) {
    if (S.mode !== 'idle') return;
    const now = performance.now();
    if (ilPending) { ilPending = false; ilT0 = now; ilKind = S.place; ilSwap = false; playIllust(box, {}); return; }
    if (ilKind === S.place && now - ilT0 < IL.total) playIllust(box, { delay: ilSwap ? IL.swapLead : 0, skipScene: ilSwap, since: now - ilT0 });
  }
  function playIllust(box, { delay = 0, since = 0, skipScene = false } = {}) {
    const svg = box.querySelector('svg:not(.il-old)'); if (!svg) return;
    const q = (s) => svg.querySelector(s);
    const go = (el, frames, o) => { const a = M.anim(el, frames, o); if (a && since) a.currentTime = since; return a; };
    if (!skipScene) {
      go(q('.il-scene'), [{ opacity: 0, transform: 'translateY(4px)' }, { opacity: 1, transform: 'none' }], { dur: 250, delay });
      go(q('.il-labels'), [{ opacity: 0 }, { opacity: 1 }], { dur: 250, delay: delay + 350 });
    }
    go(q('.il-phone'), [{ opacity: 0, transform: 'translateX(28px)' }, { opacity: 1, transform: 'none' }], { dur: 350, delay: delay + 150, easing: 'out' });
    go(q('.il-dim'), [{ opacity: 0, transform: 'scaleX(0)' }, { opacity: 1, transform: 'none' }], { dur: 300, delay: delay + 450, easing: 'out' });
    svg.querySelectorAll('.il-wave').forEach((w) => {
      const i = +w.dataset.i;
      go(w, [{ opacity: 0, transform: 'scale(0.8)' }, { opacity: 1, transform: 'scale(1)', offset: 0.55 }, { opacity: 0.5, transform: 'none' }], { dur: 320, delay: delay + 700 + i * 70, easing: 'out' });
    });
  }
  // タブを切り替えたとき：前の絵は選んだタブの向きへ送り出され、新しい絵が反対から入る
  function swapIllust(box, old, dir) {
    const W = box.clientWidth, svg = box.firstElementChild, d = M.ms('illust-swap');
    old.classList.add('il-old'); old.removeAttribute('data-kind');
    box.appendChild(old);
    old.style.transform = `translateX(${-dir * W}px)`;          // 動き終わったあとも外にいる（すぐ外す）
    const a = M.anim(old, [{ opacity: 1, transform: 'translateX(0px)' }, { opacity: 1, transform: `translateX(${-dir * W}px)` }], { dur: d, easing: 'in-out' });
    M.anim(svg, [{ opacity: 1, transform: `translateX(${dir * W}px)` }, { opacity: 1, transform: 'translateX(0px)' }], { dur: d, easing: 'in-out' });
    const done = () => old.remove();
    if (!a) done(); else a.finished.then(done, done);
  }
  function pageIn(since) {
    const set = (a) => { if (a && since) a.currentTime = since; };
    if (S.mode === 'list' || S.mode === 'pick') {
      set(M.rise(root.querySelector('.page-title'), { y: 12 }));
      root.querySelectorAll('.items > .item').forEach((it, i) => { if (i < 8) set(M.rise(it, { y: 12, delay: (i + 1) * M.ms('stagger-item') })); });
    } else set(M.rise(root.querySelector('.page'), { y: 12 }));
  }
  // 単体を録り終えて戻ったとき：手順1の「済み」が判を押すように出て、見出しとボタンの数字が入れ替わる
  function playSoloDone(d) {
    root.querySelectorAll('.lead .ln').forEach((ln, i) => M.rise(ln, { y: 12, dur: M.ms('head'), delay: d + i * 60 }));
    M.anim(root.querySelector('.step.done .s'), [{ opacity: 0, transform: 'scale(0.94)' }, { opacity: 1, transform: 'none' }], { dur: M.ms('sel'), delay: d + 120 });
    M.swapIn(root.querySelector('[data-step-n]'), { y: 16, dur: M.ms('head'), delay: d + 60 });
  }

  // 結果が出た瞬間：見る順番を動きで案内する（見出し → 図 → 帯ごとの値 → 次はここ）。途中でも操作できる
  function playEnter(d0) {
    if (isAmpRes(S.res)) return playEnterAmp(d0);
    const r = S.res, cmp = r.comparison, prev = S.prevComparison && S.prevComparison.bands.length === cmp.bands.length ? S.prevComparison : null;
    S.prevComparison = null;
    const T = M.ms, stag = T('stagger-row');
    // 1. 見出し（2行を60msずらす）と、その下の1文
    root.querySelectorAll('.res-scroll .lead .ln').forEach((ln, i) => M.rise(ln, { y: 16, dur: T('head'), delay: d0 + i * 60 }));
    root.querySelectorAll('.res-scroll .lead-sub, .res-scroll .try').forEach((e, i) => M.rise(e, { y: 8, dur: T('head'), delay: d0 + 120 + i * 40 }));
    M.rise(root.querySelector('.res-scroll .src-tabs'), { y: 0, dur: T('head'), delay: d0 + 150 });
    // 2. 重ね刷りの図：紙白の版が先に出て、青の版が左から右へ刷られる（少しずれた所から合う）
    const box = root.querySelector('[data-graph^=overlay]');
    if (box) {
      M.anim(box.querySelector('.reg-w'), [{ opacity: 0, clipPath: 'inset(100% 0 0 0)' }, { opacity: 1, clipPath: 'inset(0 0 0 0)' }], { dur: T('paper'), delay: d0 + 100 });
      M.anim(box.querySelector('.reg-b'), [{ opacity: 1, clipPath: 'inset(0 100% 0 0)', transform: 'translate(5px, -3px)' }, { opacity: 1, clipPath: 'inset(0 0% 0 0)', transform: 'none' }], { dur: T('print'), delay: d0 + 250, easing: 'in-out' });
      box.querySelectorAll('[data-sel-line]').forEach((l) => M.anim(l, [{ opacity: 0 }, { opacity: 1 }], { dur: T('fade'), delay: d0 + 250 }));
    }
    // 時間の割り振り（朱が引き始めてから）：見出し 0〜360ms／図 100〜750ms／行 300〜1000ms／印 750〜950ms／脈 900〜1200ms
    const rowsAt = d0 + 300, selAt = rowsAt + 4 * stag + 250, pulseAt = selAt + T('sel') - 50;
    // 3. 帯の行：バーが前の値（はじめは0）から伸び、dB の数字が数え上がる。判定の言葉が変わった行は合図を出す
    const rows = root.querySelectorAll('.band-row');
    rows.forEach((row, i) => {
      const b = cmp.bands[i], pb = prev && prev.bands[i], dl = rowsAt + i * stag;
      M.rise(row, { y: 6, dur: T('enter'), delay: dl });
      const fromShare = pb ? pb.share : 1, fromGap = pb ? pb.gapDb : 0;
      M.anim(row.querySelector('.bar .b'), [{ transform: `translateX(${(fromShare * 100).toFixed(1)}%)` }, { transform: `translateX(${(b.share * 100).toFixed(1)}%)` }], { dur: T('tick'), delay: dl });
      M.tick(row.querySelector('.gap'), fromGap, b.gapDb, (v) => `${dbText(v)}<small>dB</small>`, { dur: T('tick'), delay: dl });
      if (pb && pb.verdict !== b.verdict) wordChanged(row, VERDICT_WORD[pb.verdict], dl + T('tick') / 2);
    });
    // 結果A：札が左から塗られ、漢字が出る。下の文の dB も数え上がる
    const cards = root.querySelectorAll('.card');
    cards.forEach((c, i) => {
      const b = cmp.bands[i], pb = prev && prev.bands[i], dl = rowsAt + i * stag;
      c.querySelectorAll('button > i').forEach((f) => M.anim(f, [{ transform: 'scaleX(0)' }, { transform: 'none' }], { dur: T('tick'), delay: dl }));
      M.anim(c.querySelector('[data-kanji]'), [{ opacity: 0 }, { opacity: 1 }], { dur: T('enter'), delay: dl + 100 });
      M.rise(c.querySelector('.cn'), { y: 4, delay: dl }); M.rise(c.querySelector('.cr'), { y: 4, delay: dl });
      if (pb && pb.verdict !== b.verdict) kanjiChanged(c.querySelector('button'), VERDICT_KANJI[pb.verdict], dl + T('tick') / 2);
    });
    const say = root.querySelector('.say');
    if (say) {
      M.rise(say, { y: 8, dur: T('head'), delay: d0 + 150 });
      const sb = cmp.bands[S.sel], psb = prev && prev.bands[S.sel], n = say.querySelector('[data-say-db]');
      if (n) M.tick(n, psb ? psb.gapDb : 0, sb.gapDb, (v) => ` ${dbText(v)}dB `, { dur: T('tick'), delay: d0 + 300 });
    }
    root.querySelectorAll('.res-scroll .note, .res-scroll .legend, .res-scroll > .small').forEach((e) => M.rise(e, { y: 4, delay: rowsAt + 5 * stag }));
    // 4. いちばん埋もれている帯（選んである帯）の印が左から刷られ、「◯◯だけ聴く」が1回だけ脈打つ
    if (rows.length) { const row = rows[S.sel]; if (row) { row.setAttribute('aria-pressed', 'false'); wipeRow(row, true, selAt); } }
    const frame = root.querySelector('.card-frame');
    if (frame) M.anim(frame, [{ clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0% 0 0)' }], { dur: T('sel'), delay: selAt });
    const pb = root.querySelector('[data-act=play-band]');
    if (pb && !M.reduced()) {
      const ring = document.createElement('i'); ring.className = 'pulse-ring'; ring.setAttribute('aria-hidden', 'true'); pb.appendChild(ring);
      const a = M.anim(ring, [{ opacity: 0.9, transform: 'none' }, { opacity: 0, transform: 'scale(1.04, 1.3)' }], { dur: T('pulse'), delay: pulseAt });
      const done = () => ring.remove();
      if (a) a.finished.then(done, done); else done();
      M.anim(pb, [{ transform: 'none' }, { transform: 'scale(1.02)', offset: 0.35 }, { transform: 'none' }], { dur: T('pulse'), delay: pulseAt, easing: 'in-out' });
    }
  }
  // アンプの前の結果が出た瞬間：客席と同じ順番（見出し → 図 → 帯の行のバーと数字 → いちばん違う帯 → 聴くボタン）
  function playEnterAmp(d0) {
    const r = S.res, t = r.tone, prev = t && S.prevTone && S.prevTone.bands.length === t.bands.length ? S.prevTone : null;
    S.prevTone = null;
    const T = M.ms, stag = T('stagger-row');
    root.querySelectorAll('.res-scroll .lead .ln').forEach((ln, i) => M.rise(ln, { y: 16, dur: T('head'), delay: d0 + i * 60 }));
    root.querySelectorAll('.res-scroll .lead-sub, .res-scroll .try').forEach((e, i) => M.rise(e, { y: 8, dur: T('head'), delay: d0 + 120 + i * 40 }));
    M.rise(root.querySelector('.res-scroll .src-tabs'), { y: 0, dur: T('head'), delay: d0 + 150 });
    // 図：紙白の版（比べる相手）が先に出て、青の版（いま録った音）が左から刷られる
    const box = root.querySelector('[data-graph=amp]');
    if (box) {
      M.anim(box.querySelector('.reg-w'), [{ opacity: 0, clipPath: 'inset(100% 0 0 0)' }, { opacity: 1, clipPath: 'inset(0 0 0 0)' }], { dur: T('paper'), delay: d0 + 100 });
      box.querySelectorAll('.reg-b, .reg-l').forEach((g) => M.anim(g, [{ opacity: 1, clipPath: 'inset(0 100% 0 0)', transform: 'translate(5px, -3px)' }, { opacity: 1, clipPath: 'inset(0 0% 0 0)', transform: 'none' }], { dur: T('print'), delay: d0 + 250, easing: 'in-out' }));
      box.querySelectorAll('[data-sel-line]').forEach((l) => M.anim(l, [{ opacity: 0 }, { opacity: 1 }], { dur: T('fade'), delay: d0 + 250 }));
    }
    const rowsAt = d0 + 300, selAt = rowsAt + 4 * stag + 250, pulseAt = selAt + T('sel') - 50;
    const rows = root.querySelectorAll('.band-row');
    rows.forEach((row, i) => {
      const dl = rowsAt + i * stag;
      M.rise(row, { y: 6, dur: T('enter'), delay: dl });
      if (t) {
        // 差のバーは中央から伸び、dB の数字が数える。録り直したときは前の値から。言葉が変わった行は合図を出す
        const b = t.bands[i], pb = prev && prev.bands[i];
        M.anim(row.querySelector('.dbar .d'), [{ transform: `scaleX(${pb ? diffScale(pb.diffDb).toFixed(3) : 0})` }, { transform: `scaleX(${diffScale(b.diffDb).toFixed(3)})` }], { dur: T('tick'), delay: dl });
        M.tick(row.querySelector('.gap'), pb ? pb.diffDb : 0, b.diffDb, (v) => `${signedDb(v)}<small>dB</small>`, { dur: T('tick'), delay: dl });
        if (pb && pb.verdict !== b.verdict) wordChanged(row, TONE_WORD[pb.verdict], dl + T('tick') / 2, pb.verdict !== 'same');
      } else {
        const b = r.shape[i], g = row.querySelector('.gap');
        M.anim(row.querySelector('.lvl .b'), [{ transform: 'scaleX(0)' }, { transform: `scaleX(${shapeScale(b.relDb).toFixed(3)})` }], { dur: T('tick'), delay: dl });
        if (g && !g.classList.contains('top')) M.tick(g, 0, b.relDb, (v) => `${signedDb(v)}<small>dB</small>`, { dur: T('tick'), delay: dl });
      }
    });
    root.querySelectorAll('.res-scroll .note, .res-scroll > .small').forEach((e) => M.rise(e, { y: 4, delay: rowsAt + 5 * stag }));
    if (rows.length) {
      const row = rows[S.sel];
      if (row) {
        row.setAttribute('aria-pressed', 'false'); wipeRow(row, true, selAt);
        // いちばん違う帯の行が隠れていたら、合図に合わせて見える所まで送る（動きを減らす設定では、すぐに）
        // どの帯も同じくらい（focus なし）のときは送らない（合図する「いちばん違う帯」がなく、見出しを隠さないため）
        // とても小さい音のまま使った結果（見出しで言い切らないとき）も送らない（見出しを先に読んでもらう）
        const res = S.res, hasFocus = !(t && (t.focus === null || t.focus === undefined || t.notes.some((n) => /_quiet$/.test(n))));
        if (!hasFocus) { /* 送らない */ } else if (M.reduced()) revealSel(false, row);
        else setTimeout(() => { if (S.res === res && S.mode === 'result' && row.isConnected) revealSel(true, row); }, Math.max(0, selAt - 120));
      }
    }
    const pb = root.querySelector('[data-act=play-band]');
    if (pb && !M.reduced()) {
      const ring = document.createElement('i'); ring.className = 'pulse-ring'; ring.setAttribute('aria-hidden', 'true'); pb.appendChild(ring);
      const a = M.anim(ring, [{ opacity: 0.9, transform: 'none' }, { opacity: 0, transform: 'scale(1.04, 1.3)' }], { dur: T('pulse'), delay: pulseAt });
      const done = () => ring.remove();
      if (a) a.finished.then(done, done); else done();
      M.anim(pb, [{ transform: 'none' }, { transform: 'scale(1.02)', offset: 0.35 }, { transform: 'none' }], { dur: T('pulse'), delay: pulseAt, easing: 'in-out' });
    }
  }
  // 判定の言葉が入れ替わる：前の言葉が上へ消え、新しい言葉が下から入る。行は1回だけ明るくなる
  function wordChanged(row, oldWord, at, oldBold) {
    const vw = row.querySelector('.vw'); if (!vw) return;
    if (!M.reduced()) {
      // 前の言葉は、新しい言葉の隣（行の直下）に同じ位置で重ねる（新しい言葉の透明度に巻き込まれないように）
      const o = document.createElement('span'); o.className = 'vw-old'; o.setAttribute('aria-hidden', 'true'); o.textContent = oldWord;
      o.style.left = vw.offsetLeft + 'px'; o.style.top = vw.offsetTop + 'px'; o.style.width = vw.offsetWidth + 'px';
      if (oldWord === VERDICT_WORD.buried || oldBold) o.style.fontWeight = '900';
      row.appendChild(o);
      const a = M.anim(o, [{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'translateY(-8px)' }], { dur: M.ms('swap'), delay: at });
      const done = () => o.remove();
      if (a) a.finished.then(done, done); else done();
    }
    swapWordIn(vw, at);
    const f = document.createElement('i'); f.className = 'row-flash'; f.setAttribute('aria-hidden', 'true'); row.appendChild(f);
    const a2 = M.anim(f, [{ opacity: 0 }, { opacity: 0.22, offset: 0.3 }, { opacity: 0 }], { dur: 600, delay: at });
    const done2 = () => f.remove();
    if (a2) a2.finished.then(done2, done2); else done2();
  }
  function swapWordIn(el, at) {
    // 新しい言葉は、前の言葉が消え始めてから下から入る（それまでは見せない）
    M.anim(el, [{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 0, transform: 'translateY(8px)', offset: 0.4 }, { opacity: 1, transform: 'none' }], { dur: M.ms('swap') * 1.6, delay: at });
  }
  function kanjiChanged(btn, oldK, at) {
    const span = btn && btn.querySelector('[data-kanji]'); if (!span) return;
    if (!M.reduced()) {
      const o = document.createElement('em'); o.setAttribute('aria-hidden', 'true'); o.textContent = oldK; btn.appendChild(o);
      const a = M.anim(o, [{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'translateY(-10px)' }], { dur: M.ms('swap'), delay: at });
      const done = () => o.remove();
      if (a) a.finished.then(done, done); else done();
    }
    swapWordIn(span, at);
  }
  // 行の選択の印：選んだ見た目の写しを行の上に重ね、左から刷る（on）／右へ抜いて消す（off）。
  // 文字の色は写しの中で切り替わっているので、読めない瞬間ができない。刷り終えたら本当の行を選んだ見た目にする
  let wipes = [];
  function wipeRow(row, on, delay = 0) {
    const list = row.parentElement; if (!list) return;
    const i = +row.dataset.i;
    const g = document.createElement('div');
    g.className = 'row-ghost'; g.setAttribute('aria-hidden', 'true'); g.setAttribute('aria-pressed', 'true');
    g.innerHTML = row.innerHTML;
    g.querySelectorAll('.tk, .vw-old, .row-flash').forEach((x) => x.remove());
    g.querySelectorAll('.ticking').forEach((x) => x.classList.remove('ticking'));
    g.style.top = row.offsetTop + 'px'; g.style.height = row.offsetHeight + 'px';
    if (!on) row.setAttribute('aria-pressed', 'false');
    list.appendChild(g);
    const frames = on ? [{ clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0% 0 0)' }] : [{ clipPath: 'inset(0 0 0 0%)' }, { clipPath: 'inset(0 0 0 100%)' }];
    const a = M.anim(g, frames, { dur: M.ms('sel'), delay, easing: 'out' });
    const w = { g, a, i, on };
    const done = () => { g.remove(); wipes = wipes.filter((x) => x !== w); if (on && S.sel === i && row.isConnected) row.setAttribute('aria-pressed', 'true'); };
    w.done = done; wipes.push(w);
    if (!a) done(); else a.finished.then(done, done);
  }
  // 帯を選んだ：作り直さず、印・破線・聴くボタン・（結果Aは）札の枠と下の文をその場で書き換える
  function applySel(old, i) {
    wipes.slice().forEach((w) => { if (w.a) w.a.cancel(); w.done(); });
    const rows = root.querySelectorAll('.band-row');
    if (rows.length) {
      rows.forEach((r, k) => { if (k !== old && k !== i) r.setAttribute('aria-pressed', 'false'); });
      if (rows[old] && rows[old].getAttribute('aria-pressed') === 'true') wipeRow(rows[old], false);
      if (rows[i]) wipeRow(rows[i], true);
    }
    const cards = root.querySelectorAll('.card');
    if (cards.length) {
      cards.forEach((c, k) => { const b = c.querySelector('button'); b.setAttribute('aria-pressed', String(k === i)); c.querySelector('.cn').classList.toggle('sel', k === i); });
      placeFrame(true);
      const say = root.querySelector('.say');
      if (say) { say.innerHTML = sayHtml(S.res.comparison.bands[i]); M.swapIn(say, { y: 4 }); }
    }
    updateSelLines();
    updateListen();
  }

  // ---- 操作 ----
  async function act(name, el) {
    switch (name) {
      case 'rec-solo': return startTake('solo');
      case 'rec-band': return startTake('band');
      case 'rec-amp': return startTake('amp');
      case 'place-seat': case 'place-amp': {      // 置く前の画面の切り替え。録りかけはどちらも消さない
        const next = name.slice(6);
        if (S.mode !== 'idle' || S.place === next) return;
        const old = root.querySelector('.place-tabs .src-ind'), from = old ? getComputedStyle(old).transform : 'none';
        const oldSvg = root.querySelector('[data-illust] svg');
        S.illustSwap = { old: oldSvg && !M.reduced() ? oldSvg.cloneNode(true) : null, dir: next === 'amp' ? 1 : -1 };
        S.place = next; savePlace(); S.status = ''; S.held = null; S.info = ''; S.cue = null;
        render();
        // 下線は前の位置から新しいタブへすべる（作り直した線を、前の位置から動かす）。見出しは下から入る
        const ind = root.querySelector('.place-tabs .src-ind');
        if (ind) M.anim(ind, [{ transform: from === 'none' ? 'translateX(0px)' : from }, { transform: getComputedStyle(ind).transform.replace(/^none$/, 'translateX(0px)') }], { dur: M.ms('slide'), easing: 'in-out' });
        root.querySelectorAll('.lead .ln').forEach((ln, i) => M.rise(ln, { y: 8, dur: M.ms('head'), delay: i * 60 }));
        return;
      }
      case 'ref-pick': S.returnTo = S.mode; S.status = ''; S.items = await listSessions(); return setMode('pick');
      case 'ref-set': case 'ref-none': {
        const sess = name === 'ref-set' ? await getSession(el.dataset.id) : null;
        if (name === 'ref-set' && !refCandidate(sess)) return;
        setRef(sess);
        const r = S.res;
        // 録った結果から選び直した：同じ録音を、新しい比べる相手と比べ直す（新しい結果として出す）
        if (S.mode === 'pick' && S.returnTo === 'result' && isAmpRes(r) && r.live && r.takes && r.takes.cur) {
          S.ampTake = r.takes.cur; syncPendingAmp();
          await buildAmpResult(r.takes.cur);
          S.enter = true; S.status = sess ? '' : '比べる相手なしにしました。';
          return setMode('result');
        }
        if (S.mode === 'result') { S.status = '比べる相手から外しました。'; return render(); }     // 記録から開いた結果で外した
        if (S.mode === 'pick' && S.returnTo === 'result' && r) { S.status = ''; return setMode('result'); }
        S.info = sess ? `比べる相手：${refLabel(sess)}。別のアンプで、またはつまみを変えて録ると、違いが出ます。` : '比べる相手なしにしました。';
        return startIdle();
      }
      case 'ref-this': {        // この音を、比べる相手にする（まだ残していなければ、記録に残す画面を通す）
        const r = S.res; if (!isAmpRes(r)) return;
        if (!r.saved || !r.id) { S.afterSave = 'ref'; S.status = ''; return setMode('save'); }
        if (!refCandidate(r)) return;
        return useAsRef(r.id);
      }
      case 'stop': return stopTake();
      case 'list': S.returnTo = S.mode; S.status = ''; S.confirmDel = null; S.items = await listSessions(); return setMode('list');
      case 'hd-back': return onBack();     // 結果の画面の帯の左のボタン（端末の「戻る」と同じ）
      case 'back':
        S.status = ''; S.afterSave = null;
        if (S.mode === 'pick') return (S.returnTo === 'result' && S.res) ? setMode('result') : startIdle();
        if (S.mode === 'list' && S.returnTo === 'result' && S.res) return setMode('result');
        if (S.mode === 'save' || S.mode === 'share') return setMode('result');
        if (S.mode === 'list' && S.returnTo === 'error') return setMode('error');
        return closeToBase();
      case 'view': {
        S.view = S.view === 'B' ? 'A' : 'B'; try { localStorage.setItem(VIEW_KEY, S.view); } catch (e) { /* 覚えられなくてもよい */ }
        render();
        // 中身がふわっと入れ替わる
        M.anim(root.querySelector('.res-scroll'), [{ opacity: 0, transform: 'translateY(4px)' }, { opacity: 1, transform: 'none' }], { dur: M.ms('fade') });
        M.swapIn(root.querySelector('.hd [data-act=view]'), { y: 0 });
        return;
      }
      case 'sel': {
        const old = S.sel, i = +el.dataset.i;
        if (i === old) return;
        S.sel = i;
        // 「帯だけ」で鳴っている・準備中なら、同じ位置・同じ範囲のまま新しい帯の音に切り替える
        // （選んだ帯と、聴いている音が食い違わないように）。「全体」で鳴っているときは、鳴らしたまま選択だけ変える
        const bandOn = (S.playing.playing && S.playing.bandId) || (S.playWait && S.playWait.bandId);
        let pr = null;
        if (bandOn && S.engine && S.res && S.res.takes) {
          const take = S.nowTake || curTake();
          if (take && S.playing.playing && typeof S.engine.position === 'function') { const p = S.engine.position(); if (p !== null && p !== undefined) scrubOf(take).pos = p; }
          pr = startPlay(bandsOf(S.res)[i].id);     // 前の帯の音はここで止まる
        }
        applySel(old, i);       // 作り直さず、その場で書き換える
        return pr;
      }
      case 'src-solo': case 'src-band': case 'src-ref': case 'src-cur': {
        const next = name.slice(4);
        if (S.engine && (S.playing.playing || S.playWait)) { S.playWait = null; engStop(); }
        S.listenKind = next;
        updateListen();
        const tabs = root.querySelector('.src-tabs');
        if (tabs) { tabs.dataset.on = S.listenKind; tabs.querySelectorAll('[data-act^=src-]').forEach((t) => t.setAttribute('aria-pressed', String(t.dataset.act === name))); }
        drawScrub();       // バーを、選んだ録音の物に描き替える
        return;
      }
      case 'play-band': case 'play-all': {
        const r = S.res; if (!r || !r.takes) return;
        if (!(await ensureEngine())) return;
        const bandId = name === 'play-band' ? selBand(r).id : null;
        if (S.playing.playing && (S.playing.bandId || null) === bandId) { engStop(); placeHead(); return; }
        if (S.playWait && (S.playWait.bandId || null) === bandId) { S.playWait = null; engStop(); updateListen(); return; }   // 準備中にもう一度押したら取りやめ
        return startPlay(bandId);
      }
      case 'loop-off': {      // くり返しをやめる：範囲を消し、鳴っていればそのまま続ける
        const take = curTake(); if (!take) return;
        const st = scrubOf(take); if (!st.loop) return;
        const active = activeStyle(take);
        if (active.playing && typeof S.engine.position === 'function') { const p = S.engine.position(); if (p !== null && p !== undefined) st.pos = p; }
        st.loop = null;
        drawScrubState();
        if (active.on) return startPlay(active.bandId);
        return;
      }
      case 'save': S.status = ''; return setMode('save');
      case 'save-do': {
        const r = S.res;
        if (isAmpRes(r)) {
          r.name = root.querySelector('#f-name').value.trim();
          r.date = root.querySelector('#f-date').value || today();
          r.memo = root.querySelector('#f-memo').value.trim();
          const id = await saveSession(ampSessionOf(r));
          r.id = id;
          if (r.takes && r.takes.cur) await saveTakePcm(id, 'solo', r.takes.cur.sampleRate, r.takes.cur.pcm);
          // 残したら名前の欄は空に戻す（次に録る音が、前の名前を名乗らないように）
          r.saved = true; if (r.live) { S.ampName = ''; clearPendingAmp(); }
          try { if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {}); } catch (e) { /* なくてもよい */ }
          if (S.afterSave === 'ref') { S.afterSave = null; return useAsRef(id); }
          S.status = '記録に残しました。';
          return setMode('result');
        }
        r.venue = root.querySelector('#f-venue').value.trim();
        r.date = root.querySelector('#f-date').value || today();
        r.memo = root.querySelector('#f-memo').value.trim();
        const id = await saveSession(sessionOf(r));
        r.id = id;
        if (r.takes) { await saveTakePcm(id, 'solo', r.takes.solo.sampleRate, r.takes.solo.pcm); await saveTakePcm(id, 'band', r.takes.band.sampleRate, r.takes.band.pcm); }
        r.saved = true; if (r.live) { S.venue = r.venue; clearPending(); }
        // 端末の空きが減っても記録が消されにくいよう、ブラウザーに頼む（断られても動く）
        try { if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {}); } catch (e) { /* なくてもよい */ }
        S.status = '記録に残しました。';
        if (r.source === 'shared') { r.source = 'list'; rememberShared(null); }      // 残したあと読み込み直しても、「まだ残していない」として開かないように
        return setMode('result');
      }
      case 'share': {
        S.status = ''; S.share = null; setMode('share');
        const code = await encodeSession(sessionOf(S.res));
        S.share = { code, url: shareUrl(code) };
        return render();
      }
      case 'export': {      // 録った音を WAV にして、端末の「ダウンロード」へ（2つのときは少し間をあける）
        const list = exportList(S.res); if (!list.length) return;
        list.forEach((f, i) => setTimeout(() => {
          const url = URL.createObjectURL(new Blob([encodeWav(f.pcm, f.sampleRate)], { type: 'audio/wav' }));
          const a = document.createElement('a'); a.href = url; a.download = f.name; a.style.display = 'none';
          document.body.appendChild(a); a.click(); a.remove();
          setTimeout(() => URL.revokeObjectURL(url), 60000);
        }, i * 400));
        S.status = `ファイルにしました（${list.map((f) => f.name).join('、')}）。スマホなら「ダウンロード」の中にあります。`;
        return render();
      }
      case 'copy': {
        const url = S.share && S.share.url; if (!url) return;
        let ok = false;
        try { if (navigator.clipboard && navigator.clipboard.writeText) { await navigator.clipboard.writeText(url); ok = true; } } catch (e) { ok = false; }
        if (!ok) {
          try { const ta = document.createElement('textarea'); ta.value = url; ta.setAttribute('readonly', ''); ta.style.cssText = 'position:fixed;left:0;top:0;opacity:0;font-size:16px'; document.body.appendChild(ta); ta.select(); ok = document.execCommand('copy'); ta.remove(); } catch (e) { ok = false; }
        }
        S.status = ok ? 'コピーしました。メモやメッセージに貼って、家で開いてください。' : 'コピーできませんでした。QRコードを家のパソコンで読み取ってください。';
        return render();
      }
      case 'open': { const s = await getSession(el.dataset.id); if (s) { S.status = ''; return openSession(s, 'list'); } return; }
      case 'del': S.confirmDel = el.dataset.id; return render();
      case 'del-no': S.confirmDel = null; return render();
      case 'del-yes': {
        const id = el.dataset.id;
        await deleteSession(id);
        const wasRef = !!(S.ampRef && S.ampRef.id === id);
        if (wasRef) setRef(null);                                   // 比べる相手だった記録を消した → 比べる相手なし
        if (S.refPcm && S.refPcm.id === id) S.refPcm = null;
        const live = S.res && S.res.live ? S.res : S.stash;
        if (live && live.id === id) {                               // 録った結果の記録を消した → 録りかけに戻す
          live.saved = false; live.id = null;
          if (isAmpRes(live)) { S.ampTake = live.takes && live.takes.cur; syncPendingAmp(); }
          else { pendingHas.solo = pendingHas.band = false; syncPending(); }
        }
        if (S.res && !S.res.live && S.res.id === id) { S.res = null; S.returnTo = 'idle'; }     // 一覧から開いていた記録を消した
        S.confirmDel = null; S.items = await listSessions(); S.status = wasRef ? '消しました。比べる相手だったので、比べる相手なしにしました。' : '消しました。'; return render();
      }
      case 'new':
        S.status = ''; S.held = null;
        S.playWait = null; engStop();
        stripHash();
        if (S.res && !S.res.live) {     // 持ち帰った結果・記録を閉じるだけ（録りかけには触らない）
          if (S.res.source === 'shared') rememberShared(null);
          S.res = null;
          return closeToBase(!S.stash && S.place === 'seat' && S.solo && !S.band ? `前に録ったベース単体（${mmss(S.solo.analysis.duration)}）が残っています。つづきはバンドで録ります。` : '');
        }
        if (isAmpRes(S.res)) {          // アンプの前で録った音を捨てて、置く前へ（客席の録りかけには触らない）
          S.ampTake = null; S.res = null; S.stash = null;
          clearPendingAmp();
          return startIdle();
        }
        S.solo = null; S.band = null; S.res = null; S.stash = null;           // 録った結果を捨てて、最初から
        clearPending();
        return startIdle();
      case 'use-held': {      // とても小さい録音を、このまま使う（結果に「判定は不確か」の注意が付く）
        const t = S.held; if (!t) return;
        S.status = '';
        return acceptTake(t, false);
      }
      case 'retry': S.errorCode = null; S.mic = null; S.status = ''; return (S.res && S.res.live) ? setMode('result') : startIdle();
      case 'use-mock': S.errorCode = null; return switchToMock();
    }
  }
  root.addEventListener('click', (ev) => {
    const el = ev.target.closest('[data-act]'); if (!el || !root.contains(el) || el.disabled) return;
    act(el.dataset.act, el).catch((e) => console.error(e));
  });
  // 画面にふれた最初の機会に、止まっていた音の処理を動かす（Chrome の自動再生の決まり）
  root.addEventListener('pointerdown', (ev) => {
    if (isDeep(S.mode) && !hasMark()) setTimeout(() => syncHistory(S.mode), 0);     // ふれたあとなら、戻るで飛ばされない
    if (!micWaiting()) return;
    Promise.resolve(S.engine.resume()).then(() => { if (S.mode === 'idle') { drawWait(); drawMeter(); } }).catch(() => {});
  }, { capture: true, passive: true });
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden' && (S.playing.playing || S.playWait)) { stopPlayback(); if (S.mode === 'result') updateListen(); } });

  return {
    state: S,
    async start({ sharedCode, error } = {}) {
      if (error) { S.errorCode = error; setMode('error'); return; }
      sharedCode = sharedCode || rememberedShared();       // 読み込み直す前に開いていたリンク
      if (sharedCode) {
        // リンクを閉じたら元の結果に戻れるよう、先に録りかけ（客席・アンプの前とも）と比べる相手を戻しておく（openSession が取っておく）
        if (window.isSecureContext && await ensureEngine()) await restoreLive();
        await openShared(sharedCode); return;
      }
      if (!(await ensureEngine())) return;
      const kind = await restoreLive();
      if (kind === 'amp' || kind === 'seat') { S.enter = true; S.status = '読み込み直す前の結果を戻しました。まだ記録には残していません。'; setMode('result'); return; }
      if (kind === 'seat-solo' && S.place === 'seat') {
        await startIdle(`前に録ったベース単体（${mmss(S.solo.analysis.duration)}）が残っています。つづきはバンドで録ります。`);
        return;
      }
      await startIdle();
    },
    openShared,
    // 新しい版に入れ替わったとき：何も録っていない置く前の画面でだけ、読み込み直す
    canReload: () => S.mode === 'idle' && !S.solo && !S.band && !S.ampTake,
  };
}
