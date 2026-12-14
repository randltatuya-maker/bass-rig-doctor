"""画面の確認（UI GATE）。
index.html?mock=1 を 390×844 と 360×740 で開き、各状態へ実際に操作して進み、状態ごとに
スクリーンショット（tests/ui/shots/）を撮って、次を判定する（考え方は ref/check_ref.py から）：
  はみ出し／文字と地の明るさの差（4.5:1、24px以上は3:1）／押す所44px以上／文字の実寸11px以上／
  文字どうしの重なり／実際に描かれた書体（Zen Kaku Gothic New と Big Shoulders だけ）／コンソールのエラーなし／
  結果の判定が、同じ見本の音を analysis.js にかけた結果と一致すること。
最後に UI GATE: PASS か NG を出す（NG は終了コード1）。
"""
import asyncio, contextlib, json, os, socket, subprocess, sys, time
from playwright.async_api import async_playwright

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SHOTS = os.path.join(ROOT, "tests", "ui", "shots")
VIEWPORTS = [(390, 844), (360, 740)]
EXPECTED_MOCK = "前前埋混混"   # mock-engine.js の見本の音が狙う判定

CHECK_JS = r"""
() => {
  const vw = innerWidth, vh = innerHeight;
  const out = {overflow: [], clip: [], contrast: [], tap: [], small: [], overlap: [], texts: 0, chars: 0, boldChars: 0, jpChars: 0, jpBold: 0};
  const boxes = [];
  // 貼り付けた帯（sticky / fixed）のうち、地が不透明なものの矩形
  const stuck = [];
  for (const el of document.querySelectorAll("body *")) {
    const cs0 = getComputedStyle(el); if (cs0.position !== "sticky" && cs0.position !== "fixed") continue;
    if (cs0.display === "none" || cs0.visibility === "hidden" || el.closest("[aria-hidden='true']")) continue;
    const m0 = cs0.backgroundColor.match(/rgba?\(([^)]+)\)/); const p0 = m0 ? m0[1].split(/[ ,\/]+/).map(Number) : null;
    if (!p0 || (p0.length > 3 && p0[3] <= 0.5)) continue;
    const r0 = el.getBoundingClientRect(); if (r0.width && r0.height) stuck.push({el, l: r0.left, r: r0.right, t: r0.top, b: r0.bottom});
  }
  const de = document.documentElement;
  if (de.scrollWidth > vw + 0.5) out.overflow.push("page scrollWidth " + de.scrollWidth);
  if (de.scrollHeight > vh + 0.5) out.overflow.push("page scrollHeight " + de.scrollHeight);
  const lum = (c) => { const a = c.map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2]; };
  const parse = (s) => { const m = s && s.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[ ,\/]+/).map(Number); return {rgb: p.slice(0, 3), a: p.length > 3 ? p[3] : 1}; };
  const cr = (a, b) => { const l1 = lum(a), l2 = lum(b); return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05); };
  const sel = (e) => { const t = (e.textContent || "").trim().slice(0, 14); return e.tagName.toLowerCase() + "「" + t + "」"; };
  // 縦に送る箱（data-scroll-y）の中は、その箱の見えている範囲で判定する
  const view = (e) => { const sc = e.closest("[data-scroll-y]"); if (!sc) return {l: 0, t: 0, r: vw, b: vh, sc: null}; const r = sc.getBoundingClientRect(); return {l: r.left, t: r.top, r: r.right, b: r.bottom, sc}; };
  const visible = (e) => { const cs = getComputedStyle(e); return cs.visibility !== "hidden" && cs.display !== "none" && +cs.opacity !== 0; };
  const bgAt = (el, x, y) => {
    const stack = document.elementsFromPoint(x, y);
    for (const s of stack) {
      if (s !== el && el.contains(s)) continue;
      if (s instanceof SVGElement && !(s instanceof SVGSVGElement)) {
        if (s === el || s.tagName === "text") continue;
        const cs = getComputedStyle(s); const f = cs.fill;
        if (f && f.startsWith("url")) {
          const id = (f.match(/#([^"')]+)/) || [])[1]; const pt = id && document.getElementById(id); const base = pt && pt.querySelector("rect");
          if (!base) continue;
          return "pattern";
        }
        const p = parse(f); if (p && p.a > 0.5) return p.rgb; continue;
      }
      const p = parse(getComputedStyle(s).backgroundColor); if (p && p.a > 0.5) return p.rgb;
    }
    return [255, 255, 255];
  };
  // 見出しを行ごとの span（動きのため）で包んだときも、改行を入れた所以外で折り返していないかを見る
  for (const h of document.querySelectorAll("h1")) {
    if (!visible(h) || [...h.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
    const fs = parseFloat(getComputedStyle(h).fontSize), tops = [];
    const tw = document.createTreeWalker(h, NodeFilter.SHOW_TEXT);
    for (let n = tw.nextNode(); n; n = tw.nextNode()) { if (!n.textContent.trim()) continue; const rg = document.createRange(); rg.selectNodeContents(n); for (const q of rg.getClientRects()) if (q.width > 1) tops.push(q.top); }
    tops.sort((a, b) => a - b); let nl = tops.length ? 1 : 0; for (let i = 1; i < tops.length; i++) if (tops[i] - tops[i - 1] > fs * 0.5) nl++;
    const want = h.querySelectorAll("br").length + 1;
    if (nl > want) out.overlap.push(sel(h) + " 見出しが " + nl + " 行に折り返している（改行は " + want + " 行）");
  }
  for (const e of document.querySelectorAll("body *")) {
    if (e.closest("noscript")) continue;
    const r = e.getBoundingClientRect(); if (!r.width || !r.height) continue;
    if (!visible(e)) continue;
    const V = view(e);
    const outOfView = V.sc && (r.bottom <= V.t || r.top >= V.b);   // 送れば見える所（いまは隠れている）
    if (r.right > vw + 0.5 || r.left < -0.5) out.overflow.push(sel(e) + " x " + r.left.toFixed(1) + "–" + r.right.toFixed(1));
    if (!V.sc && (r.bottom > vh + 0.5 || r.top < -0.5)) out.overflow.push(sel(e) + " y " + r.top.toFixed(1) + "–" + r.bottom.toFixed(1));
    if (V.sc === e && (r.bottom > vh + 0.5 || r.top < -0.5)) out.overflow.push(sel(e) + " 送る箱 y " + r.top.toFixed(1) + "–" + r.bottom.toFixed(1));
    const cs = getComputedStyle(e);
    if (!(e instanceof SVGElement) && (e.scrollWidth > e.clientWidth + 1) && cs.overflow !== "visible" && cs.overflowX !== "visible") out.clip.push(sel(e) + " 幅 " + e.scrollWidth + ">" + e.clientWidth);
    const isTap = e.tagName === "BUTTON" || e.tagName === "A" || (cs.cursor === "pointer" && !e.closest("button,a"));
    if (isTap && (r.height < 44 || r.width < 44)) out.tap.push(sel(e) + " " + r.width.toFixed(0) + "×" + r.height.toFixed(0));
    if (e.tagName === "INPUT" || e.tagName === "TEXTAREA") { if (parseFloat(cs.fontSize) < 16) out.small.push(sel(e) + " 入力欄 " + cs.fontSize); continue; }
    const tn = [...e.childNodes].find(n => n.nodeType === 3 && n.textContent.trim());
    if (!tn) continue;
    if (outOfView) continue;
    out.texts++;
    const isSvg = e instanceof SVGElement; const fg = parse(isSvg ? cs.fill : cs.color); if (!fg) continue;
    const nChars = [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent.replace(/\s/g, "")).join("").length;
    out.chars += nChars; if (+cs.fontWeight >= 700) out.boldChars += nChars;
    if (!/^['"]?Big Shoulders/.test(cs.fontFamily)) { out.jpChars += nChars; if (+cs.fontWeight >= 700) out.jpBold += nChars; }
    const range = document.createRange(); range.selectNodeContents(tn);
    const rr = range.getBoundingClientRect();
    const fs = parseFloat(cs.fontSize); const need = fs >= 24 ? 3 : 4.5;
    let real = fs; if (isSvg) { const sv = e.ownerSVGElement, vb = sv.viewBox.baseVal; if (vb && vb.width) real = fs * sv.getBoundingClientRect().width / vb.width; }
    if (real < 11) out.small.push(sel(e) + " " + real.toFixed(1) + "px");
    const br = isSvg ? e.getBoundingClientRect() : rr; const lines = isSvg ? 1 : Math.max(1, Math.round(br.height / (parseFloat(cs.lineHeight) || fs * 1.5)));
    const slack = isSvg ? real * 0.1 : Math.max(0, (br.height / lines - fs) / 2);
    // 送る箱の中の文字は、箱の見えている範囲に切り取ってから重なりを調べる（箱の外へ送られて見えていない部分は、ほかの文字と重ならない）
    { const bx = {e, l: br.left + 1, r: br.right - 1, t: br.top + slack + 1, b: br.bottom - slack - 1};
      if (V.sc) { bx.t = Math.max(bx.t, V.t); bx.b = Math.min(bx.b, V.b); }
      // 下や上に貼り付けた操作の帯（position: sticky / fixed で、地が不透明なもの。例：置く前の画面の録るボタンの帯）の後ろへ
      // 送られて隠れている部分は、帯の矩形で切り取ってから重なりを調べる。帯からはみ出して見えている部分は、今までどおり調べる
      for (const k of stuck) {
        if (k.el === e || k.el.contains(e) || bx.r <= k.l || bx.l >= k.r || bx.b <= k.t || bx.t >= k.b) continue;
        const above = k.t - bx.t, below = bx.b - k.b;
        if (above > 0 && above >= below) bx.b = Math.min(bx.b, k.t); else if (below > 0) bx.t = Math.max(bx.t, k.b); else bx.b = bx.t;
      }
      if (bx.b - bx.t > 1) boxes.push(bx); }
    // 見出しは、改行を入れた所以外で折り返さない（「許可が / が」のような1字だけの行を見つける）
    if (e.tagName === "H1") { const tops = new Set([...range.getClientRects()].filter(q => q.width > 1).map(q => Math.round(q.top))); const want = e.querySelectorAll("br").length + 1; range.selectNodeContents(e); const all = new Set([...range.getClientRects()].filter(q => q.width > 1).map(q => Math.round(q.top))); if (all.size > want) out.overlap.push(sel(e) + " 見出しが " + all.size + " 行に折り返している（改行は " + want + " 行）"); range.selectNodeContents(tn); }
    // 押す所の文字は1行に収める（「録り直 / す」のような折り返しを見つける）
    if (!isSvg && e.closest("button") && lines > 1) out.overlap.push(sel(e) + " ボタンの文字が " + lines + " 行に折り返している");
    const midY = rr.top + rr.height / 2;
    const pts = [[rr.left + 2, midY], [rr.left + rr.width / 2, midY], [rr.right - 2, midY]];
    for (const [x, y] of pts) {
      if (x < 0 || x > vw || y < V.t || y > V.b) continue;
      // 測る点が、不透明な貼り付けた帯（置く前の画面の録るボタンの帯）の後ろに送られて隠れているときは測らない（amp_test.py と同じ決まり。12/14：
      // 置き方の絵が入って、手順の行が帯の後ろへ送られるようになったため）。隠れた点の数は out.hiddenPts に数えて出す
      if (stuck.some(k => { if (k.el.contains(e) || x < k.l || x > k.r || y < k.t || y > k.b) return false; const hit = document.elementFromPoint(x, y); return !!hit && (hit === k.el || k.el.contains(hit)); })) { out.hiddenPts = (out.hiddenPts || 0) + 1; continue; }
      const bg = bgAt(e, x, y); if (bg === "pattern") { out.contrast.push(sel(e) + " 模様の上の文字"); break; }
      const c = cr(fg.rgb, bg); if (c < need) { out.contrast.push(sel(e) + " " + c.toFixed(2) + " < " + need + " (" + fs + "px)"); break; }
    }
  }
  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
    const a = boxes[i], b = boxes[j]; if (a.e.contains(b.e) || b.e.contains(a.e)) continue;
    if (a.l < b.r && b.l < a.r && a.t < b.b && b.t < a.b) out.overlap.push(sel(a.e) + " と " + sel(b.e));
  }
  return out;
}
"""

