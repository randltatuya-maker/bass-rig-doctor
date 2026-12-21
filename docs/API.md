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
//   clipRatio: number,         // 0..1 割れていたサンプルの割合（|x| >= CLIP_LEVEL＝0.999、天井に当たった所。12/22 まで 0.985）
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
//   notes: string[],        // 'solo_clipped' | 'band_clipped'（clipRatio > CLIP_RATIO＝0.001）| 'low_unreliable'（solo.lowReliable===false）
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
//     // 'level' 約12回/秒：{ rmsDb, peakDb, clipping /*直近0.5秒で天井に当たったサンプルが CLIP_RATIO を超えた。録り始めて 0.3 秒の間と、録る前の音は数えない*/, spectrum /*Float32Array(N_POINTS) dB。直近約1秒*/ }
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

## 追加：アンプの前で確かめる（12/13）
同じスマホ・同じ距離で録った2つの録音を比べる道具（「マイクで録った音の再現」ではない）。客席チェックの流れ・見た目・試験はそのまま。

### js/analysis.js（純粋な計算。node で試験できる）
```js
export const TONE = { same: 3 };               // dB。仮の値（THRESH と同じく実機で決め直す）。|diffDb| がこれ以上なら多い／少ない
export const TONE_WORD  = { more: '多い', same: '同じくらい', less: '少ない' };
export const TONE_KANJI = { more: '多', same: '同', less: '少' };
export function toneVerdict(diffDb)            // diffDb >= TONE.same → 'more'、<= −TONE.same → 'less'、その間 → 'same'
export function compareTone(ref, cur)          // ref＝比べる相手、cur＝いま録った音（analyzeTake の結果か summarizeTake の写し）
// → { bands: [{ id, name, lo, hi, diffDb, verdict }], levelDiffDb, focus, notes }
//   raw_i = cur.bandDb[i] − ref.bandDb[i]、levelDiffDb = raw の平均（5帯）、diffDb_i = raw_i − levelDiffDb（全体の音量をそろえた形の違い。合計は 0）
//   focus：|diffDb| が最大で 'same' でない帯の番号。なければ null
//   notes：takeNotes(ref,'ref') と takeNotes(cur,'cur')。*_quiet をいちばん先に
export function takeNotes(a, prefix)           // → ['<prefix>_quiet'（loudDb <= SILENT_LOUD_DB）, '_clipped'（clipRatio > 0.001）, '_low'（lowReliable === false）, '_short'（usedSeconds < 3）]
export function toneFocus(bands)
export function shapeOf(a)                     // → [{ id, name, lo, hi, relDb }]。いちばん大きい帯が 0、ほかは何dB下か（判定の言葉は付けない）
export function summarizeTake(a)               // → { bandDb, spectrum(配列), loudDb, rmsDb, peakDb, clipRatio, usedSeconds, duration, lowReliable }。記録と写しに入れる分
```
- 録音を受け取るかどうか（takeProblem）は、アンプの前でも kind 'solo' と同じ基準。

### js/store.js
```js
export function sessionMode(s)                 // 'amp' | 'seat'（mode のない今までの記録は 'seat'）。saveSession・getSession・listSessions は mode を必ず付けて返す
export const PENDING_IDS = { seat: 'pending', amp: 'pending-amp' }
export function pendingId(mode)                // 録りかけの置き場。客席とアンプの前で別（互いに消し合わない）
// アンプの前の記録：
// AmpSession = { id, mode: 'amp', name /*アンプの名前。任意*/, date, createdAt, mic, memo, mock,
//                take: summarizeTake(いま録った音), seconds,
//                ref: { id, name, date, mock, ...summarizeTake(比べる相手) } | null   // 比べる相手の写し（元の記録を消しても結果が見られる）
//                tone: compareTone(ref, take) | null }
// 録音は1本：saveTakePcm(id, 'solo', …)。録りかけは saveTakePcm(pendingId('amp'), 'solo', …)
// 客席の記録には mode: 'seat' を付けて残す（share.js の持ち帰りには載せない。読むときは無くても客席）
```

