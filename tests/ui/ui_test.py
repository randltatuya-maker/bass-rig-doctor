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
    boxes.push({e, l: br.left + 1, r: br.right - 1, t: br.top + slack + 1, b: br.bottom - slack - 1});
    // 見出しは、改行を入れた所以外で折り返さない（「許可が / が」のような1字だけの行を見つける）
    if (e.tagName === "H1") { const tops = new Set([...range.getClientRects()].filter(q => q.width > 1).map(q => Math.round(q.top))); const want = e.querySelectorAll("br").length + 1; range.selectNodeContents(e); const all = new Set([...range.getClientRects()].filter(q => q.width > 1).map(q => Math.round(q.top))); if (all.size > want) out.overlap.push(sel(e) + " 見出しが " + all.size + " 行に折り返している（改行は " + want + " 行）"); range.selectNodeContents(tn); }
    // 押す所の文字は1行に収める（「録り直 / す」のような折り返しを見つける）
    if (!isSvg && e.closest("button") && lines > 1) out.overlap.push(sel(e) + " ボタンの文字が " + lines + " 行に折り返している");
    const midY = rr.top + rr.height / 2;
    const pts = [[rr.left + 2, midY], [rr.left + rr.width / 2, midY], [rr.right - 2, midY]];
    for (const [x, y] of pts) {
      if (x < 0 || x > vw || y < V.t || y > V.b) continue;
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
    print(f"[{label}] 文字 {res['texts']}か所 / 和文の太字 {bold:.0f}% / 書体 {json.dumps(fams, ensure_ascii=False)} / 問題 {len(probs)}")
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


# 横に広い画面・低い画面（PC の Chrome、タブレット、スマホの横向き）でも、主な操作が画面の中にあること
WIDE = [(1920, 900), (1366, 700), (1024, 1366), (800, 360)]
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
    await pg.evaluate("document.querySelector('[data-act=rec-band]').scrollIntoView({ block: 'center' })")
    await pg.click("[data-act=rec-band]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(700)
    await need("[data-act=stop]", "録音中（2回目）：止めるボタン")
    await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.result"); await settle(pg)
    await need("[data-act=play-band]", "結果：聴くボタン")
    await need("[data-act=save]", "結果：記録に残す")
    await pg.screenshot(path=os.path.join(SHOTS, f"wide_{w}x{h}_result.png"))
    if errors: gate.fail(f"{w}x{h}", "コンソールにエラー: " + " | ".join(errors[:3]))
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