# 同じ見本の音を analysis.js にかけた結果（ページの中で計算する。画面の値は使わない）
EXPECT_JS = r"""
async ([clip, shared]) => {
  const m = await import('./js/mock-engine.js'), a = await import('./js/analysis.js');
  const au = m.synthMockAudio({ clip });
  const c = a.compareTakes(a.analyzeTake(au.solo, au.sampleRate), a.analyzeTake(au.band, au.sampleRate));
  // 持ち帰るリンクは share.js が差を小数1桁に丸めて載せるので、#d= の結果はその丸めの後で比べる
  const r = (g) => { if (shared) g = Math.round(g * 10) / 10; const x = Math.round(g); return String(Object.is(x, -0) ? 0 : x); };
  return { kanji: c.bands.map(b => a.VERDICT_KANJI[b.verdict]).join(''), gaps: c.bands.map(b => r(b.gapDb)), notes: c.notes,
           words: Object.fromEntries(Object.entries(a.VERDICT_WORD).map(([k, v]) => [v, a.VERDICT_KANJI[k]])) };
}
"""


def free_port():
    with contextlib.closing(socket.socket()) as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


class Gate:
    def __init__(self):
        self.bad = 0; self.lines = []

    def fail(self, label, msg):
        self.bad += 1; print(f"   NG {label}: {msg}")

    def ok(self, label, msg):
        print(f"   ok {label}: {msg}")


async def font_families(pg):
    cdp = await pg.context.new_cdp_session(pg)
    await cdp.send("DOM.enable"); await cdp.send("CSS.enable")
    doc = await cdp.send("DOM.getDocument", {"depth": -1})
    ids = (await cdp.send("DOM.querySelectorAll", {"nodeId": doc["root"]["nodeId"], "selector": "body *:not(input):not(textarea):not(noscript)"}))["nodeIds"]
    fams = {}
    for i in ids:
        try:
            f = await cdp.send("CSS.getPlatformFontsForNode", {"nodeId": i})
        except Exception:
            continue
        for x in f.get("fonts", []):
            fams[x["familyName"]] = fams.get(x["familyName"], 0) + x["glyphCount"]
    await cdp.detach()
    return fams