### js/engine.js・js/mock-engine.js（今までの引数と動きは同じ。足しただけ）
```js
startTake(kind, opts)        // opts.amp：アンプの前の録音（engine.js は使わない。mock-engine.js は見本の音を A → B → C → A…と替える）
play(take, { ..., gainDb, bandGainDb })
//   gainDb：最後に掛ける量（dB）。0 以下は下げるだけ。上げるときは割れない所（ピーク約 −1dBFS）まで
//   bandGainDb：帯だけのときの補う量（dB）。省くと今までどおり（その録音の大きさに合わせて補う）。割れない所で頭を押さえる
async bandInfo(take, bandId) // → { gain /*倍。play が補う量*/, peak /*補う前のピーク*/ }。play と同じ控えを使う
// mock-engine.js：synthAmpAudio(i)（i%3 = 0:A 基準／1:B 胴+9dB・アタック−7dB／2:C A を 6dB 小さく）、MOCK_AMP_SEC=10。_lastPlay
```

### 画面（js/ui.js・css/app.css）
- 置く前の画面のヘッダーの下に「客席／アンプの前」のタブ（data-act=place-seat／place-amp、.place-tabs。見た目と下線は聴くタブと同じ）。選んだ方は localStorage 'kyakuseki.place'。録音中・結果・一覧ではタブを出さない。切り替えても録りかけは消さない（客席の単体も、アンプの前の録った音も）
- 見出しの帯：アンプの前に置いているとき・アンプの前の結果と記録では「アンプ前チェック」。見出しの帯の小さな2行は、収まらなければ後ろを「…」で詰める（fitHeader）
- アンプの前・置く前：見出し「アンプの前に／置いて、録る。」、知らせの1行（.info。朱を使わない）、アンプの名前（#amp-name。任意。localStorage 'kyakuseki.ampName' は録りかけの間だけ）、いま聞こえている音、比べる相手の行（[data-ref-row]、data-act=ref-pick「選ぶ／変える」）、手順1行、録るボタン data-act=rec-amp「アンプの音を録る」
- 比べる相手：アンプの前の記録の id を localStorage 'kyakuseki.ampRef' に覚える。選ぶ画面（mode 'pick'。data-act=ref-set data-id／ref-none）。記録がなければ「まず1回録って、記録に残す」
- 録音中：題「アンプの音」。音割れ・2分・マイクが止まった・小さい音（quietAmp の文）・短すぎ・「このまま使う」は客席と同じ
- 結果（S.res.mode === 'amp'）：data-graph="amp"（相手なし：青の1色／相手あり：紙白＝比べる相手、青＝いま録った音を levelDiffDb だけずらして重ね刷り。.reg-w・.reg-b・.reg-l）
  - 相手なし：「このアンプの音。」、行は .lvl（いちばん大きい帯が端）と「−6dB」／「いちばん大きい」。下：ref-this「この音を、比べる相手にする」（残していなければ記録に残す画面を通す。S.afterSave='ref'）、rec-amp、save
  - 相手あり：見出し「◯◯が、多い。」／「どの帯も、同じくらい。」／*_quiet なら「音が小さく、判定は不確か。」。下の文（何と比べたか・全体の音量をそろえたこと）と全体の音量の1行（[data-level]）。行は .dbar .d（中央が 0、scaleX(diffDb/12)）・「+5dB」・言葉。聴くタブ src-ref／src-cur（比べる相手の録音がなければ色の見方だけと [data-no-ref] の1行）。下：rec-amp、ref-pick、save
  - 記録から開いた結果：new、ref-this（いまの比べる相手なら ref-none「比べる相手から外す」）、save。家へ持ち帰るは出さない
  - 聴き比べ：大きい方を levelDiffDb だけ下げて鳴らす（gainDb）。帯だけのときは2つの bandInfo の小さい方の補う量（bandGainDb）。[data-listen] の data-kind・data-gain-db・data-band-gain-db に出す
  - 選んでいる帯：focus、なければ |diffDb| 最大（相手なしは、いちばん大きい帯）。アンプの前は、描いたときには選んだ行まで送らない（見出しと比べた相手の1文を先に読んでもらう）
