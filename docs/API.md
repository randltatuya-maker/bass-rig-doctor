# API.md（部品どうしの約束）

静的ファイルだけで動く（ビルドなし、ES modules）。対象は Android の Chrome（最新）。iPhone は後回しだが、壊れる書き方は避ける。

## js/analysis.js（純粋な計算。DOM も Web Audio も使わない。node でも動く）
```js
export const F_MIN = 25, F_MAX = 5000, N_POINTS = 140;        // 図の横軸（対数）
export const BANDS = [                                        // 区切りと名前は仮
  { id: 'dodai',  name: '土台',     lo: 40,  hi: 80 },
  { id: 'futosa', name: '太さ',     lo: 80,  hi: 160 },
  { id: 'dou',    name: '胴',       lo: 160, hi: 320 },
  { id: 'shin',   name: '芯',       lo: 320, hi: 800 },
  { id: 'attack', name: 'アタック', lo: 800, hi: 2500 },
];
export const THRESH = { front: 3, mixed: 10 };                // dB。仮。差がこれ以下なら front / mixed、超えたら buried
export function pointFreq(i)                                  // 図の i 番目の点の周波数(Hz)。i=0→F_MIN, i=N_POINTS-1→F_MAX

export function analyzeTake(pcm /*Float32Array, mono*/, sampleRate) // → TakeAnalysis
// TakeAnalysis = {
//   duration: number,          // 秒（全体）
//   usedSeconds: number,       // 実際に平均に使った秒数（弾いていない時間は除く）
//   rmsDb: number, peakDb: number,   // dBFS
//   clipRatio: number,         // 0..1 割れていたサンプルの割合（|x| >= 0.985）
//   spectrum: Float32Array(N_POINTS), // 各点の大きさ(dB)。Welch 法の平均パワー
//   bandDb: number[5],         // BANDS の順。帯のパワーの合計(dB)
//   lowReliable: true | false | null, // 土台(40–80Hz)が雑音より十分大きく拾えたか。判断できなければ null
// }
// 実装の約束：FFT 8192点（48kHzで約5.9Hz刻み。ほかのサンプルレートでも同程度の細かさ）、Hann 窓、50%重ね。
// 弾いていない時間を除く：枠ごとの大きさを見て、大きい枠（上位の中央値）から 20dB 以内の枠だけを平均する。
// lowReliable：除いた静かな枠の 40–80Hz と、使った枠の 40–80Hz を比べ、10dB 以上大きければ true、6dB 未満なら false、
//   その間か、静かな枠が 0.3 秒ぶんもなければ null。

export function compareTakes(solo /*TakeAnalysis*/, band /*TakeAnalysis*/) // → Comparison
// Comparison = {
//   bands: [{ id, name, lo, hi, gapDb, verdict, share }],  // gapDb = band.bandDb[i] - solo.bandDb[i]
//     // verdict: 'front' (gapDb<=THRESH.front) | 'mixed' (<=THRESH.mixed) | 'buried'
//     // share: 0..1 = 10^(-max(gapDb,0)/20)（バンド全体に対してベース単体が占める割合・振幅比）
//   worst: number | null,   // buried の中で gapDb が最大の帯の番号。buried がなければ null
//   notes: string[],        // 'solo_clipped' | 'band_clipped'（clipRatio > 0.001）| 'low_unreliable'（solo.lowReliable===false）
//                           // | 'solo_short'（solo.usedSeconds < 3）| 'band_short'（band.usedSeconds < 5）
// }
export const VERDICT_KANJI = { front: '前', mixed: '混', buried: '埋' };
export const VERDICT_WORD  = { front: '前に出ている', mixed: '混ざっている', buried: '埋もれている' };
```