# 動きが終わるのを待つ（走っている有限の動きが0になるまで。再生の進み具合のような長いものは除く）
SETTLED_JS = """() => document.getAnimations().filter(a => { const t = a.effect && a.effect.getComputedTiming();
  return (a.playState === 'running' || a.playState === 'pending') && t && Number.isFinite(t.endTime) && t.endTime < 5000; }).length === 0"""


async def settle(pg):
    await pg.wait_for_function(SETTLED_JS, timeout=8000)
    await pg.evaluate("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")


async def check_state(gate, pg, name, w, h, errors):
    label = f"{w}x{h} {name}"
    await settle(pg)
    await pg.evaluate("document.fonts.ready")
    await pg.wait_for_timeout(150)
    path = os.path.join(SHOTS, f"{w}x{h}_{name}.png")
    await pg.screenshot(path=path)
    res = await pg.evaluate(CHECK_JS)
    fams = await font_families(pg)
    okf = all(k.startswith("Zen Kaku Gothic New") or k.startswith("Big Shoulders") for k in fams)
    probs = res["overflow"] + res["clip"] + res["contrast"] + res["tap"] + res["small"] + res["overlap"]
    if not okf: probs.append("想定外の書体 " + json.dumps(fams, ensure_ascii=False))
    if errors: probs += ["コンソール: " + e for e in errors]; errors.clear()
    # 太字は全体の3割まで（和文で数える。数字の書体は 700/900 の2段なので除く。見本 ref/ の結果は 13〜24%）
    bold = (res["jpBold"] / res["jpChars"] * 100) if res["jpChars"] else 0
    if bold > 30: probs.append(f"和文の太字が {bold:.0f}%（3割まで）")
    print(f"[{label}] 文字 {res['texts']}か所 / 和文の太字 {bold:.0f}% / 書体 {json.dumps(fams, ensure_ascii=False)} / 帯の後ろに隠れて明暗差を測らなかった点 {res.get('hiddenPts', 0)} / 問題 {len(probs)}")
    for x in probs: gate.fail(label, x)


async def read_verdicts(pg):
    """画面の札（A：カードの漢字／B：行の言葉）を読む"""
    return await pg.evaluate(r"""() => {
      const cards = [...document.querySelectorAll('.card button > span')].map(s => s.textContent.trim());
      const words = [...document.querySelectorAll('.band-row .vw')].map(s => s.textContent.trim());
      const gaps = [...document.querySelectorAll('.band-row .gap')].map(s => s.firstChild.textContent.trim());
      return { cards, words, gaps };
    }""")


async def compare_verdicts(gate, pg, label, clip, view, shared=False):
    exp = await pg.evaluate(EXPECT_JS, [clip, shared])
    got = await read_verdicts(pg)
    if view == "A":
        shown = "".join(got["cards"])
    else:
        shown = "".join(exp["words"].get(wd, "?") for wd in got["words"])
        if got["gaps"] != exp["gaps"]: gate.fail(label, f"dB の表示 {got['gaps']} ≠ 計算 {exp['gaps']}")
    if shown != exp["kanji"]: gate.fail(label, f"画面の判定 {shown} ≠ 計算 {exp['kanji']}")
    else: gate.ok(label, f"画面の判定 {shown} ＝ analysis.js の計算 {exp['kanji']}")
    if not clip and exp["kanji"] != EXPECTED_MOCK: gate.fail(label, f"見本の音の判定が狙い（{EXPECTED_MOCK}）と違う: {exp['kanji']}")
    return exp


async def new_page(browser, w, h, errors, reduced=False):
    ctx = await browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True,
                                    reduced_motion="reduce" if reduced else "no-preference")
    try: await ctx.grant_permissions(["clipboard-read", "clipboard-write"])
    except Exception: pass
    pg = await ctx.new_page()
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errors.append("pageerror " + str(e)))
    return ctx, pg


async def record(pg, act, secs=1.2):
    await pg.click(f"[data-act={act}]")
    await pg.wait_for_selector("#app.rec")
    await pg.wait_for_timeout(int(secs * 1000))