- 記録の一覧：アンプの前は「アンプ」の札（.tag-amp）・名前・比べる相手・多同少の札（相手なしは「形だけ」）。li[data-mode]。比べる相手だった記録を消すと設定を外す
- 読み込み直し：客席・アンプの前の録りかけを両方戻す。いま選んでいる置き場所の結果を先に出す
- 動き：結果が出た瞬間（見出し → 図 → 行のバーと数字（録り直しは前の差から）→ 選んだ帯 → 聴くボタン）、置く場所のタブの下線（作り直した線を前の位置から transform で）、録音の始まりと終わり、選ぶ画面の出入り。transform・opacity・clip-path だけ、動きを減らす設定では opacity だけ
- 試験：tests/engine/tone.test.js・tone-store.test.js、tests/ui/amp_test.py（AMP UI GATE。shots/amp_*.png）、tests/ui/motion_test.py の run_amp_motion、tests/e2e_test.py の「アンプの前で確かめる」
- 直し（12/13・指示役の確認後）：
  - 結果（比べる相手あり）の見出しは「胴が、」「多い。」を折れない固まり（.amp-lead .ln）にして、1行に収まれば1行、収まらなければ「、」の後ろで折る（fitLead が折れた所に改行を置く）。見出しの下は何と比べたかの1文だけ。「全体の音量をそろえて比べています。全体の音量は…」は帯の行のすぐ下の注記（[data-level]、.amp-note）
  - 結果が出た瞬間、いちばん違う帯の合図（selAt）に合わせ、その行が隠れていれば最小限だけなめらかに送る（revealSel(true)。動きを減らす設定ではすぐ）。どの帯も同じくらい（focus なし）のときは送らない。図は低い画面（高さ 800 以下）で最小 56px、高い画面で 88px
  - 相手なしの注記は「数字は、いちばん大きい帯から何dB小さいか。」の1行。録るボタンの下は「スピーカーの正面、50cmくらいに置く。」／「比べるときは、毎回同じ距離で。」の2行
  - 記録の一覧：比べる相手は自分の行（.item-ref、data-fit。長い名前は fitHeader と同じ仕組みで後ろを「…」）
  - 記録に残したら（比べる相手にしたときも）アンプの名前の欄を空に戻す。録り直し・読み込み直しでは、まだ残していない録音の名前を消さない
  - アンプの前で足した文（.phrase と結果の .note）に word-break: auto-phrase。客席の文には付けない
  - 試験：amp_test.py の明暗差の判定で、貼り付けた帯の後ろに隠れて測らなかった点の数と、その文字を状態ごとの1行に出す
- 直し（12/13・検証役の REJECT 後）：
  - 起動の道（読み込み直し・持ち帰りのリンク）を問わず、restoreLive() が比べる相手と、客席・アンプの前の録りかけを戻す（1か所）。リンクを閉じると、取っておいた結果（アンプの前を含む）へ戻る
  - 比べる相手の覚え場所は、本物 'kyakuseki.ampRef'／見本の音 'kyakuseki.ampRef.mock'。本物のマイクのときは、見本の音の記録を候補にしない（選ぶ画面・開いた記録の「比べる相手にする」）。比べる相手が見本の音なら、呼び名に「・見本の音」を付ける（refLabel）
  - compareTone の levelDiffDb は raw の中央値（median）。1〜2本の帯だけが違うとき、変えていない帯は 0（同じくらい）のまま。3本が動けば、動いていない2本の方が「弱い／強い」になる
  - 言葉：TONE_WORD = { more: '強い', same: '同じくらい', less: '弱い' }、TONE_KANJI = { more: '強', same: '同', less: '弱' }
  - 比べる相手なし：見出し「録った音の形。」、下の文「スマホのマイクのくせも入った形です。同じ置き方で録った音どうしを比べると、違いが分かります。」。とても小さい音なら「音が小さく、形は不確か。」と注意 cur_quiet_shape（…形は不確かです）
  - 記録の一覧のアンプの前の札は、塗りなし（強・弱＝紙白の枠と字、同＝薄い字）。名前がなければ「名前なし」
  - とても小さい音のまま使った結果は、結果が出た瞬間に帯の行まで送らない
  - 聴き比べの音量：差は必ず levelDiffDb だけ補う。小さい方を割れない所（ピーク 0.88）まで上げ、足りない分だけ大きい方を下げる（matchGains。帯だけのときは、そろえた補う量のあとのピークで同じ計算）

