// illust.js：置く前の画面の「置き方の絵」（客席／アンプの前）。SVG を文字列で作る。外部の素材・画像なし。
// 見た目の決まり（ref/DESIGN.md）：2色刷りの線画。線は紙白・1.5px・角は丸めない（スマホだけは角の丸い板）。スマホだけ紙白の塗り（主役）。
// スマホのマイクのある端に、朱の小さな点を1つ（「ここで録る」。朱はここ1か所だけ）。青は使わない。四隅に見当（トンボ）。
// 絵の中の文字は SVG の text（和文 Zen Kaku Gothic New、数字と単位は Big Shoulders）。12px 以上。
// 大きさ：W×H の実寸（px）で描く（viewBox も同じ大きさ。文字と線の太さが拡大縮小されない）。
// 動き（js/ui.js の playIllust）のために、部品を次の class でまとめる：
//   il-scene（場面：キャビネット／ステージとバンド・床・台）、il-phone（スマホと朱の点）、
//   il-dim（アンプ：50cm の寸法線／客席：ステージからスマホまでの床の目盛り）、il-wave（音の波の弧。3本。data-i が順番）、il-labels（添える言葉）
// 動かす部品の基準点は data-ox・data-oy（px）に書く（ui.js が transform-origin にする）。

const PAPER = '#EFE9DC', WEAK = '#A8A297', RED = '#FF4A1C', GROUND = '#121110';
const SW = 1.5;           // 線の太さ（そろえる）
const f1 = (v) => (Math.round(v * 10) / 10).toString();

// 線（紙白・1.5px・端は切りっぱなし・角はとがらせる）
const ln = (d, extra = '') => `<path d="${d}" fill="none" stroke="${PAPER}" stroke-width="${SW}" stroke-linecap="butt" stroke-linejoin="miter"${extra}/>`;
const rect = (x, y, w, h, extra = '') => `<rect x="${f1(x)}" y="${f1(y)}" width="${f1(w)}" height="${f1(h)}" fill="none" stroke="${PAPER}" stroke-width="${SW}"${extra}/>`;
// 見当（トンボ）：今ある図と同じ形（十字と丸）。絵の枠の内側に置く
function marks(W, H) {
  let s = '';
  const k = 8;
  for (const [x, y] of [[k, k], [W - k, k], [k, H - k], [W - k, H - k]]) s += `<path d="M${x - 7} ${y} H${x + 7} M${x} ${y - 7} V${y + 7}" stroke="${PAPER}" stroke-width="1" fill="none" opacity="0.55"/><circle cx="${x}" cy="${y}" r="3.5" stroke="${PAPER}" stroke-width="1" fill="none" opacity="0.55"/>`;
  return s;
}
// 文字（和文）。anchor：start・middle・end
const label = (x, y, t, { anchor = 'start', weak = false } = {}) =>
  `<text class="il-t" x="${f1(x)}" y="${f1(y)}" text-anchor="${anchor}" font-size="12" fill="${weak ? WEAK : PAPER}">${t}</text>`;