## js/engine.js（マイクと再生。ブラウザ専用）
```js
export function createEngine() // → Engine
// Engine = {
//   async open(),   // マイクを開く。→ { sampleRate, label, settings }。
//                   // getUserMedia({ audio: { echoCancellation:false, noiseSuppression:false, autoGainControl:false, channelCount:1 } })
//                   // 失敗は Error に code を付けて投げる：'denied' | 'nodevice' | 'insecure'（https でない）| 'unknown'
//   close(),
//   on(event, cb),  // → 解除する関数。
//     // 'level' 約12回/秒：{ rmsDb, peakDb, clipping /*直近0.5秒に割れあり*/, spectrum /*Float32Array(N_POINTS) dB。直近約1秒*/ }
//     // 'play'：{ playing: boolean, kind: 'solo'|'band'|null, bandId: string|null }
//     //   鳴り始めた知らせ（playing:true）には、さらに { duration /*秒*/, offset /*秒。実際に鳴らし始めた位置*/, loop: { start, end } | null } が付く
//   startTake(kind /*'solo'|'band'*/),   // 録り始める。open() の後だけ
//   elapsed(),                           // 録音中の秒数
//   async stopTake(),                    // → Take = { kind, sampleRate, pcm: Float32Array, analysis: TakeAnalysis }
//   async play(take, opts),              // opts = { bandId?: string, offset?: number, loop?: { start, end } }。
//                                        // bandId があればその帯だけ（帯域通過フィルター）。
//                                        // 帯だけのときは小さくなりすぎないよう音量を補う（上げすぎて割らない）。
//                                        // offset：鳴らし始める位置（秒）。省くと 0。録音の外なら 0〜長さに丸める。
//                                        // loop：くり返す範囲（秒）。録音の長さに丸め、start と end が逆なら入れ替える。
//                                        //   end − start が 0.5 秒未満なら loop なしとして扱う。offset が範囲の外なら start から。
//                                        //   AudioBufferSourceNode の loop・loopStart・loopEnd と start(0, offset) で鳴らす（止めるまで鳴り続ける）。
//                                        // 前の再生・準備中の再生は取りやめる（知らせは出さずに入れ替える。playToken）
//   position(),                          // いま鳴っている位置（秒）。くり返しの折り返しを含めて範囲の中の値。鳴っていなければ null
//   stop(),                              // 再生を止める
//   MAX_TAKE_SEC: 120,                   // 超えたら自動で止め、'level' と同じ経路で { autoStopped:true } を一度流す
// }
```
- 取り込みは AudioWorklet（js/capture-worklet.js）。使えなければ ScriptProcessorNode に落とす。
- 録音中に画面が消えないよう、Wake Lock は画面側（main.js）が持つ。engine は関知しない。

## js/store.js（端末の中の保存。IndexedDB）
```js
export async function saveSession(session)   // → id（なければ作る）。上書き可
export async function listSessions()         // → 新しい順の配列（pcm なし）
export async function getSession(id)
export async function deleteSession(id)
export async function saveTakePcm(sessionId, kind, sampleRate, pcm /*Float32Array*/)  // Int16 にして保存
export async function loadTakePcm(sessionId, kind)  // → { sampleRate, pcm: Float32Array } | null
// Session = { id, venue: string, date: 'YYYY-MM-DD', createdAt: number, mic: 'builtin'|'external',
//             comparison: Comparison, soloSpectrum: number[], bandSpectrum: number[],
//             soloSeconds: number, bandSeconds: number, memo: string }
// IndexedDB が使えないとき（例：プライベートブラウズ）は、投げずにメモリ上で動く。
```

## js/share.js（家へ持ち帰る。録音は載せない）
```js
export async function encodeSession(session)  // → URL に入れられる文字列（JSON を圧縮して base64url。CompressionStream がなければ圧縮なし）
export async function decodeSession(code)     // → Session（id は付け直す）。壊れていたら null
export function shareUrl(code)                // → location.origin + location.pathname + '#d=' + code
// 図の点は小数1桁に丸める。QR に収めるため、合計 1200 文字以内を目標にする（超えるなら図の点を間引く）。
```