## 追加：置き方の絵・録音の始まりの動き・目的の違い（12/14）
### js/motion.js
- `reveal(root, ghost)`：録音の始まり。朱の画面（root）を上から下へ開く（clip-path: inset(0 0 100% 0) → inset(0 0 0 0)、`--dur-reveal` 400ms、曲線 `--ease-drawer` = cubic-bezier(0.32,0.72,0,1)）。中身（秒数・止めるボタン）は最後の位置に置いたまま動かさない。すべり込む感じのため、見出し・何を録っているか・秒数だけ translateY(-16px)→0 と opacity 0.4→1（止めるボタンと下の帯は動かさない）。前の画面の写し（ghost）は下に残る（.screen-ghost.under）。録音は動きを待たずに始まっている
- **押せる時の決まり**：止めるボタンは、幕（clip の下端）が届いたときから押せる（clip の外は押した点に当たらない。写しは pointer-events: none）。それまでに同じ位置を押しても何も起きず、録音は続く（録るボタンを誤って2度押ししても止まらない）。押す所が指の下を通り過ぎないよう、位置は動かさない（12/14 の検証役の指摘で、中身ごと動かす形から変えた）
- `recede(root, ghost)`：録音の終わり（止める・2分の自動停止・マイクが止まった・受け取らなかった）。録音中の画面の写しを上に置き（.screen-ghost.over）、下から上へ閉じる（inset の下側 0 → 100%、`--dur-recede` 350ms、drawer の曲線）。下の新しい画面はその間も押せる。終わったあと #app に clip-path・transform は残らない
- 幕が動いている途中で反対の動きが始まったら、いまの開き具合（computed の clip-path から）から向きを変える（stopCurtain）。先の動きは取り消し、その写しは外す
- 動きを減らす設定：写しを作らず（snapshot が null）、root を opacity 0→1（120ms）だけ。位置は動かさない
- 押した点（pressPoint）は使わなくなったので外した。引数の x, y もなくした
- `ease('drawer')` を足した

### js/illust.js（新規。画面の作業役）
```js
export function illustSvg(kind /*'seat'|'amp'*/, W, H)  // → '<svg class="il-svg" data-kind=…>'（W×H の実寸。viewBox も同じ大きさ）
export const ILLUST_LABEL = { seat, amp }               // 読み上げ用の置き方の文（aria-label）
```
- 線画：線は紙白 1.5px・端は切りっぱなし・角はとがらせる。スマホだけ紙白の塗りで、厚みのある角の丸い板（少し上から見た形。行列で写すので丸みも同じ向きにゆがむ）と、地の色の画面（紙白の枠が残る）。マイクのある端に朱の点（r 2.5）を1つ。青は使わない。四隅に見当（今の図と同じ十字と丸、薄く）
- 台は天板と脚2本だけ（stand）。「マイクを〜に向ける」の文字から朱の点へ、細い引き出し線（紙白 1px、class il-lead）。スマホの右上に「スマホ」の文字（micLabel。狭い画面で左の絵にふれるときは「マイクを」の後ろで2行）
- アンプの前（近い絵・寄り）：絵の高さいっぱいのアンプ（上にヘッド、下にキャビネット。前の面と、スピーカーの断面＝磁石と円すい。幅は W×0.3 まで）。すぐ前の台に大きなスマホ（長さ W×0.24、96px まで）を寝かせ、マイクのある端をスピーカーへ。間に「50cm くらい」の寸法線（84px）。言葉：マイクをスピーカーに向ける／スマホ／50cm くらい／台にのせる。広い画面では、ひとまとまりを真ん中に寄せる
- 客席（遠い絵・引き）：左端に小さなステージ（幅 W×0.19。アンプ・ドラム・シンバル・マイクスタンド）、絵の幅の半分より広い床、右の小さな台にスマホ（アンプの前の 6 割の大きさ。マイクのある端をステージへ）。床にステージから台までの目盛り。音の波は離れるほど大きく広がる3本。言葉：ステージ／お客さんが立つあたり／マイクをステージに向ける／スマホ
- 動きのための class：il-scene・il-phone・il-dim・il-wave（data-i 0〜2）・il-labels。動かす物の基準点は data-ox・data-oy（ui.js が transform-box: view-box と transform-origin にする）
- 文字：SVG の text（css で和文 Zen Kaku Gothic New 500、数字 .il-n は Big Shoulders 700）。12px（50cm だけ 14px）