// スマホ（寝かせて置いた、厚みのある角の丸い板。少し上から見た形）。左の端（マイクのある端）を x0 に、置いた面の高さを y0 にする。
// 長さ L。奥行き（幅）は L×0.46 を斜めに縮めて描く（行列で写すので、角の丸みも同じ向きにゆがむ）。
// 画面は地の色の窓（紙白の枠が残る）。朱の点はマイクのある端。戻り値：{ svg, mic: [x, y], top: 上端の y, right: 右端の x }
function phone(x0, y0, L) {
  const D = L * 0.46, dx = D * 0.4, dy = -D * 0.5, th = Math.max(3, Math.round(L * 0.07)), r = L * 0.09;
  const k1 = dx / D, k2 = dy / D;
  const M = (yb) => `matrix(1 0 ${f1(k1 * 100) / 100} ${f1(k2 * 100) / 100} ${f1(x0)} ${f1(yb)})`;
  const at = (u, v, yb) => [x0 + u + v * k1, yb + v * k2];
  const yt = y0 - th;
  const b = D * 0.15, e1 = L * 0.13, e2 = L * 0.08;
  const mic = at(L * 0.065, D / 2, yt);
  const svg = `<g class="il-phone" data-ox="${f1(x0)}" data-oy="${f1(y0)}">`
    + `<rect x="0" y="0" width="${f1(L)}" height="${f1(D)}" rx="${f1(r)}" transform="${M(y0)}" fill="${PAPER}"/>`
    + `<rect x="0" y="0" width="${f1(L)}" height="${f1(th)}" transform="translate(${f1(x0)} ${f1(yt)})" fill="${PAPER}"/>`
    + `<rect x="0" y="0" width="${f1(L)}" height="${f1(D)}" rx="${f1(r)}" transform="${M(yt)}" fill="${PAPER}" stroke="${GROUND}" stroke-width="1" vector-effect="non-scaling-stroke"/>`
    + `<rect x="${f1(e1)}" y="${f1(b)}" width="${f1(L - e1 - e2)}" height="${f1(D - 2 * b)}" rx="${f1(r * 0.5)}" transform="${M(yt)}" fill="${GROUND}"/>`
    + `<circle cx="${f1(mic[0])}" cy="${f1(mic[1])}" r="2.5" fill="${RED}"/>`
    + `</g>`;
  return { svg, mic, top: yt + dy, right: x0 + L + dx };
}
// 台：天板と脚2本だけ。天板の左端を x0、上面の高さを y0 にする。幅 w、床の高さ fy
function stand(x0, y0, w, fy) {
  return rect(x0, y0, w, 5) + ln(`M${f1(x0 + 8)} ${f1(y0 + 5)} V${f1(fy)} M${f1(x0 + w - 8)} ${f1(y0 + 5)} V${f1(fy)}`);
}
// 音の波の弧（中心 cx・cy、半径 r、上下の広がり hh）。右へ向かう弧
function arc(cx, cy, r, hh, i) {
  const t = Math.asin(Math.min(0.95, hh / r)), x = cx + r * Math.cos(t), y1 = cy - r * Math.sin(t), y2 = cy + r * Math.sin(t);
  return `<path class="il-wave" data-i="${i}" data-ox="${f1(cx)}" data-oy="${f1(cy)}" d="M${f1(x)} ${f1(y1)} A${f1(r)} ${f1(r)} 0 0 1 ${f1(x)} ${f1(y2)}" fill="none" stroke="${PAPER}" stroke-width="${SW}" stroke-linecap="butt"/>`;
}
// 「マイクを〜に向ける」の文字（右上）と、そこから朱の点へ下ろす細い引き出し線。「スマホ」の文字はスマホの右上
// minLeft：文字がこれより左に出るなら「マイクを」の後ろで2行にする（狭い画面で、左の絵にふれないように）
function micLabel(W, text, ph, minLeft = 0) {
  const right = W - 26;
  let two = right - text.length * 12 < minLeft;
  // 絵が低くて、「マイクを〜に向ける」の下に「スマホ」の文字を置く高さ（間 6px 以上）が残らないときは、
  // 文の頭に「スマホの」を入れて、別の「スマホ」の文字は出さない（続けて「…向けるスマホ」と読めたり、文字どうしが重なったりしないように）
  const tight = ph.top - 6 - 12 < (two ? 33 : 22) + 8;
  if (tight && !two && right - (text.length + 4) * 12 < minLeft) two = true;     // 「スマホの」を足すと1行に入らないなら、2行にする
  const rows = two ? [(tight ? 'スマホの' : '') + text.slice(0, 4), text.slice(4)] : [(tight ? 'スマホの' : '') + text];
  const left = right - Math.max(...rows.map((t) => t.length)) * 12, y0 = two ? 33 : 22;
  const x = Math.max(left + 6, Math.min(right - 6, ph.mic[0]));
  // 点の真上なら縦の線、文字の外なら折れ線（文字の下を通って点の上へ）
  const d = Math.abs(x - ph.mic[0]) < 0.5 ? `M${f1(x)} ${y0 + 7} V${f1(ph.mic[1] - 5)}` : `M${f1(x)} ${y0 + 7} V${y0 + 11} L${f1(ph.mic[0])} ${f1(ph.mic[1] - 5)}`;
  return rows.map((t, i) => label(right, y0 - (rows.length - 1 - i) * 15, t, { anchor: 'end' })).join('')
    + `<path class="il-lead" d="${d}" fill="none" stroke="${PAPER}" stroke-width="1" stroke-linecap="butt"/>`
    + (tight ? '' : label(ph.right - 2, ph.top - 6, 'スマホ', { anchor: 'end' }));
}