async def run_viewport(gate, browser, base, w, h):
    errors = []
    ctx, pg = await new_page(browser, w, h, errors)
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle .mic:has-text('見本')")
    await pg.wait_for_function("document.querySelector('[data-live-path]') && document.querySelector('[data-live-path]').getAttribute('d').length > 100")
    await pg.fill("#venue", "スタジオ リハ")
    if not await pg.locator("#app.idle").get_by_text("見本の音").count(): gate.fail(f"{w}x{h}", "mock なのに「見本の音」の表示がない")
    await check_state(gate, pg, "01_idle", w, h, errors)

    await record(pg, "rec-solo")
    t = await pg.text_content("[data-time]")
    if not t or ":" not in t: gate.fail(f"{w}x{h}", f"秒数の表示がない: {t}")
    fits = await pg.evaluate("(() => { const t = document.querySelector('[data-time]'); const s = t.ownerSVGElement.getBoundingClientRect(), r = t.getBoundingClientRect(); return r.left >= s.left - 8 && r.right <= s.right + 1; })()")
    if not fits: gate.fail(f"{w}x{h}", "秒数が枠からはみ出している")
    await check_state(gate, pg, "02_rec", w, h, errors)
    await pg.click("[data-act=stop]")
    await pg.wait_for_selector("#app.idle [data-act=rec-band]")
    await pg.wait_for_timeout(300)
    await check_state(gate, pg, "04_idle_after1", w, h, errors)

    await record(pg, "rec-band")
    await pg.click("[data-act=stop]")
    await pg.wait_for_selector("#app.result .band-row")
    await pg.wait_for_timeout(600)
    await check_state(gate, pg, "05_resultB", w, h, errors)
    await compare_verdicts(gate, pg, f"{w}x{h} 結果B", False, "B")

    # 帯を選ぶ → その帯だけ聴く（mock は鳴らすか 'play' を流す）
    await pg.click(".band-row[data-i='3']")
    lbl = await pg.text_content("[data-act=play-band]")
    if "芯だけ聴く" not in (lbl or ""): gate.fail(f"{w}x{h}", f"帯を選んでも聴くボタンが変わらない: {lbl}")
    await pg.click("[data-act=play-band]")
    await pg.wait_for_function("document.querySelector('[data-act=play-band]').textContent.includes('止める')")
    await pg.click("[data-act=play-band]")
    await pg.wait_for_function("document.querySelector('[data-act=play-band]').textContent.includes('だけ聴く')")
    await pg.click("[data-act=src-solo]")
    if await pg.get_attribute("[data-act=src-solo]", "aria-pressed") != "true": gate.fail(f"{w}x{h}", "聴く録音を単体に切り替えられない")
    await pg.click("[data-act=play-all]")
    await pg.wait_for_function("document.querySelector('[data-act=play-all]').textContent.includes('止める')")
    await pg.click("[data-act=play-all]")
    await pg.click(".band-row[data-i='2']")
    await pg.click("[data-act=src-band]")

    await pg.click("[data-act=view]")
    await pg.wait_for_selector(".card button")
    await pg.wait_for_timeout(500)
    await check_state(gate, pg, "06_resultA", w, h, errors)
    await compare_verdicts(gate, pg, f"{w}x{h} 結果A", False, "A")
    if await pg.evaluate("localStorage.getItem('kyakuseki.view')") != "A": gate.fail(f"{w}x{h}", "A を選んだことを覚えていない")

    # 記録に残す
    await pg.click("[data-act=save]")
    await pg.wait_for_selector("#f-memo")
    await pg.fill("#f-memo", "アンプの BASS を動かす前")
    await check_state(gate, pg, "07_save", w, h, errors)
    await pg.click("[data-act=save-do]")
    await pg.wait_for_selector("#app.result .status")
    await check_state(gate, pg, "07b_saved_resultA", w, h, errors)

    # 記録の一覧（開く・消す。消す前に画面の中で確かめる）
    await pg.click(".status-row [data-act=list]")
    await pg.wait_for_selector("#app.list .item")
    await check_state(gate, pg, "08_list", w, h, errors)
    await pg.click(".item [data-act=del]")
    await pg.wait_for_selector(".confirm")
    await check_state(gate, pg, "09_list_confirm", w, h, errors)
    await pg.click("[data-act=del-no]")
    await pg.click(".item [data-act=open]")
    await pg.wait_for_selector("#app.result")
    await pg.wait_for_timeout(500)
    if not await pg.locator("[data-act=play-band]").count(): gate.fail(f"{w}x{h}", "記録から開いた結果で、残した録音を聴けない")
    if not await pg.locator("#app [data-scrub-bar]").count(): gate.fail(f"{w}x{h}", "記録から開いた結果（録音あり）に時間のバーがない")
    await compare_verdicts(gate, pg, f"{w}x{h} 記録から開いた結果", False, "A")

    # 家へ持ち帰る
    await pg.click("[data-act=share]")
    await pg.wait_for_selector("[data-qr] svg")
    await pg.click("[data-act=copy]")
    await pg.wait_for_selector("[data-copy-status]")
    await check_state(gate, pg, "10_share", w, h, errors)
    link = await pg.get_attribute("[data-link]", "data-link")
    if "#d=" not in (link or ""): gate.fail(f"{w}x{h}", "持ち帰るリンクに #d= がない")
    code = link.split("#d=", 1)[1]
    print(f"   持ち帰るリンクの長さ {len(link)} 文字")

    # 一覧で実際に消す
    await pg.click("[data-act=back]")
    await pg.click("[data-act=view]")   # B に戻しておく（覚えている）
    await ctx.close()

    # #d= で開いた結果（新しい端末と同じく、保存も録音もない状態）
    errors2 = []
    ctx, pg = await new_page(browser, w, h, errors2)
    await pg.goto(base + "index.html?mock=1#d=" + code)
    await pg.wait_for_selector("#app.result .no-audio")
    await pg.wait_for_timeout(500)
    if await pg.locator("[data-act=play-band], [data-act=play-all]").count(): gate.fail(f"{w}x{h}", "持ち帰った結果に聴くボタンがある")
    if await pg.locator("#app [data-scrub], #app [data-scrub-bar]").count(): gate.fail(f"{w}x{h}", "持ち帰った結果（録音なし）に時間のバーがある")
    else: gate.ok(f"{w}x{h} #d= の結果", "録音がないので、時間のバーは出ない")
    await check_state(gate, pg, "11_shared_B", w, h, errors2)
    await compare_verdicts(gate, pg, f"{w}x{h} #d= の結果", False, "B", shared=True)
    await pg.click("[data-act=view]")
    await pg.wait_for_selector(".card button")
    await pg.wait_for_timeout(450)
    await check_state(gate, pg, "11b_shared_A", w, h, errors2)
    # この端末に残す → 一覧で消す
    await pg.click("[data-act=save]"); await pg.click("[data-act=save-do]")
    await pg.click(".status-row [data-act=list]")
    await pg.wait_for_selector(".item")
    n0 = await pg.locator(".item").count()
    await pg.click(".item [data-act=del]"); await pg.click("[data-act=del-yes]")
    await pg.wait_for_function(f"document.querySelectorAll('.item').length === {n0 - 1}")
    await check_state(gate, pg, "12_list_after_delete", w, h, errors2)
    await ctx.close()

    # 音割れ
    errors3 = []
    ctx, pg = await new_page(browser, w, h, errors3)
    await pg.goto(base + "index.html?mock=1&case=clip")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]")
    await pg.wait_for_function("document.querySelector('[data-live-path]').getAttribute('d').length > 100")
    await record(pg, "rec-solo", 0.8)
    await pg.wait_for_selector("#app.rec.clipping")
    fill = await pg.get_attribute("[data-recbg]", "fill")
    if not (fill or "").startswith("url("): gate.fail(f"{w}x{h}", "割れているのに地がしま模様になっていない")
    await check_state(gate, pg, "03_clip", w, h, errors3)
    await pg.click("[data-act=stop]")
    await record(pg, "rec-band", 0.5)
    await pg.click("[data-act=stop]")
    await pg.wait_for_selector("#app.result")
    await pg.wait_for_timeout(500)
    exp = await pg.evaluate(EXPECT_JS, [True, False])
    note = await pg.get_attribute(".note[data-note]", "data-note")
    if not exp["notes"] or note != exp["notes"][0]: gate.fail(f"{w}x{h}", f"注意の1行 {note} ≠ 計算 {exp['notes']}")
    else: gate.ok(f"{w}x{h} 音割れの結果", f"注意の1行 {note}")
    await check_state(gate, pg, "05c_result_clip", w, h, errors3)
    await compare_verdicts(gate, pg, f"{w}x{h} 音割れの結果", True, "B")
    await ctx.close()

    # 自動の音量調整が切れていない
    errors4 = []
    ctx, pg = await new_page(browser, w, h, errors4)
    await pg.goto(base + "index.html?mock=1&case=agc")
    await pg.wait_for_selector("#app.idle .agc")
    await check_state(gate, pg, "01b_idle_agc", w, h, errors4)
    await ctx.close()

    # 壊れた持ち帰りのリンク：説明の1行が出て、アドレスからリンクが外れる
    errors5 = []
    ctx, pg = await new_page(browser, w, h, errors5)
    await pg.goto(base + "index.html?mock=1#d=zAAAA")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]")
    await pg.wait_for_timeout(400)
    note = (await pg.locator("#app .note").first.text_content()) if await pg.locator("#app .note").count() else ""
    if "読めませんでした" not in (note or ""): gate.fail(f"{w}x{h}", f"壊れたリンクで説明が出ない（{note!r}）")
    else: gate.ok(f"{w}x{h} 壊れたリンク", "説明の1行が出る")
    if await pg.evaluate("location.hash") != "": gate.fail(f"{w}x{h}", "壊れたリンクがアドレスに残っている")
    await check_state(gate, pg, "14_broken_link", w, h, errors5)

    # 戻るボタン：保存していない結果は1回目で閉じない。2回目で置く前に戻る。アプリの外へは出ない
    await record(pg, "rec-solo", 0.6); await pg.click("[data-act=stop]")
    await pg.wait_for_selector("#app.idle [data-act=rec-band]")
    await record(pg, "rec-band", 0.6); await pg.click("[data-act=stop]")
    await pg.wait_for_selector("#app.result")
    await pg.go_back(); await pg.wait_for_timeout(300)
    st = (await pg.locator("#app .status").first.text_content()) if await pg.locator("#app .status").count() else ""
    if not await pg.locator("#app.result").count() or "まだ記録に残していません" not in (st or ""): gate.fail(f"{w}x{h}", f"戻る1回目で結果が閉じた、または注意が出ない（{st!r}）")
    else: gate.ok(f"{w}x{h} 戻る1回目", "結果のまま、注意が出る")
    await check_state(gate, pg, "15_result_back_warn", w, h, errors5)
    await pg.go_back(); await pg.wait_for_timeout(400)
    if not await pg.locator("#app.idle").count() or "index.html" not in pg.url: gate.fail(f"{w}x{h}", f"戻る2回目で置く前に戻らない（{pg.url}）")
    else: gate.ok(f"{w}x{h} 戻る2回目", "置く前に戻る（アプリの中）")
    await pg.click("[data-act=list]"); await pg.wait_for_selector("#app.list")
    await pg.go_back(); await pg.wait_for_timeout(400)
    if not await pg.locator("#app.idle").count(): gate.fail(f"{w}x{h}", "一覧で戻るを押しても置く前に戻らない")
    else: gate.ok(f"{w}x{h} 一覧で戻る", "置く前に戻る")
    await ctx.close()

    # 持ち帰った結果から「新しく録る」：同じリンクがもう一度開かない
    errors6 = []
    ctx, pg = await new_page(browser, w, h, errors6)
    await pg.goto(base + "index.html?mock=1#d=" + code)
    await pg.wait_for_selector("#app.result")
    await pg.click("[data-act=new]")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]")
    await pg.wait_for_timeout(700)
    if not await pg.locator("#app.idle").count() or await pg.evaluate("location.hash") != "": gate.fail(f"{w}x{h}", "「新しく録る」のあと、持ち帰りのリンクがもう一度開いた・アドレスに残った")
    else: gate.ok(f"{w}x{h} 新しく録る", "置く前のまま、リンクは外れた")
    if errors6: gate.fail(f"{w}x{h}", "コンソールにエラー: " + " | ".join(errors6[:3]))
    await ctx.close()

    # エラー3種
    for code_ in ["denied", "insecure", "nodevice"]:
        errs = []
        ctx, pg = await new_page(browser, w, h, errs)
        await pg.goto(base + f"index.html?mock=1&case={code_}")
        await pg.wait_for_selector(f"[data-error={code_}]")
        await check_state(gate, pg, f"13_error_{code_}", w, h, errs)
        await ctx.close()

    # 動きを減らす設定では、結果へ切り替わるときに動かない
    errs = []
    ctx, pg = await new_page(browser, w, h, errs, reduced=True)
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]")
    await record(pg, "rec-solo", 0.3); await pg.click("[data-act=stop]")
    await record(pg, "rec-band", 0.3); await pg.click("[data-act=stop]")
    await pg.wait_for_selector("#app.result")
    anim = await pg.evaluate("[...document.querySelectorAll('.reg-w,.reg-b')].map(e => getComputedStyle(e).animationName).join(',')")
    if anim and any(a != "none" for a in anim.split(",")): gate.fail(f"{w}x{h}", f"動きを減らす設定でも動いている: {anim}")
    if errs: gate.fail(f"{w}x{h} reduced", "; ".join(errs))
    await ctx.close()