### 画面（js/ui.js・css/app.css）
- 置く前の画面の並び：見出しの帯 → タブ（2行：名前／目的「バンドの中での聞こえ方」「アンプやつまみの違い」）→ 置き方の絵（.illust[data-illust][role=img][aria-label]）→ 見出し（1行。.idle-lead、clamp(24px, (100vw−32px)/13.4, 28px)。収まらない狭い画面だけ fitLead が「、」の後ろで折る。**高さ 760px 以下では出さない**）→（アンプの前：比べる相手）→ いまの音（図は最小 80px）→ 手順 → **名前の欄（会場名／アンプの名前。任意の欄なので手順の下。送れば届く）** → 録るボタンの帯（下に貼り付け。今までどおり）
- 客席で録った物が1つでもあるとき（単体が「済み」など）は、置き方の絵を出さない（もう置いてある。手順の「済み」と次の手順を見せる）。アンプの前の絵は録りかけに関係なく出す
- 録るボタンの帯の地は、::before の板で画面の左右の端まで伸ばす（影では、図の端の目印が帯の横から透けて見えた）。置く前の画面の #app は overflow-x: hidden
- 絵の高さは客席・アンプの前で同じ：148px（高さ 801px 以上）／132px（800px 以下）／116px（680px 以下）。高さ 600px 以下では絵を省く（代わりに見出しが出る。要点は録るボタンの下の案内に残る）。見出しは高さ 601〜760px では出さない（読み上げ用の見出しは、上の帯の名前 .brand の role="heading" が受け持つ）。高さ 620px 以下では、図と音量のまとまりの最小の高さを 124px（図は 60px 以上）にする。css では、これらの @media を .illust の基本の決まりより後ろに書く。名前の欄は手順の行の下（置く前の箱に scroll-padding-bottom: 220px）。客席で録った物が1つでもあるときは絵を出さない。絵が低くて「スマホ」の文字を置く高さ（間 6px 以上）が無いときは、「マイクを〜に向ける」の頭に「スマホの」を入れて、別の「スマホ」は出さない
- アンプの前の置く前の画面では、「比べる相手」の行をいまの音の上に置く（絵の分だけ下がって、低い画面で録るボタンの帯の後ろに隠れたため）
- 置く前の画面では #app に data-scroll-y を付ける（入りきらない分を縦に送る箱であることを、写しの送り位置の控えと試験の判定に伝える）
- `drawIllust(box)`：箱の実寸が変わったときだけ描き直す（ResizeObserver。動きの途中で作り直さない）。描き直したときは `illustDrawn` が、待っていた入りの動きを始めるか、途中なら続きから動かす
- 絵の動き（`illustMotion`・`playIllust`。入ったとき・タブを切り替えたときに1回。くり返さない）：①場面 opacity+translateY(4px) 250ms → ②スマホ translateX(28px)→0 350ms（150ms 後）→ ③寸法線・床の目盛り scaleX(0)→1 300ms（450ms 後）→ ④波3本 opacity 0→1→0.5・scale(0.8)→1 320ms（700ms 後から 70ms ずつ）。全体約 1.2 秒。終わると波は opacity 0.5 で残る
  - 「入ったとき」：起動・一覧や結果などから置く前の画面に来たとき。録音から戻ったときは動かさない（客席で単体を録ったあとは、絵そのものを出さない）
  - 描き直し（マイクの準備の知らせなど）が動きの途中に来たら、始まりからの時間（since）で続きから動かす（1.3 秒の間）
  - タブの切り替え（`swapIllust`）：前の絵の写し（.il-old）が選んだタブの向きへ送り出され（客席→アンプの前は左へ、逆は右へ）、新しい絵が反対から入る（`--dur-illust-swap` 280ms、ease-in-out）。そのあと②〜④（100ms 後から）。箱は overflow: hidden
  - 動きを減らす設定：送り出さず、opacity だけ 150ms 以内・遅らせない（motion.js の anim の決まり）