// アンプの前（近い絵）：絵の高さいっぱいのアンプ（ヘッドとキャビネット）と、すぐ前の台の大きなスマホ。間に 50cm の寸法線。
// スピーカーから音の波。広い画面では、ひとまとまりを真ん中に寄せる
function ampSvg(W, H) {
  const fy = H - 24, top = 10, hh = 16;
  const ct = top + hh + 2;                    // キャビネットの上端
  const cw = Math.round(Math.min(W * 0.3, (fy - top) * 0.95));
  const L = Math.round(Math.min(W * 0.24, 96));
  const gap = 84;                             // 50cm くらい（スピーカーの前の面 → スマホのマイクのある端）
  const ph0 = phone(0, 0, L), pw = ph0.right;  // スマホの見かけの幅
  const span = cw + gap + pw + 8;
  const cx0 = 18 + Math.max(0, Math.round((W - 36 - span) / 2)), xr = cx0 + cw;
  const cy = ct + (fy - ct) * 0.5;            // スピーカーの中心の高さ
  const px = xr + gap, st = Math.round(cy + 10);   // 台の上面：スマホがスピーカーの高さに来る
  const hx = cx0 + cw / 2;
  const cab = rect(cx0, top, cw, hh)
    + ln(`M${f1(hx - 12)} ${top} V${top - 5} H${f1(hx + 12)} V${top}`)
    + ln(`M${f1(xr)} ${top + 5} h4 M${f1(xr)} ${top + 8} h4 M${f1(xr)} ${top + 11} h4`)   // 前の面のつまみ（横から見た形）
    + rect(cx0, ct, cw, fy - ct)
    + ln(`M${f1(xr - 6)} ${ct} V${fy}`)
    + [[cx0, ct, 1, 1], [xr, ct, -1, 1], [cx0, fy, 1, -1], [xr, fy, -1, -1]].map(([x, y, sx, sy]) => ln(`M${f1(x + sx * 9)} ${f1(y)} V${f1(y + sy * 9)} H${f1(x)}`)).join('')
    + ln(`M${f1(xr - 6)} ${f1(cy - (fy - ct) * 0.36)} L${f1(xr - 30)} ${f1(cy - 7)} V${f1(cy + 7)} L${f1(xr - 6)} ${f1(cy + (fy - ct) * 0.36)}`)
    + rect(xr - 40, cy - 9, 10, 18);
  const floor = ln(`M10 ${fy} H${W - 10}`);
  const sx0 = px - 4, sw = pw + 8;
  const scene = `<g class="il-scene">${cab}${floor}${stand(sx0, st, sw, fy)}</g>`;
  const dimY = Math.round(st + (fy - st) * 0.5);
  const dim = `<g class="il-dim" data-ox="${f1(xr)}" data-oy="${dimY}">${ln(`M${f1(xr + 1)} ${dimY - 7} V${dimY + 7} M${f1(xr + 1)} ${dimY} H${f1(px)} M${f1(px)} ${dimY - 7} V${dimY + 7}`)}</g>`;
  let waves = '';
  for (let i = 0; i < 3; i++) {     // 弧は寸法線より上に収める
    const r = 12 + (gap - 26) * (i / 2);
    waves += arc(xr, cy, r, Math.min(r * 0.55, dimY - 10 - cy), i);
  }
  const ph = phone(px, st, L);
  // 「50cm くらい」は、床の線の下の言葉の段に置く（寸法線の真下。床の線と重ねない）
  const labels = `<g class="il-labels">`
    + micLabel(W, 'マイクをスピーカーに向ける', ph, xr + 14)
    + `<text class="il-t" x="${f1(xr + gap / 2)}" y="${H - 6}" text-anchor="middle" font-size="12" fill="${PAPER}"><tspan class="il-n" font-size="14">50cm</tspan><tspan dx="3">くらい</tspan></text>`
    + label(Math.min(sx0 + sw / 2 + 10, W - 26 - 30), H - 6, '台にのせる', { anchor: 'middle', weak: true })
    + `</g>`;
  return { body: scene + dim + waves + ph.svg + labels };
}