# ---- 時間のバー（聴く場所を選ぶ・同じ所をくり返す） ----
SCRUB_JS = r"""() => { const bar = document.querySelector('#app [data-scrub-bar]'), l = document.querySelector('#app [data-listen]');
  if (!bar) return null;
  const ts = [...document.querySelectorAll('#app .scrub-t')].map(t => t.textContent.trim());
  return { now: +bar.getAttribute('aria-valuenow'), max: +bar.getAttribute('aria-valuemax'), text: bar.getAttribute('aria-valuetext'),
    kind: bar.classList.contains('k-solo') ? 'solo' : 'band', playing: l ? l.dataset.playing : null, times: ts,
    loopLine: (document.querySelector('#app [data-loop-line]') || {}).textContent || null,
    stopBtn: !!document.querySelector('#app [data-act=loop-off]'), selHidden: bar.querySelector('.scrub-sel').hidden,
    bars: bar.querySelector('.sb-on path').getAttribute('d').split('M').length - 1,
    label: document.querySelector('#app [data-act=play-band]').textContent.trim() }; }"""


async def scrub(pg):
    return await pg.evaluate(SCRUB_JS)


async def bar_box(pg):
    return await pg.locator("#app [data-scrub-bar]").bounding_box()


async def tap_bar(pg, f):
    bb = await bar_box(pg)
    await pg.touchscreen.tap(bb["x"] + bb["width"] * f, bb["y"] + bb["height"] / 2)


async def drag_bar(pg, f0, f1):
    bb = await bar_box(pg)
    y = bb["y"] + bb["height"] / 2
    await pg.mouse.move(bb["x"] + bb["width"] * f0, y); await pg.mouse.down()
    await pg.mouse.move(bb["x"] + bb["width"] * f1, y, steps=8)
    await pg.mouse.up()


def parse_loop(text):
    """「0:05–0:07 をくり返し中」→ (5, 7)"""
    import re
    m = re.search(r"(\d+):(\d\d)–(\d+):(\d\d)", text or "")
    return (int(m[1]) * 60 + int(m[2]), int(m[3]) * 60 + int(m[4])) if m else None