- 試験：tests/ui/illust_test.py（ILLUST GATE。tests/ui/run.sh の最後）。shots/illust_*.png・motion_rec_*.png。ui_test.py の CHECK_JS は、明暗差を測る点が不透明な貼り付けた帯の後ろに隠れているときは測らない（amp_test.py と同じ決まりにそろえた。測らなかった点の数を状態ごとの1行に出す）

## 追加：結果の画面の帯の左の「戻る」ボタン（12/15）
- 結果の画面（客席・アンプの前）の帯の左に `[data-act=hd-back]`（`hdBackHtml(r)`）。押すと `onBack()`＝端末の「戻る」と同じ動き
  - 録った結果（r.live）：最初の画面へ。まだ記録に残していなければ、1回目は注意（「まだ記録に残していません。もう一度戻ると…」）だけ出し、2回目で結果と録音を捨てて戻る
  - 一覧から開いた記録：記録の一覧へ。持ち帰った結果：閉じて元の画面へ
- 読み上げ用の名前（aria-label）は行き先で変わる：「最初の画面に戻る」「記録の一覧に戻る」「この結果を閉じる」
- 見た目：44px 四方の矢印。幅 440px 以上の画面では、矢印の横に言葉（最初へ／一覧へ／閉じる）も出す（狭い画面で出すと、帯の2行が読めなくなるため）
- 試験：tests/ui/back_test.py（BACK GATE）


## 追加：割れの見方と、録った音をファイルにする（2026-12-22）
```js
// analysis.js
export const CLIP_LEVEL = 0.999;      // 割れ＝|x| がこれ以上（天井に当たった所）。天井の手前で止まった大きな音は割れではない
export const CLIP_RATIO = 0.001;      // 録音全体の注意（*_clipped）と、録音中の印（直近 0.5 秒）の両方で使う割合
export const isClipSample = (v) => boolean
export function clipRatioOf(pcm)      // → 天井に当たったサンプルの割合（analyzeTake の clipRatio と同じ数え方）
export function createClipWatch(sampleRate, winSec = 0.5)
//   → { push(chunk), total, ignoreUntil(at), count(), clipping() }。engine.js の録音中の印
// LEVELS から loudPeak を外した。音量計の「大きすぎる」は clipping のときだけ（ピーク −1dBFS では出さない）

// engine.js
// startTake：ここから 0.3 秒（CLIP_GRACE）と、それより前に受け取った音は、割れの印に数えない（録るボタンを押した指の音）
// stopTake：録音の頭 0.2 秒・尻 0.25 秒を落とす（押した指の音）。自動で止めた録音は頭だけ。落としたあと 1 秒に満たない録音は落とさない
// _trim：{ head, tail, minKeep }（確認用）

// wav.js（新）
export function encodeWav(pcm, sampleRate)   // → Uint8Array（WAV・16bit・モノラル。±1 を越える値は ±1）
export function safeName(s)                  // ファイルの名前に使える字だけにする
export function stampOf(ms)                  // → '20261221-2105'
export function exportList(res)              // → [{ name, pcm, sampleRate }]。アンプの前は1つ（amp_名前_日時.wav）、客席は2つ（seat_会場_日時_solo/band.wav）
```
- 画面：結果のスクロールのいちばん下に「録った音をファイルにする」（data-act=export）。録音が端末にあるときだけ。押すと端末の「ダウンロード」へ（2つのときは 0.4 秒あける）。知らせの1行にファイルの名前
- 記録を開いたとき（一覧から）：端末にある録音から clipRatio を測り直し、割れの注意を出し直す。新しく比べるときも、比べる相手の録音が端末にあれば測り直す