## 画面（index.html / css/app.css / js/ui.js / js/main.js）
- 1画面のまま状態が切り替わる：置く前 → 録音中（単体）→ 置く前（1が済み）→ 録音中（バンド）→ 結果。
- 結果は B（言葉が主役）が標準。A（図が主役）へ1タップで切り替え、選んだ方を覚える（localStorage）。
- 録音中は画面全体が朱。割れている間は朱と黒のしま模様。秒数を特大に。
- 結果：帯を選ぶ（札または行）→「その帯だけ聴く」「全体を聴く」。聴く録音（単体／バンド）の切り替え。録り直し。記録（会場名・日付・メモ）を保存。
- 記録の一覧（過去の結果を開く・消す）。「家へ持ち帰る」＝リンクのコピーと QR（js/vendor/qrcode.mjs）。`#d=...` 付きで開かれたら、その記録を読み込んで結果を表示（録音はないので聴くボタンは出さない）。
- 置く前：いま聞こえている音の図と音量、マイクの種類の表示、会場名の入力。
- 注意の出し方：comparison.notes に応じて結果に1行（例：「単体の録音が割れていました。もう一度録ると確かになります」「低い音がほとんど拾えていません。土台の判定は当てになりません」）。
- エラー：マイクが拒否された／https でない／マイクがない、のときの画面。
- `js/mock-engine.js`：Engine と同じ形で、見本の音（合成）を返す。`?mock=1` か、getUserMedia が使えない環境（例：Claude のアーティファクトの中）で使う。mock のときは画面に「見本の音」と出す。
- main.js は `createEngine` を engine.js か mock-engine.js から選んで ui.js に渡す。ui.js は analysis.js・store.js・share.js を直接使ってよい。
- 書体：`'Zen Kaku Gothic New'`（500・900）と `'Big Shoulders'`（700・900）。fonts/ の woff2 を @font-face で読む（font-display: swap）。色・余白・構図は ref/DESIGN.md と ref/*.html のとおり。
- 動き（追記 12/12）：js/motion.js（画面の作業役）に小さな道具（anim・tick・snapshot・reveal・recede）。長さと曲線は css/app.css の :root の `--dur-*`・`--ease-out`・`--ease-in-out` だけで決める。
  - 動かすのは transform・opacity・clip-path だけ。終わった動きは効果を残さない（fill: backwards）。途中でも押せる
  - 結果に入る：見出し → 図（紙白、続いて青が左から刷られる）→ 帯の行（バーと dB が前の値から。はじめは 0 から）→ 選択の印 → 「◯◯だけ聴く」が1回脈打つ。録り直したときの前の値は buildLiveResult で S.prevComparison に取っておく
  - 数え上がる数字は、本当の文字（`.gap` の最初の文字）を最終の値のまま透明にし、上に重ねた `.tk` で数える。`.tk`・`.row-ghost`・`.screen-ghost`・`.vw-old`・`.row-flash`・`.pulse-ring` は動きの間だけの物で、終われば消える
  - 帯を選ぶ・聴く録音を選ぶは、作り直さずその場で書き換える（applySel）。図は大きさが変わったときだけ描き直す
  - 試験：tests/ui/motion_test.py（MOTION GATE）。試験で画面を確かめる前は、document.getAnimations() の有限の動きが0になるのを待つ
- 時間のバー（追記 12/12）：結果（B・A とも）の聴くボタンのすぐ上、送れる範囲の外。録音のある結果だけに出す（持ち帰った記録には出さない）。
  - 選んでいるタブの録音の音の大きさの形（棒 96 本。take.pcm の RMS を録音ごとに1回だけ計算して控える。紙白＝単体、青＝バンド）と、左右に 0:00 と長さ、再生位置の線
  - 押す（8px 未満の動き）＝その場所へ。鳴っていればそこから続け、鳴っていなければ最後に使った鳴らし方（はじめは「帯だけ」）で鳴らす。範囲の外を押したら範囲を消す
  - なぞる（8px 以上）＝その範囲をくり返す（0.5 秒未満なら押すと同じ）。「◯–◯ をくり返し中」と「くり返しをやめる」（data-act=loop-off）。やめると範囲を消し、鳴っていれば続ける
  - 位置と範囲は録音ごとに覚える（録り直すと消える）。止めると位置を残し、最後まで鳴ったら 0 に戻す
  - 帯を変えたとき：「帯だけ」で鳴っている・準備中なら、同じ位置・範囲のまま新しい帯の音へ。「全体」なら鳴らしたまま。タブを変えたら止める
  - 再生位置の線は requestAnimationFrame で engine.position() を読み、transform で動かす（動きを減らす設定でも動かす）。範囲が出る動きは opacity だけ
  - 目印：[data-scrub]・[data-scrub-bar]（role="slider"、左右の矢印で1秒、aria-valuenow は秒）・[data-scrub-foot]・[data-loop-line]。[data-listen] の data-playing ＝ いま鳴っている帯の id／all／空
- スマホの手ざわり：viewport-fit=cover と safe-area、100dvh、タップの光を消す、:active の押した感じ、16px 未満の入力欄を作らない、overscroll-behavior。