async def run_scrub(gate, browser, base, w, h):
    L = f"{w}x{h} 時間のバー"
    errors = []
    ctx, pg = await new_page(browser, w, h, errors)
    def chk(cond, msg, detail=""):
        if cond: gate.ok(L, msg)
        else: gate.fail(L, msg + (f"（{detail}）" if detail else ""))
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]")
    await record(pg, "rec-solo", 0.4); await pg.click("[data-act=stop]")
    await pg.wait_for_selector("#app.idle [data-act=rec-band]")
    await record(pg, "rec-band", 0.4); await pg.click("[data-act=stop]")
    await pg.wait_for_selector("#app.result .band-row")
    await settle(pg)
    st = await scrub(pg)
    chk(st is not None and st["kind"] == "band" and abs(st["max"] - 24) < 0.1 and st["times"] == ["0:00", "0:24"] and st["bars"] == 96 and st["selHidden"] and st["playing"] == "",
        "結果Bにバーが出る（バンド全体・0:00 と 0:24・棒96本・範囲なし・鳴っていない）", str(st))
    # 縦に送れる範囲の外（いつも見える所）にある
    inside = await pg.evaluate("!document.querySelector('#app [data-scrub-bar]').closest('[data-scroll-y]')")
    chk(inside, "バーは送れる範囲の外にある")
    await check_state(gate, pg, "16_scrub_B", w, h, errors)

    # 押す（指で）：その場所から鳴る。まだ鳴らし方を使っていないので「選んでいる帯だけ」
    await tap_bar(pg, 0.5)
    await pg.wait_for_function("document.querySelector('#app [data-listen]').dataset.playing !== ''")
    await pg.wait_for_timeout(300)
    st = await scrub(pg)
    chk(st["playing"] == "dou" and 11.6 <= st["now"] <= 13.2 and st["label"] == "止める", "押すと、その位置（約0:12）から選んでいる帯（胴）だけ鳴る", str(st))
    # 2本目の指（isPrimary でない）は無視する
    n0 = st["now"]
    await pg.evaluate("""() => { const b = document.querySelector('#app [data-scrub-bar]'), r = b.getBoundingClientRect();
      for (const t of ['pointerdown', 'pointerup']) b.dispatchEvent(new PointerEvent(t, { bubbles: true, isPrimary: false, pointerId: 77, pointerType: 'touch', clientX: r.left + 4, clientY: r.top + 10 })); }""")
    await pg.wait_for_timeout(200)
    st = await scrub(pg)
    chk(st["now"] > n0 and st["playing"] == "dou", "2本目の指で押しても、位置は動かない", str(st))

    # なぞる：その範囲をくり返す。1行と「くり返しをやめる」が出る
    await drag_bar(pg, 0.2, 0.3)       # 24秒の 20〜30% ＝ 約4.8〜7.2秒（2.4秒）
    await pg.wait_for_selector("#app [data-loop-line]")
    st = await scrub(pg)
    lp = parse_loop(st["loopLine"])
    # 表示は、始まりを切り捨て・終わりを切り上げ（約4.8〜7.2秒 → 0:04–0:08）。範囲の外の数字を出さず、同じ数字が並ばないように
    chk(lp is not None and lp[0] == 4 and lp[1] == 8 and st["stopBtn"] and not st["selHidden"] and "をくり返し中" in st["loopLine"],
        "なぞると範囲ができ、「0:04–0:08 をくり返し中」と「くり返しをやめる」が出る", str(st))
    await pg.wait_for_timeout(3200)    # 範囲（2.4秒）より長く待つ
    st = await scrub(pg)
    chk(st["playing"] == "dou" and 4.7 <= st["now"] <= 7.3, "範囲より長く待っても鳴り続け、位置は範囲の中", str(st))
    await check_state(gate, pg, "17_scrub_loop", w, h, errors)

    # くり返し中に帯を変える：同じ範囲のまま、新しい帯の音に切り替わる
    await pg.click(".band-row[data-i='3']")
    await pg.wait_for_function("document.querySelector('#app [data-listen]').dataset.playing === 'shin'")
    await pg.wait_for_timeout(250)
    st = await scrub(pg)
    chk(st["playing"] == "shin" and 4.7 <= st["now"] <= 7.3 and st["loopLine"] and st["label"] == "止める", "帯を変えると、鳴っている帯が「芯」になり、位置は範囲の中のまま", str(st))
    # 行を押したときに送られた分を戻してから確かめる（はみ出しの判定は、送る箱で切れて見えない文字も数えるため）
    await pg.evaluate("document.querySelector('#app .res-scroll').scrollTop = 0")
    await check_state(gate, pg, "18_scrub_loop_band_changed", w, h, errors)
    # 全体を聴いている間に帯を変えると、鳴らしたまま選択だけ変わる
    await pg.click("[data-act=play-all]")
    await pg.wait_for_function("document.querySelector('#app [data-listen]').dataset.playing === 'all'")
    await pg.click(".band-row[data-i='2']"); await pg.wait_for_timeout(200)
    st = await scrub(pg)
    chk(st["playing"] == "all" and st["label"] == "胴だけ聴く" and 4.7 <= st["now"] <= 7.3, "全体を聴いている間に帯を変えても、全体のまま鳴り続ける", str(st))
    # 図で見る（結果A）にも、範囲つきのバーが出る
    await pg.click("[data-act=view]"); await pg.wait_for_selector(".card button"); await settle(pg)
    st = await scrub(pg)
    chk(st and st["loopLine"] and st["playing"] == "all", "結果Aにも範囲つきのバーが出て、鳴り続けている", str(st))
    await check_state(gate, pg, "19_scrub_loop_A", w, h, errors)
    await pg.click("[data-act=view]"); await settle(pg)

    # くり返しをやめる：範囲が消えて、鳴り続ける
    await pg.click("[data-act=loop-off]")
    await pg.wait_for_function("!document.querySelector('#app [data-loop-line]')")
    await pg.wait_for_timeout(300)
    st = await scrub(pg)
    chk(st["playing"] == "all" and st["selHidden"] and not st["stopBtn"], "やめると範囲が消え、鳴り続ける", str(st))
    # 範囲の外を押すと、範囲を消してそこから
    await drag_bar(pg, 0.5, 0.65); await pg.wait_for_selector("#app [data-loop-line]")
    await tap_bar(pg, 0.1); await pg.wait_for_timeout(300)
    st = await scrub(pg)
    chk(not st["loopLine"] and st["selHidden"] and 2.2 <= st["now"] <= 3.4 and st["playing"] == "all", "範囲の外を押すと、範囲が消えてそこから鳴る（最後に使った「全体」で）", str(st))

    # タブを変える：止まり、バーがその録音の物になる
    await pg.click("[data-act=src-solo]")
    await pg.wait_for_function("document.querySelector('#app [data-listen]').dataset.playing === ''")
    st = await scrub(pg)
    chk(st["kind"] == "solo" and abs(st["max"] - 12) < 0.1 and st["times"] == ["0:00", "0:12"] and st["now"] == 0, "タブを変えると止まり、バーが単体（0:12）の物に描き替わる", str(st))
    await check_state(gate, pg, "20_scrub_solo", w, h, errors)
    # 止めて、もう一度押すと同じ位置から
    await pg.click("[data-act=play-band]")
    await pg.wait_for_function("document.querySelector('#app [data-listen]').dataset.playing === 'dou'")
    await pg.wait_for_timeout(1500)
    await pg.click("[data-act=play-band]")
    await pg.wait_for_function("document.querySelector('#app [data-listen]').dataset.playing === ''")
    p1 = (await scrub(pg))["now"]
    await pg.wait_for_timeout(400)
    p1b = (await scrub(pg))["now"]
    await pg.click("[data-act=play-band]")
    await pg.wait_for_function("document.querySelector('#app [data-listen]').dataset.playing === 'dou'")
    await pg.wait_for_timeout(100)
    p2 = (await scrub(pg))["now"]
    chk(1.0 <= p1 <= 2.2 and p1b == p1 and p1 - 0.05 <= p2 <= p1 + 0.6, "止めると位置が残り、もう一度押すとそこから鳴る", f"{p1} {p1b} → {p2}")
    # キーボード：右の矢印で1秒先へ（鳴っていればそこから続ける）
    await pg.focus("#app [data-scrub-bar]")
    q0 = (await scrub(pg))["now"]
    await pg.keyboard.press("ArrowRight"); await pg.wait_for_timeout(60)
    q1 = (await scrub(pg))["now"]
    chk(0.8 <= q1 - q0 <= 1.4 and (await scrub(pg))["playing"] == "dou", "右の矢印で1秒先へ移り、鳴り続ける", f"{q0} → {q1}")
    # 最後まで鳴り終わったら 0 に戻る
    await tap_bar(pg, 0.97)
    await pg.wait_for_function("document.querySelector('#app [data-listen]').dataset.playing === ''", timeout=5000)
    await pg.wait_for_timeout(100)
    st = await scrub(pg)
    chk(st["now"] == 0, "最後まで鳴り終わると、位置は 0:00 に戻る", str(st))

    # 録り直すと、その録音の位置と範囲が消える
    await pg.click("[data-act=src-band]")
    await drag_bar(pg, 0.4, 0.6); await pg.wait_for_selector("#app [data-loop-line]")
    await pg.click("[data-act=play-band]")      # 止める
    await pg.wait_for_function("document.querySelector('#app [data-listen]').dataset.playing === ''")
    await record(pg, "rec-band", 0.4); await pg.click("[data-act=stop]")
    await pg.wait_for_selector("#app.result .band-row"); await settle(pg)
    st = await scrub(pg)
    chk(st["kind"] == "band" and st["now"] == 0 and not st["loopLine"] and st["selHidden"], "録り直すと、位置と範囲が消える", str(st))
    if errors: gate.fail(L, "コンソール: " + " | ".join(errors[:3]))
    await ctx.close()

    # 動きを減らす設定でも、再生位置の線は動く
    errs = []
    ctx, pg = await new_page(browser, w, h, errs, reduced=True)
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]")
    await record(pg, "rec-solo", 0.3); await pg.click("[data-act=stop]")
    await record(pg, "rec-band", 0.3); await pg.click("[data-act=stop]")
    await pg.wait_for_selector("#app.result .band-row")
    await drag_bar(pg, 0.1, 0.5); await pg.wait_for_selector("#app [data-loop-line]")
    x0 = await pg.evaluate("document.querySelector('#app .scrub-ph').getBoundingClientRect().left")
    await pg.wait_for_timeout(600)
    x1 = await pg.evaluate("document.querySelector('#app .scrub-ph').getBoundingClientRect().left")
    chk(x1 > x0 + 2, "動きを減らす設定でも、再生位置の線は動く", f"{x0} → {x1}")
    if errs: gate.fail(L, "動きを減らす設定でコンソール: " + " | ".join(errs[:3]))
    await ctx.close()