// 客席（遠い絵）：左端に小さなステージとバンド、絵の幅の半分より広い床、右に小さな台とスマホ。
// ステージから、離れるほど大きく広がる音の波
function seatSvg(W, H) {
  const fy = H - 24;
  const sw = Math.round(Math.min(W * 0.19, 96)), sh = 10, sx = 16, sTop = fy - sh;
  // バンド（ごく単純な線の形）：ベースアンプ、ドラム（バスドラムとシンバル）、マイクスタンド
  const ax = sx + 4, aw = 12, ah = 17;
  const amp = rect(ax, sTop - ah, aw, ah) + `<circle cx="${f1(ax + aw / 2)}" cy="${f1(sTop - ah * 0.42)}" r="3.5" fill="none" stroke="${PAPER}" stroke-width="${SW}"/>`;
  const dx = sx + sw * 0.47, dr = 8;
  const drum = `<circle cx="${f1(dx)}" cy="${f1(sTop - dr)}" r="${dr}" fill="none" stroke="${PAPER}" stroke-width="${SW}"/>`
    + ln(`M${f1(dx + dr + 4)} ${sTop} V${f1(sTop - 24)} M${f1(dx + dr - 3)} ${f1(sTop - 26)} L${f1(dx + dr + 11)} ${f1(sTop - 23)}`);
  const mx = sx + sw - 6;
  const mic = ln(`M${f1(mx)} ${sTop} V${f1(sTop - 22)} L${f1(mx - 6)} ${f1(sTop - 26)} M${f1(mx - 4)} ${sTop} H${f1(mx + 4)}`)
    + `<rect x="${f1(mx - 9)}" y="${f1(sTop - 29)}" width="5" height="3" fill="${PAPER}" transform="rotate(34 ${f1(mx - 7)} ${f1(sTop - 27)})"/>`;
  const stage = rect(sx, sTop, sw, sh);
  const floor = ln(`M10 ${fy} H${W - 10}`);
  // 台とスマホ（アンプの前の絵の 6 割くらい。右へ）
  const L = Math.round(Math.min(W * 0.24, 96) * 0.6);
  const ph0 = phone(0, 0, L), tw = ph0.right + 8, tx = W - 18 - tw, tTop = fy - 22, px = tx + 4;
  const scene = `<g class="il-scene">${stage}${amp}${drum}${mic}${floor}${stand(tx, tTop, tw, fy)}</g>`;
  // 距離：ステージの前からスマホの台まで、床に目盛り（ステージの側から伸びる）
  const d0 = sx + sw + 6, d1 = tx - 6;
  let ticks = '';
  for (let x = d0; x <= d1; x += 12) ticks += `M${f1(x)} ${fy - 4} V${fy}`;
  const dim = `<g class="il-dim" data-ox="${f1(d0)}" data-oy="${fy}">${ln(ticks)}</g>`;
  // 音の波：ステージの高さから、スマホへ向かって3本。離れるほど大きく広がる
  const wx = mx + 2, wy = fy - 24, reach = px - wx - 6;
  let waves = '';
  [[0.3, 8], [0.6, 14], [0.92, 20]].forEach(([k, hh], i) => { waves += arc(wx, wy, reach * k, hh, i); });
  const ph = phone(px, tTop, L);
  const labels = `<g class="il-labels">`
    + label(26, H - 6, 'ステージ', { weak: true })
    + label(W - 26, H - 6, 'お客さんが立つあたり', { anchor: 'end', weak: true })
    + micLabel(W, 'マイクをステージに向ける', ph)
    + `</g>`;
  return { body: scene + dim + waves + ph.svg + labels };
}

export const ILLUST_LABEL = {
  amp: '置き方の絵。アンプのスピーカーの正面、50cmくらい離れた台の上に、スマホを寝かせて置く。マイクのある端をスピーカーに向ける。',
  seat: '置き方の絵。ステージから離れた、お客さんが立つあたりの台の上に、スマホを置く。マイクのある端をステージに向ける。',
};

// 絵の SVG（W×H の実寸）。kind：'amp'・'seat'
export function illustSvg(kind, W, H) {
  const { body } = kind === 'amp' ? ampSvg(W, H) : seatSvg(W, H);
  return `<svg class="il-svg" data-kind="${kind}" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" aria-hidden="true">${marks(W, H)}${body}</svg>`;
}