# 横に広い画面・低い画面（PC の Chrome、タブレット、スマホの横向き）でも、主な操作が画面の中にあること
WIDE = [(1920, 900), (1366, 700), (1280, 600), (1366, 620), (1024, 1366), (800, 360), (360, 640), (320, 568)]
IN_VIEW = """(sel) => { const e = document.querySelector(sel); if (!e) return 'なし'; const r = e.getBoundingClientRect();
  return (r.top >= -1 && r.left >= -1 && r.bottom <= innerHeight + 1 && r.right <= innerWidth + 1 && r.width >= 44 && r.height >= 44) ? 'ok' : `外（top ${Math.round(r.top)} bottom ${Math.round(r.bottom)} 画面 ${innerHeight}）`; }"""
REACH = """(sel) => { const e = document.querySelector(sel); if (!e) return 'なし'; e.scrollIntoView({ block: 'center' }); const r = e.getBoundingClientRect();
  return (r.top >= -1 && r.bottom <= innerHeight + 1) ? 'ok' : `送っても届かない（top ${Math.round(r.top)} bottom ${Math.round(r.bottom)} 画面 ${innerHeight}）`; }"""
async def run_wide(gate, browser, base, w, h):
    errors = []
    ctx = await browser.new_context(viewport={"width": w, "height": h})
    pg = await ctx.new_page()
    pg.on("pageerror", lambda e: errors.append(str(e)))
    low = h < 560
    async def need(sel, label):
        r = await pg.evaluate(REACH if low and "stop" not in sel else IN_VIEW, sel)      # 「止める」は、低い画面でも送らずに見えること
        if r == "ok": gate.ok(f"{w}x{h} {label}", "画面の中にある" if not (low and "stop" not in sel) else "縦に送れば届く")
        else: gate.fail(f"{w}x{h} {label}", f"{sel} が {r}")
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]")
    await settle(pg)
    await need("[data-act=rec-solo]", "置く前：録るボタン")
    colw = await pg.evaluate("document.querySelector('.lead').getBoundingClientRect().width")
    if colw > 482: gate.fail(f"{w}x{h}", f"中身の幅が {colw:.0f}px（480px まで）")
    await pg.screenshot(path=os.path.join(SHOTS, f"wide_{w}x{h}_idle.png"))
    await pg.click("[data-act=rec-solo]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(900)
    await need("[data-act=stop]", "録音中：止めるボタン")
    await pg.screenshot(path=os.path.join(SHOTS, f"wide_{w}x{h}_rec.png"))
    await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.idle [data-act=rec-band]"); await settle(pg)
    # 単体を録り終えたあとの置く前の画面：高さが足りなくても、文字が重ならない（押し縮めず、縦に送る）
    await pg.evaluate("document.querySelector('#app').scrollTop = 0")
    ov = (await pg.evaluate(CHECK_JS))["overlap"]
    if ov: gate.fail(f"{w}x{h} 置く前（単体のあと）", "文字の重なり: " + " / ".join(ov[:3]))
    else: gate.ok(f"{w}x{h} 置く前（単体のあと）", "文字の重なりなし")
    await pg.screenshot(path=os.path.join(SHOTS, f"wide_{w}x{h}_idle2.png"))
    await pg.evaluate("document.querySelector('[data-act=rec-band]').scrollIntoView({ block: 'center' })")
    await pg.click("[data-act=rec-band]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(700)
    await need("[data-act=stop]", "録音中（2回目）：止めるボタン")
    await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.result"); await settle(pg)
    await need("[data-scrub-bar]", "結果：時間のバー")
    await need("[data-act=play-band]", "結果：聴くボタン")
    await need("[data-act=save]", "結果：記録に残す")
    await pg.evaluate("document.querySelector('#app').scrollTop = 0")
    ov = (await pg.evaluate(CHECK_JS))["overlap"]
    if ov: gate.fail(f"{w}x{h} 結果", "文字の重なり: " + " / ".join(ov[:3]))
    else: gate.ok(f"{w}x{h} 結果", "文字の重なりなし")
    # 時間のバー：範囲を作って止めると「くり返す範囲」、鳴らすと「くり返し中」。ウィンドウの大きさを変えても、線の位置（割合）は同じ
    bar = await pg.evaluate("(() => { const b = document.querySelector('[data-scrub-bar]'); b.scrollIntoView({ block: 'center' }); const r = b.getBoundingClientRect(); return { x: r.left, y: r.top + r.height / 2, w: r.width }; })()")
    await pg.mouse.move(bar["x"] + bar["w"] * 0.30, bar["y"]); await pg.mouse.down()
    await pg.mouse.move(bar["x"] + bar["w"] * 0.45, bar["y"], steps=6); await pg.mouse.up()
    await pg.wait_for_timeout(500)
    t1 = (await pg.locator("[data-loop-line]").text_content() or "").strip()
    stop_sel = "[data-act=play-band]" if await pg.evaluate("document.querySelector('[data-listen]').dataset.playing !== 'all'") else "[data-act=play-all]"
    await pg.evaluate("(s) => document.querySelector(s).click()", stop_sel); await pg.wait_for_timeout(400)
    t2 = (await pg.locator("[data-loop-line]").text_content() or "").strip()
    if "くり返し中" in t1 and "くり返す範囲" in t2 and "くり返し中" not in t2: gate.ok(f"{w}x{h} 範囲の文", "鳴っている間だけ「くり返し中」")
    else: gate.fail(f"{w}x{h} 範囲の文", f"鳴っているとき {t1!r} ／ 止めたとき {t2!r}")
    frac = "(() => { const b = document.querySelector('[data-scrub-bar]').getBoundingClientRect(), p = document.querySelector('.scrub-ph').getBoundingClientRect(); return (p.left - b.left) / b.width; })()"
    f1 = await pg.evaluate(frac)
    await pg.set_viewport_size({"width": max(320, w - 160), "height": h}); await pg.wait_for_timeout(300)
    f2 = await pg.evaluate(frac)
    await pg.set_viewport_size({"width": w, "height": h}); await pg.wait_for_timeout(200)
    if abs(f1 - f2) < 0.01 and 0.25 < f1 < 0.5: gate.ok(f"{w}x{h} 線の位置", f"ウィンドウの幅を変えても同じ割合（{f1:.3f} → {f2:.3f}）")
    else: gate.fail(f"{w}x{h} 線の位置", f"ウィンドウの幅を変えるとずれる（{f1:.3f} → {f2:.3f}）")
    # 右端を押すと、頭ではなく最後の少し手前から鳴る
    await pg.evaluate("(s) => document.querySelector(s).click()", "[data-act=loop-off]"); await pg.wait_for_timeout(200)
    await pg.mouse.click(bar["x"] + bar["w"] - 1, bar["y"]); await pg.wait_for_timeout(250)
    now = await pg.evaluate("+document.querySelector('[data-scrub-bar]').getAttribute('aria-valuenow') / +document.querySelector('[data-scrub-bar]').getAttribute('aria-valuemax')")
    if now > 0.9: gate.ok(f"{w}x{h} 右端を押す", f"最後の手前から鳴る（{now:.2f}）")
    else: gate.fail(f"{w}x{h} 右端を押す", f"頭に戻る（{now:.2f}）")
    await pg.screenshot(path=os.path.join(SHOTS, f"wide_{w}x{h}_result.png"))
    # なぞってくり返しの範囲を作っても、主な操作が画面の中にある
    await pg.evaluate("document.querySelector('[data-scrub-bar]').scrollIntoView({ block: 'center' })")
    await drag_bar(pg, 0.2, 0.5); await pg.wait_for_selector("#app [data-loop-line]")
    await need("[data-act=loop-off]", "結果：くり返しをやめる")
    await need("[data-act=play-band]", "結果（範囲あり）：聴くボタン")
    await pg.screenshot(path=os.path.join(SHOTS, f"wide_{w}x{h}_result_loop.png"))
    if errors: gate.fail(f"{w}x{h}", "コンソールにエラー: " + " | ".join(errors[:3]))
    await ctx.close()


# 注意の行（自動の音量調整・読めないリンク）が出て中身が長くなった置く前の画面：送りながら、文字の重なりがないこと、
# 録るボタンが押せること、貼り付けた帯の下にすき間がないこと（送られた中身が半分だけ見えない）を確かめる
NOTES = [(1280, 600), (1366, 620), (360, 640), (360, 600), (320, 568), (390, 844)]
async def run_notes(gate, browser, base, w, h):
    ctx = await browser.new_context(viewport={"width": w, "height": h})
    pg = await ctx.new_page()
    await pg.goto(base + "index.html?mock=1&case=agc#d=zAAAA")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]"); await settle(pg)
    n = await pg.locator("#app .note").count()
    if n < 2: gate.fail(f"{w}x{h} 注意あり", f"注意の行が {n} 件（2件のはず）")
    gapb = await pg.evaluate("innerHeight - document.querySelector('#app .foot').getBoundingClientRect().bottom")
    if gapb > 1: gate.fail(f"{w}x{h} 注意あり", f"録るボタンの帯の下に {gapb:.0f}px のすき間（送られた中身が透ける）")
    top = await pg.evaluate("document.querySelector('#app').scrollHeight - document.querySelector('#app').clientHeight")
    bad = []
    for k in range(0, 5):
        y = round(top * k / 4)
        await pg.evaluate("(y) => { document.querySelector('#app').scrollTop = y; }", y)
        ov = (await pg.evaluate(CHECK_JS))["overlap"]
        if ov: bad.append(f"送り {y}px: " + " / ".join(ov[:2]))
        if top <= 0: break
    if bad: gate.fail(f"{w}x{h} 注意あり", "文字の重なり: " + " ｜ ".join(bad[:3]))
    else: gate.ok(f"{w}x{h} 注意あり", f"送りながら調べて、文字の重なりなし（送れる量 {top}px、帯の下のすき間 {gapb:.0f}px）")
    r = await pg.evaluate(IN_VIEW, "[data-act=rec-solo]")
    if r != "ok": gate.fail(f"{w}x{h} 注意あり", f"録るボタンが {r}")
    await pg.screenshot(path=os.path.join(SHOTS, f"notes_{w}x{h}_idle.png"))
    # 送ってから録るボタンを押す：朱が広がる間、下の画面の写しが同じ送り位置にある（先頭へ飛ばない）
    if top > 8:
        await pg.evaluate("(y) => { document.querySelector('#app').scrollTop = y; }", top)
        await pg.evaluate("document.querySelector('[data-act=rec-solo]').click()")
        await pg.wait_for_selector("#app.rec")
        gt = await pg.evaluate("(() => { const g = document.querySelector('.screen-ghost'); return g ? g.scrollTop : -1; })()")
        if gt == -1: gate.ok(f"{w}x{h} 写し", "写しはすでに外れている（確かめられず）")
        elif abs(gt - top) <= 2: gate.ok(f"{w}x{h} 写し", f"下の画面の写しは、送っていた位置のまま（{gt}px）")
        else: gate.fail(f"{w}x{h} 写し", f"下の画面の写しが先頭へ飛ぶ（送り位置 {top} → {gt}）")
    await ctx.close()


async def main():
    os.makedirs(SHOTS, exist_ok=True)
    for f in os.listdir(SHOTS):
        if f.endswith(".png"): os.remove(os.path.join(SHOTS, f))
    port = free_port()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"], cwd=ROOT,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}/"
    # localhost は「安全な文脈」として扱われる
    base = f"http://localhost:{port}/"
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2): break
        except OSError: time.sleep(0.1)
    gate = Gate()
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(args=[])
            for w, h in VIEWPORTS:
                try:
                    await run_viewport(gate, browser, base, w, h)
                except Exception as e:
                    gate.fail(f"{w}x{h}", f"操作の途中で止まった: {type(e).__name__}: {str(e).splitlines()[0]}")
                try:
                    await run_scrub(gate, browser, base, w, h)
                except Exception as e:
                    gate.fail(f"{w}x{h} 時間のバー", f"操作の途中で止まった: {type(e).__name__}: {str(e).splitlines()[0]}")
            for w, h in NOTES:
                try:
                    await run_notes(gate, browser, base, w, h)
                except Exception as e:
                    gate.fail(f"{w}x{h}", f"注意ありの確認の途中で止まった: {type(e).__name__}: {str(e).splitlines()[0]}")
            for w, h in WIDE:
                try:
                    await run_wide(gate, browser, base, w, h)
                except Exception as e:
                    gate.fail(f"{w}x{h}", f"広い画面の確認の途中で止まった: {type(e).__name__}: {str(e).splitlines()[0]}")
            await browser.close()
    finally:
        srv.terminate()
    print(f"スクリーンショット: {SHOTS}")
    print("UI GATE: PASS" if gate.bad == 0 else f"UI GATE: NG（{gate.bad}件）")
    sys.exit(0 if gate.bad == 0 else 1)


if __name__ == "__main__":
    asyncio.run(main())
