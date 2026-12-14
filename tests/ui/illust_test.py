"""置き方の絵・録音の始まりと終わりの幕・目的の一言・置く前の画面の収まり（ILLUST GATE）。12/14 の追加（CONTRACT.md の末尾）。
index.html?mock=1 を開き、実際に操作して次を確かめる：
  幕：録音の始まりに、朱の画面（#app）が上から降りてくる（途中のコマで下端が画面の途中、終わると全面）。transform・opacity・clip-path だけ。
      長さ 350〜450ms。始まって 100ms 以内のコマで「止める」を押せて、録音が止まる（幕はその位置から上へ戻る）。
      止めたとき：録音中の画面の写しが上へ出ていく（途中で下端が画面の途中、上端は画面の上端か外）。300〜400ms。客席・アンプの前の両方。
      動きを減らす設定：位置が動かず、opacity だけ・150ms 以内。
  絵：置く前の画面に、客席・アンプの前それぞれの絵（role="img" と aria-label。2つは別の絵）。録音中・結果・一覧には無い。
      入ったときの動きが 1.5 秒以内に終わり、終わったあと動いている物がない。transform・opacity・clip-path だけ。
      タブを切り替えると、前の絵が選んだタブの向きへ出て、新しい絵がもう一度動く。動きを減らす設定。
      絵の中の文字が 11px 以上・明暗差 4.5:1・重なりなし・絵の枠の中。
  タブ：2行目の目的の文字が、320・360・390 幅ではみ出さず1行。押す所 44px 以上。選んでいない方も 4.5:1。
  収まり：390×844・360×740 で送らずに（scrollTop=0）タブ・絵の全体・見出し・名前の欄・いまの音の図の上半分（390×844 は音量まで）が、
      録るボタンの帯より上に見える。WIDE・NOTES の大きさすべてで、録るボタンが画面の中・文字の重なりなし（高さ 560px 以下は絵を省き、案内の1行に要点が残る）。
スクリーンショットは tests/ui/shots/illust_*.png・motion_rec_*.png。最後に ILLUST GATE: PASS か NG を出す（NG は終了コード1）。
"""
import asyncio, contextlib, json, os, socket, subprocess, sys, time
from playwright.async_api import async_playwright
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_test as U   # noqa: E402  判定（CHECK_JS・WIDE・NOTES・IN_VIEW）は今までの物をそのまま使う
import motion_test as MT   # noqa: E402  動きの読み取り（ANIMS_JS・止める・送る）も今までの物を使う

ROOT, SHOTS = U.ROOT, U.SHOTS
ALLOWED, META = MT.ALLOWED, MT.META

# 動き（絵の中の物かどうか、keyframes の最初と最後の transform を付けて）
ANIMS_JS = r"""() => document.getAnimations().map(a => {
  const t = a.effect && a.effect.target, ti = a.effect.getTiming(), tm = a.effect.getComputedTiming();
  const kf = a.transitionProperty ? [] : a.effect.getKeyframes();
  const props = a.transitionProperty ? [a.transitionProperty] : [...new Set(kf.flatMap(k => Object.keys(k)))];
  const cls = t ? String((t.className && (t.className.baseVal ?? t.className)) || '') : '';
  return { cls, tag: t ? t.tagName : '', il: !!(t && t.closest && t.closest('[data-illust]')), props, dur: ti.duration, delay: ti.delay,
           iter: ti.iterations === Infinity ? 'inf' : ti.iterations, end: tm.endTime, state: a.playState, easing: ti.easing,
           t0: kf.length ? (kf[0].transform || '') : '', t1: kf.length ? (kf[kf.length - 1].transform || '') : '',
           c0: kf.length ? (kf[0].clipPath || '') : '', c1: kf.length ? (kf[kf.length - 1].clipPath || '') : '',
           foot: !!(t && t.closest && t.closest('.foot')) };
})"""
RECT_JS = """(s) => { const e = document.querySelector(s); if (!e) return null; const r = e.getBoundingClientRect(); return { top: r.top, bottom: r.bottom, left: r.left, right: r.right, h: innerHeight, w: innerWidth }; }"""
# 絵の中の文字：大きさ・明暗差（地は #121110。文字の下に塗った物がないこと）・重なり・枠の中
ILTEXT_JS = r"""() => {
  const box = document.querySelector('#app [data-illust]'); if (!box) return null;
  const B = box.getBoundingClientRect(), out = { n: 0, small: [], contrast: [], overlap: [], outside: [], under: [] };
  const lum = (c) => { const a = c.map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2]; };
  const rgb = (s) => (s.match(/\d+(\.\d+)?/g) || []).slice(0, 3).map(Number);
  const cr = (a, b) => { const l1 = lum(a), l2 = lum(b); return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05); };
  const bg = rgb(getComputedStyle(document.getElementById('app')).backgroundColor);
  const rs = [];
  for (const e of box.querySelectorAll('text, tspan')) {
    if ([...e.childNodes].every(n => n.nodeType !== 3 || !n.textContent.trim())) continue;
    out.n++;
    const cs = getComputedStyle(e), fs = parseFloat(cs.fontSize), t = e.textContent.trim();
    if (fs < 11) out.small.push(t + ' ' + fs);
    const c = cr(rgb(cs.fill), bg); if (c < 4.5) out.contrast.push(t + ' ' + c.toFixed(2));
    const r = e.getBoundingClientRect();
    if (r.left < B.left - 0.5 || r.right > B.right + 0.5 || r.top < B.top - 0.5 || r.bottom > B.bottom + 0.5) out.outside.push(t);
    // 文字の下（中央の3点）に、紙白で塗った物（スマホ）がないこと
    for (const x of [r.left + 2, (r.left + r.right) / 2, r.right - 2]) {
      const hit = document.elementsFromPoint(x, (r.top + r.bottom) / 2).find(s => s !== e && !e.contains(s) && s.closest && s.closest('.il-phone'));
      if (hit) { out.under.push(t); break; }
    }
    rs.push({ t, l: r.left + 1, r: r.right - 1, tp: r.top + 2, b: r.bottom - 2, e });
  }
  for (let i = 0; i < rs.length; i++) for (let j = i + 1; j < rs.length; j++) {
    const a = rs[i], b = rs[j]; if (a.e.contains(b.e) || b.e.contains(a.e)) continue;
    if (a.l < b.r && b.l < a.r && a.tp < b.b && b.tp < a.b) out.overlap.push(a.t + ' と ' + b.t);
  }
  return out;
}"""
# 絵の中の物に作られた動きを、ページを開いたときから記録する（Element.prototype.animate を包む。試験の中だけ）
MADE_JS = r"""(() => { const o = Element.prototype.animate; window.__ilMade = [];
  Element.prototype.animate = function (k, t) {
    if (this.closest && this.closest('[data-illust]')) window.__ilMade.push({ cls: String((this.className && (this.className.baseVal ?? this.className)) || ''), at: performance.now() });
    return o.call(this, k, t); }; })()"""
SEEK, FREEZE, THAW = MT.SEEK_JS, MT.FREEZE_JS, MT.THAW_JS


def bad_props(lst):
    out = []
    for a in lst:
        p = {a["props"][0]} if a["tag"] and a["props"] and a.get("kind") == "CSSTransition" else set(a["props"]) - META
        extra = p - ALLOWED
        if extra: out.append(f"{a['cls'] or a['tag']}:{','.join(sorted(extra))}")
    return out


def ty(s):
    """'translateY(-123px)'・'translateY(-100%)' などから、ずれ（px か %）を読む"""
    import re
    m = re.search(r"translateY\((-?[\d.]+)(px|%)\)", s or "")
    return (float(m.group(1)), m.group(2)) if m else (0.0, "px")


async def anims(pg): return await pg.evaluate(ANIMS_JS)


async def shots_at(pg, name, ts, on):
    if on:
        for t in ts:
            await pg.evaluate(SEEK, t)
            await pg.screenshot(path=os.path.join(SHOTS, f"{name}_{t:04d}ms.png"))
    await pg.evaluate(THAW)


async def to_place(pg, place):
    if await pg.get_attribute(f"[data-act=place-{place}]", "aria-pressed") != "true":
        await pg.click(f"[data-act=place-{place}]")
    await MT.settle(pg)


# ---- 幕（録音の始まりと終わり） ----
# 見えている朱の下端（px）：clip-path の inset の下側から求める。切り抜きがなければ要素の下端
CLIPB_JS = r"""(s) => { const e = document.querySelector(s); if (!e) return null; const r = e.getBoundingClientRect(), c = getComputedStyle(e).clipPath;
  const m = /inset\(([^)]*)\)/.exec(c || ''); if (!m) return { top: r.top, bottom: r.bottom, h: innerHeight, clip: c };
  const v = m[1].trim().split(/\s+/), t = v[0], b = v.length >= 3 ? v[2] : v[0];
  const px = (x, H) => /%$/.test(x) ? parseFloat(x) / 100 * H : parseFloat(x);
  return { top: r.top + px(t, r.height), bottom: r.bottom - px(b, r.height), h: innerHeight, clip: c }; }"""
CENTER_JS = """(s) => { const r = document.querySelector(s).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2, r.left, r.top, r.width, r.height]; }"""


async def touch(cdp, x, y, hold=80):
    """本物に近い指の操作：touchStart → hold ms 後に touchEnd（動きは止めない）"""
    await cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    await asyncio.sleep(hold / 1000)
    await cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})


async def fresh(pg, base, place):
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle .mic:has-text('見本')"); await MT.settle(pg)
    await to_place(pg, place)


async def run_curtain(gate, browser, base, w, h):
    shots = (w, h) == (390, 844)
    errors = []
    ctx, pg = await MT.new_page(browser, w, h, errors, False, base)
    cdp = await ctx.new_cdp_session(pg)
    seen = []
    for place, rec in (("seat", "rec-solo"), ("amp", "rec-amp")):
        L = f"{w}x{h} 幕 {'客席' if place == 'seat' else 'アンプの前'}"
        # ---- 始まり（動きを止めてコマで見る）
        await fresh(pg, base, place)
        await MT.js_click(pg, f"[data-act={rec}]", "#app.rec")
        a = await anims(pg); seen += a
        main = [x for x in a if x["tag"] == "MAIN"]
        m0 = main[0] if main else {}
        gate.check(len(main) == 1 and set(m0["props"]) - META == {"clipPath"} and 350 <= m0["dur"] <= 450 and "0.32" in m0["easing"]
                   and "100%" in m0["c0"] and m0["c1"].startswith("inset(") and all(float(n) == 0 for n in __import__("re").findall(r"[\d.]+", m0["c1"])),
                   L, "始まり：朱の画面（#app）は位置を動かさず、clip-path の inset で上から開く（下側 100% → 0）、350〜450ms、drawer の曲線", json.dumps(main, ensure_ascii=False))
        gate.check(not any(x["foot"] for x in a), L, "始まり：止めるボタン（と下の帯）は動かさない")
        gate.check(await pg.locator(".screen-ghost.under").count() == 1, L, "始まり：前の画面の写しが下に残る")
        mids = {}
        for t in (60, 150, 250):
            await pg.evaluate(SEEK, t)
            c = await pg.evaluate(CLIPB_JS, "#app")
            mids[t] = await pg.evaluate(CENTER_JS, "#app [data-act=stop]")
            gate.check(abs(c["top"]) < 0.5 and 1 < c["bottom"] < c["h"] - 1, L, f"始まり {t}ms：朱は上端から開き、下端が画面の途中（{c['bottom']:.0f} / {c['h']}）", str(c))
            if t == 60: c60 = c
        gate.check(c["bottom"] > c60["bottom"] + 1, L, f"始まり：下へ開いていく（60ms {c60['bottom']:.0f} → 250ms {c['bottom']:.0f}）")
        await shots_at(pg, f"motion_rec_start_{place}", [0, 100, 200, 300, 450], shots)
        await MT.settle(pg)
        stop_end = await pg.evaluate(CENTER_JS, "#app [data-act=stop]")
        for t, st in mids.items():
            gate.check(all(abs(st[i] - stop_end[i]) <= 1 for i in range(6)), L, f"始まり {t}ms：止めるボタンの位置は最後の位置と同じ（±1px）", f"{st} / {stop_end}")
        c = await pg.evaluate(CLIPB_JS, "#app")
        gate.check(await pg.locator(".screen-ghost").count() == 0 and await pg.evaluate("getComputedStyle(document.getElementById('app')).transform") == "none"
                   and await pg.evaluate("getComputedStyle(document.getElementById('app')).clipPath") == "none", L, "始まりの終わり：朱が全面、写しが消え、#app に clip-path・transform が残らない")
        await pg.wait_for_timeout(1700)
        # ---- 終わり（止める）
        await MT.js_click(pg, "[data-act=stop]", ".screen-ghost.over")
        a = await anims(pg); seen += a
        g = [x for x in a if "screen-ghost" in x["cls"].split()]
        g0 = g[0] if g else {}
        gate.check(len(g) == 1 and set(g0["props"]) - META == {"clipPath"} and 300 <= g0["dur"] <= 400 and "100%" in g0["c1"],
                   L, "終わり：録音中の画面の写しが、下から上へ閉じる（inset の下側 → 100%）、300〜400ms", json.dumps(g, ensure_ascii=False))
        await pg.evaluate(SEEK, 150)
        c = await pg.evaluate(CLIPB_JS, ".screen-ghost.over")
        gate.check(c is not None and c["top"] <= 0.5 and 1 < c["bottom"] < c["h"] - 1, L, f"終わり 150ms：朱の下端が画面の途中（{(c or {}).get('bottom', 0):.0f}）、上端は画面の上端", str(c))
        await shots_at(pg, f"motion_rec_end_{place}", [0, 100, 200, 350], shots)
        await MT.settle(pg)
        gate.check(await pg.locator(".screen-ghost").count() == 0 and not await pg.locator("#app.rec").count(), L, "終わりの終わり：写しが消え、次の画面")
        # ---- 指の操作（動きを止めない）：録るを押して 150ms 後に同じ位置をもう一度押しても、録音は続く
        await fresh(pg, base, place)
        x, y = (await pg.evaluate(CENTER_JS, f"#app [data-act={rec}]"))[:2]
        t0 = time.monotonic()
        await touch(cdp, x, y)
        await asyncio.sleep(max(0, 0.150 - (time.monotonic() - t0)))
        await touch(cdp, x, y)
        await pg.wait_for_timeout(1000)
        gate.check(await pg.locator("#app.rec").count() == 1, L, "録るを押して 150ms 後に同じ位置をもう一度押しても（降りてくる止めるボタンの位置）、録音は続く")
        await pg.wait_for_timeout(800)
        sx, sy = (await pg.evaluate(CENTER_JS, "#app [data-act=stop]"))[:2]
        await touch(cdp, sx, sy)
        await pg.wait_for_selector("#app:not(.rec)", timeout=5000); await MT.settle(pg)
        # ---- 幕が終わった直後（450ms）に止めるを押すと止まる
        await fresh(pg, base, place)
        x, y = (await pg.evaluate(CENTER_JS, f"#app [data-act={rec}]"))[:2]
        t0 = time.monotonic()
        await touch(cdp, x, y)
        await pg.wait_for_selector("#app.rec")
        sx, sy = (await pg.evaluate(CENTER_JS, "#app [data-act=stop]"))[:2]
        await asyncio.sleep(max(0, 0.450 - (time.monotonic() - t0)))
        await touch(cdp, sx, sy)
        try:
            await pg.wait_for_selector("#app:not(.rec)", timeout=3000); ok = True
        except Exception: ok = False
        gate.check(ok, L, "幕が終わった直後（押してから 450ms）に止めるを押すと、録音が止まる")
        await MT.settle(pg)
        gate.check(await pg.evaluate("getComputedStyle(document.getElementById('app')).clipPath") == "none" and await pg.locator(".screen-ghost").count() == 0, L, "止めたあと、切り抜き・写しが残らない")
    gate.check(not bad_props(seen), f"{w}x{h} 幕 property", "transform・opacity・clip-path だけ", ", ".join(bad_props(seen)[:5]))
    gate.check(not errors, f"{w}x{h} 幕 コンソール", "エラーなし", " | ".join(errors[:3]))
    await ctx.close()

    # 動きを減らす設定
    errors = []
    ctx, pg = await MT.new_page(browser, w, h, errors, True, base)
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]"); await MT.settle(pg)
    seen = []
    for place, rec in (("seat", "rec-solo"), ("amp", "rec-amp")):
        L = f"{w}x{h} 幕 動きを減らす {'客席' if place == 'seat' else 'アンプの前'}"
        await to_place(pg, place)
        await MT.js_click(pg, f"[data-act={rec}]", "#app.rec"); a = await anims(pg); seen += a
        r = await pg.evaluate(RECT_JS, "#app")
        gate.check(abs(r["top"]) < 0.5 and await pg.locator(".screen-ghost").count() == 0 and any(x["tag"] == "MAIN" and set(x["props"]) - META == {"opacity"} for x in a),
                   L, "始まり：位置は動かず、朱がふわっと出る（opacity）", json.dumps([x for x in a if x["tag"] == "MAIN"], ensure_ascii=False))
        await pg.evaluate(THAW); await MT.settle(pg); await pg.wait_for_timeout(1700)
        await MT.js_click(pg, "[data-act=stop]", "#app:not(.rec)"); a = await anims(pg); seen += a
        r = await pg.evaluate(RECT_JS, "#app")
        gate.check(abs(r["top"]) < 0.5 and await pg.locator(".screen-ghost").count() == 0, L, "終わり：位置は動かない")
        await pg.evaluate(THAW); await MT.settle(pg)
    moved = [f"{x['cls'] or x['tag']}:{x['props']}" for x in seen if (set(x["props"]) - META) - {"opacity"}]
    long_ = [f"{x['cls'] or x['tag']}:{x['dur']}" for x in seen if isinstance(x["dur"], (int, float)) and x["dur"] > 150]
    gate.check(not moved and not long_, f"{w}x{h} 幕 動きを減らす", "opacity だけ・150ms 以内", ", ".join((moved + long_)[:5]))
    gate.check(not errors, f"{w}x{h} 幕 動きを減らす コンソール", "エラーなし", " | ".join(errors[:3]))
    await ctx.close()


# ---- 置き方の絵 ----
def il_only(lst): return [x for x in lst if x["il"]]


async def run_illust(gate, browser, base, w, h):
    L = f"{w}x{h} 絵"
    shots = (w, h) == (390, 844)
    errors = []
    ctx, pg = await MT.new_page(browser, w, h, errors, False, base)
    # 開いたとき：絵が描かれるとすぐ動く。読み込みの途中で終わることがあるので、作られた動きを記録して確かめる
    await pg.add_init_script(MADE_JS)
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle .mic:has-text('見本')"); await MT.settle(pg)
    made = await pg.evaluate("window.__ilMade")
    mc = {c for x in made for c in x["cls"].split()}
    gate.check({"il-scene", "il-phone", "il-dim", "il-wave"} <= mc, L, "開いたとき、置き方の絵が動いた（場面・スマホ・寸法線・波）", str(sorted(mc)))
    a0 = []
    # 記録の一覧から戻って入ったとき（マイクの準備が済んでいて、途中で描き直されない状態）で、順番と長さを細かく見る
    await pg.click("[data-act=list]"); await pg.wait_for_selector("#app.list"); await MT.settle(pg)
    gate.check(await pg.locator("#app [data-illust]").count() == 0, L, "記録の一覧に絵がない")
    # 戻ると、置く前の画面を描いたあと、マイクの準備の知らせでもう一度描き直す（動きは続きから）。描き直しが済んでから止めてコマを撮る
    await pg.click("[data-act=back]"); await pg.wait_for_selector("#app.idle [data-illust] svg")
    await pg.wait_for_timeout(60)
    await pg.evaluate(FREEZE)
    a = il_only(await anims(pg)); seen = a0 + a
    ends = [x["end"] for x in a]
    cls = {c for x in a for c in x["cls"].split()}
    gate.check({"il-scene", "il-phone", "il-dim", "il-wave"} <= cls and len([x for x in a if "il-wave" in x["cls"]]) == 3,
               L, "入ったとき：場面・スマホ・寸法線（客席は床の目盛り）・波3本が動く", str(sorted(cls)))
    gate.check(ends and max(ends) <= 1500 and all(x["iter"] == 1 for x in a), L, f"入ったときの動きは {max(ends or [0]):.0f}ms で終わり、くり返さない")
    order = {c: min((x["delay"] for x in a if c in x["cls"].split()), default=-1) for c in ("il-scene", "il-phone", "il-dim", "il-wave")}
    gate.check(order["il-scene"] < order["il-phone"] < order["il-dim"] < order["il-wave"], L, f"順番：場面 → スマホ → 寸法線 → 波（{order}）")
    waves = sorted(x["delay"] for x in a if "il-wave" in x["cls"].split())
    gate.check(len(waves) == 3 and all(60 <= waves[i + 1] - waves[i] <= 80 for i in range(2)), L, f"波は 60〜80ms ずつずらして出る（{waves}）")
    ph = [x for x in a if "il-phone" in x["cls"].split()]
    gate.check(ph and 300 <= ph[0]["dur"] <= 400 and "translateX" in ph[0]["t0"], L, "スマホは 300〜400ms で位置へすべって入る")
    await shots_at(pg, "illust_enter_seat", [0, 200, 500, 900, 1500], shots)
    await pg.wait_for_timeout(1600)
    left = await pg.evaluate("document.getAnimations().filter(a => a.playState === 'running' && a.effect.target && a.effect.target.closest && a.effect.target.closest('[data-illust]')).length")
    gate.check(left == 0, L, "動き終わったあと、絵の中で動いている物がない")
    wop = await pg.evaluate("[...document.querySelectorAll('#app .il-wave')].map(e => +getComputedStyle(e).opacity)")
    gate.check(len(wop) == 3 and all(0.2 <= o <= 0.7 for o in wop), L, f"波の弧は薄く残って止まる（{wop}）")
    info = {}
    for place in ("seat", "amp"):
        if place == "amp":
            # タブを切り替える：前の絵は左へ出て、新しい絵が右から入り、もう一度動く
            await MT.js_click(pg, "[data-act=place-amp]")
            a = il_only(await anims(pg)); seen += a
            old = [x for x in a if "il-old" in x["cls"].split()]
            new = [x for x in a if "il-svg" in x["cls"].split() and "il-old" not in x["cls"].split()]
            ox, nx = (old[0]["t1"] if old else ""), (new[0]["t0"] if new else "")
            import re
            num = lambda s: float((re.search(r"translateX\((-?[\d.]+)px\)", s) or [0, 0])[1])
            gate.check(old and new and num(ox) < -100 and num(nx) > 100 and 250 <= old[0]["dur"] <= 300, L, f"客席→アンプの前：前の絵は左へ（{ox}）、新しい絵は右から（{nx}）、250〜300ms")
            gate.check(any("il-phone" in x["cls"] for x in a) and any("il-wave" in x["cls"] for x in a) and max(x["end"] for x in a) <= 1500, L, "切り替えたあと、スマホと波がもう一度動く（1.5 秒以内）")
            await shots_at(pg, "illust_swap_to_amp", [0, 140, 280, 600, 1400], shots)
            await MT.settle(pg)
            gate.check(await pg.locator("#app [data-illust] svg").count() == 1, L, "入れ替えのあと、絵は1枚だけ")
        info[place] = await pg.evaluate("""() => { const b = document.querySelector('#app [data-illust]'); return b ? { role: b.getAttribute('role'), label: b.getAttribute('aria-label'), kind: b.dataset.illust, svgKind: b.querySelector('svg') && b.querySelector('svg').dataset.kind, html: b.innerHTML.length, sig: [...b.querySelectorAll('text')].map(t => t.textContent).join('|') } : null; }""")
        t = await pg.evaluate(ILTEXT_JS)
        gate.check(t and t["n"] >= 3 and not (t["small"] or t["contrast"] or t["overlap"] or t["outside"] or t["under"]), L,
                   f"{place}：絵の中の文字 {t and t['n']}か所が 11px 以上・4.5:1・重なりなし・枠の中", json.dumps(t, ensure_ascii=False))
    s, m = info["seat"], info["amp"]
    gate.check(s and m and s["role"] == m["role"] == "img" and s["label"] and m["label"] and s["label"] != m["label"] and s["svgKind"] == "seat" and m["svgKind"] == "amp" and s["sig"] != m["sig"],
               L, "客席・アンプの前それぞれに role=img・aria-label の別の絵", f"{s} {m}")
    gate.check("ステージ" in (s or {}).get("label", "") and "50cm" in (m or {}).get("label", "") and "スピーカー" in (m or {}).get("label", ""), L, "読み上げの言葉に置き方（ステージに向ける／スピーカーの正面・50cm）")
    # 戻す：右へ出る
    await MT.js_click(pg, "[data-act=place-seat]")
    a = il_only(await anims(pg)); seen += a
    old = [x for x in a if "il-old" in x["cls"].split()]
    gate.check(old and "translateX(" in old[0]["t1"] and not old[0]["t1"].startswith("translateX(-"), L, f"アンプの前→客席：前の絵は右へ出る（{old and old[0]['t1']}）")
    await shots_at(pg, "illust_swap_to_seat", [0, 140, 280], shots)
    await MT.settle(pg)
    # 録音中・結果・一覧には無い（アンプの前で通す）。録音から戻ったときは動かさない
    await to_place(pg, "amp")
    await pg.click("[data-act=rec-amp]"); await pg.wait_for_selector("#app.rec")
    gate.check(await pg.locator("#app [data-illust]").count() == 0, L, "録音中の画面に絵がない")
    await MT.settle(pg); await pg.wait_for_timeout(1500)
    await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.result .band-row"); await MT.settle(pg)
    gate.check(await pg.locator("#app [data-illust]").count() == 0, L, "結果の画面に絵がない")
    # 客席で単体を録って戻る：絵は出ているが、動かない（録音から戻ったとき）
    await pg.goto(base + "index.html?mock=1"); await pg.wait_for_selector("#app.idle [data-illust] svg"); await MT.settle(pg)
    await to_place(pg, "seat")
    await pg.click("[data-act=rec-solo]"); await pg.wait_for_selector("#app.rec"); await MT.settle(pg); await pg.wait_for_timeout(1500)
    await MT.js_click(pg, "[data-act=stop]", "#app.idle [data-act=rec-band]")
    a = il_only(await anims(pg))
    gate.check(await pg.locator("#app [data-illust]").count() == 0 and not a, L, "客席で単体を録って戻った置く前の画面：絵は出さない（もう置いてある。手順の「済み」と次の手順を見せる）")
    # アンプの前へ切り替えると絵が出て、客席へ戻すとまた出ない（録りかけは消えない）
    await pg.evaluate(THAW); await MT.settle(pg)
    await to_place(pg, "amp")
    ok_amp = await pg.locator("#app [data-illust] svg").count() == 1
    await to_place(pg, "seat")
    gate.check(ok_amp and await pg.locator("#app [data-illust]").count() == 0 and await pg.locator("#app .step.done").count() == 1, L, "録りかけがあるとき：アンプの前には絵、客席には絵なし（「済み」は残る）")
    await pg.evaluate(THAW); await MT.settle(pg)
    gate.check(not bad_props(seen), f"{L} property", "transform・opacity・clip-path だけ", ", ".join(bad_props(seen)[:5]))
    gate.check(not errors, f"{L} コンソール", "エラーなし", " | ".join(errors[:3]))
    await ctx.close()

    # 動きを減らす設定
    errors = []
    ctx, pg = await MT.new_page(browser, w, h, errors, True, base)
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle [data-illust] svg")
    await pg.evaluate(FREEZE)
    seen = il_only(await anims(pg)); await pg.evaluate(THAW); await MT.settle(pg)
    await MT.js_click(pg, "[data-act=place-amp]")
    a = il_only(await anims(pg)); seen += a
    gate.check(not any("il-old" in x["cls"] for x in a) and any("il-phone" in x["cls"] for x in a), f"{L} 動きを減らす", "切り替え：前の絵を送り出さず、新しい絵がふわっと出る")
    await pg.evaluate(THAW); await MT.settle(pg)
    moved = [f"{x['cls']}:{x['props']}" for x in seen if (set(x["props"]) - META) - {"opacity"}]
    long_ = [f"{x['cls']}:{x['dur']}+{x['delay']}" for x in seen if x["dur"] > 150 or x["delay"] > 0]
    gate.check(seen and not moved and not long_, f"{L} 動きを減らす", "位置は動かさず、opacity だけ・150ms 以内（遅らせない）", ", ".join((moved + long_)[:5]))
    gate.check(not errors, f"{L} 動きを減らす コンソール", "エラーなし", " | ".join(errors[:3]))
    await ctx.close()


# ---- タブの2行目 ----
TAB_JS = r"""() => [...document.querySelectorAll('#app .place-tab')].map(b => {
  const r = b.getBoundingClientRect(), a = b.querySelector('.pl-aim'), n = b.querySelector('.pl-name');
  const ar = a.getBoundingClientRect(), cs = getComputedStyle(a);
  const rg = document.createRange(); rg.selectNodeContents(a); const lines = new Set([...rg.getClientRects()].filter(q => q.width > 1).map(q => Math.round(q.top))).size;
  return { act: b.dataset.act, w: r.width, h: r.height, inside: ar.left >= r.left - 0.5 && ar.right <= r.right + 0.5, lines, fs: parseFloat(cs.fontSize),
           over: a.scrollWidth > a.clientWidth + 1, color: cs.color, nameLines: (() => { const q = document.createRange(); q.selectNodeContents(n); return new Set([...q.getClientRects()].filter(x => x.width > 1).map(x => Math.round(x.top))).size; })() };
})"""


async def run_tabs(gate, browser, base, w, h):
    errors = []
    ctx, pg = await U.new_page(browser, w, h, errors)
    await pg.goto(base + "index.html?mock=1"); await pg.wait_for_selector("#app.idle .place-tab"); await MT.settle(pg)
    await pg.evaluate("document.fonts.ready")
    for place in ("seat", "amp"):
        await to_place(pg, place)
        tabs = await pg.evaluate(TAB_JS)
        ok = all(t["inside"] and t["lines"] == 1 and t["nameLines"] == 1 and not t["over"] and t["fs"] >= 11 and t["h"] >= 44 and t["w"] >= 44 for t in tabs)
        gate.check(len(tabs) == 2 and ok, f"{w}x{h} タブ（{place}を選択）", "目的の文字がはみ出さず1行、11px 以上、押す所 44px 以上", json.dumps(tabs, ensure_ascii=False))
        res = await pg.evaluate(U.CHECK_JS)
        bad = [x for x in res["contrast"] + res["overlap"] + res["clip"] if "place-tab" in x or "聞こえ方" in x or "違い" in x or "客席" in x or "アンプの前" in x]
        gate.check(not bad, f"{w}x{h} タブ（{place}を選択）", "選んでいない方も含めて 4.5:1・重なりなし", " / ".join(bad[:3]))
    await pg.screenshot(path=os.path.join(SHOTS, f"illust_tabs_{w}x{h}.png"))
    gate.check(not errors, f"{w}x{h} タブ", "コンソールにエラーなし", " | ".join(errors[:3]))
    await ctx.close()


# ---- 収まり ----
FIT_JS = r"""() => {
  const app = document.getElementById('app'), foot = document.querySelector('#app .foot').getBoundingClientRect();
  const R = (s) => { const e = document.querySelector('#app ' + s); if (!e) return null; const r = e.getBoundingClientRect(); return r.height ? { top: r.top, bottom: r.bottom, h: r.height } : null; };
  const lim = foot.top + 0.5, g = R('.graph-box'), il = R('[data-illust]'), ld = R('h1.lead'), m = R('.live .meter-row');
  const steps = [...document.querySelectorAll('#app .steps .step')].map(e => { const r = e.getBoundingClientRect(); return { top: r.top, bottom: r.bottom }; });
  return { scrollTop: app.scrollTop, foot: foot.top, vh: innerHeight, steps, illust: il, lead: ld, meter: m, graph: g,
    ok: { tabs: R('.place-tabs').bottom <= lim, illust: !!il && il.h > 60 && il.top >= -0.5 && il.bottom <= lim, lead: !!ld && ld.bottom <= lim, noLead: !ld,
          graphHalf: g.top + g.h / 2 <= lim, graphH: g.h >= (innerHeight > 620 ? 72 : 60), meter: !!m && m.bottom <= lim, steps: steps.length > 0 && steps.every(s => s.bottom <= lim) } };
}"""
# 帯の高さの範囲で、帯の外側（左右の余白）を指したとき、いちばん上が帯（またはその地）であること
BAND_EDGE_JS = r"""() => {
  const f = document.querySelector('#app .foot'); if (!f) return [];
  const r = f.getBoundingClientRect(), bad = [];
  for (const y of [r.top + 2, (r.top + r.bottom) / 2, Math.min(r.bottom, innerHeight) - 2]) for (const x of [1, 6, r.left - 9, r.left - 3, r.right + 3, r.right + 9, innerWidth - 6, innerWidth - 1]) {
    if (x < 0 || x >= innerWidth || (x >= r.left && x <= r.right)) continue;
    const top = document.elementsFromPoint(x, y)[0];
    if (!top || !(top === f || f.contains(top))) bad.push(`(${Math.round(x)},${Math.round(y)}) ${top ? top.tagName + '.' + ((top.className && (top.className.baseVal ?? top.className)) || '') : 'なし'}`);
  }
  return bad;
}"""


async def fit_check(gate, pg, label, w, h, place, after_solo=False, shot=None, steps_required=True):
    await pg.evaluate("document.querySelector('#app').scrollTop = 0")
    await pg.evaluate("document.fonts.ready")
    f = await pg.evaluate(FIT_JS)
    nsteps = 2 if place == "seat" else 1
    need = ["tabs", "graphHalf", "graphH", "meter"] + (["steps"] if steps_required else [])     # 高さ 740px 未満では、手順の行は送れば届けばよい
    need.append("lead" if (h > 760 or h <= 600) else "noLead")      # 見出しは 601〜760px では出さない。600px 以下は絵を省くので、見出しが出る
    if not (place == "seat" and after_solo) and h > 600: need.append("illust")
    if h <= 600 and f["illust"]: miss.append("絵が出ている（高さ 600px 以下は省く）")
    miss = [k for k in need if not f["ok"][k]]
    if place == "seat" and after_solo and f["illust"]: miss.append("絵が出ている（録った物があるときは出さない）")
    if len(f["steps"]) != nsteps: miss.append(f"手順の行が {len(f['steps'])} 行")
    want_il = 148 if h > 800 else (132 if h > 680 else 116)      # css/app.css の決まり。書く順番の誤りで効いていなかったことがある（検証役13回目）
    if f["illust"] and abs(f["illust"]["h"] - want_il) > 0.5: miss.append(f"絵の高さが {f['illust']['h']:.0f}px（決まりは {want_il}px）")
    rows = " / ".join(f"手順{i + 1} {s['top']:.0f}–{s['bottom']:.0f}" for i, s in enumerate(f["steps"]))
    gate.check(not miss, f"{w}x{h} 収まり（{label}）", f"送らずに、手順の行すべて・音量・図の上半分などが帯（上端 {f['foot']:.0f}）より上に見える［{rows}／音量の下端 {(f['meter'] or {}).get('bottom', -1):.0f}］",
               f"見えない物 {miss} {json.dumps(f, ensure_ascii=False)}")
    nm = "#venue" if place == "seat" else "#amp-name"
    r = await pg.evaluate(U.REACH, nm)
    await pg.evaluate("document.querySelector('#app').scrollTop = 0")
    gate.check(r == "ok", f"{w}x{h} 収まり（{label}）", "名前の欄は、送れば届く", r)
    be = await pg.evaluate(BAND_EDGE_JS)
    gate.check(not be, f"{w}x{h} 収まり（{label}）", "帯の高さの範囲で、帯の左右の外側のいちばん上は帯の地（図の目印が透けない）", " / ".join(be[:4]))
    if shot: await pg.screenshot(path=os.path.join(SHOTS, shot))
    return f


async def run_fit(gate, browser, base, w, h):
    errors = []
    ctx, pg = await MT.new_page(browser, w, h, errors, False, base)
    for place in ("seat", "amp"):
        await fresh(pg, base, place)
        await fit_check(gate, pg, f"{place} 録る前", w, h, place, shot=f"illust_idle_{place}_{w}x{h}.png")
    # 客席で単体を録ったあと（「済み」と「1 を録り直す」あり）
    await fresh(pg, base, "seat")
    await pg.click("[data-act=rec-solo]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(1500)
    await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.idle [data-act=rec-band]"); await MT.settle(pg)
    gate.check(await pg.locator("#app .step.done").count() == 1 and await pg.locator("#app .foot [data-act=rec-solo]").count() == 1, f"{w}x{h} 収まり（seat 単体のあと）", "「済み」と「1 を録り直す」がある")
    await fit_check(gate, pg, "seat 単体のあと", w, h, "seat", after_solo=True, shot=f"illust_idle_seat_after1_{w}x{h}.png")
    # アンプの前で比べる相手あり（読み込み直して、知らせの1行が出ていない状態）
    await fresh(pg, base, "amp")
    await pg.click("[data-act=rec-amp]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(1500)
    await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.result .band-row"); await MT.settle(pg)
    await pg.click("[data-act=ref-this]"); await pg.wait_for_selector("#f-name"); await pg.click("[data-act=save-do]")
    await pg.wait_for_selector("#app.idle [data-act=rec-amp]"); await MT.settle(pg)
    await pg.reload(); await pg.wait_for_selector("#app.idle .mic:has-text('見本')"); await MT.settle(pg)
    ref = (await pg.text_content("#app [data-ref-row]") or "")
    gate.check("なし" not in ref and not await pg.locator("#app .info, #app .note").count(), f"{w}x{h} 収まり（amp 比べる相手あり）", "比べる相手があり、知らせの行は出ていない", ref)
    await fit_check(gate, pg, "amp 比べる相手あり", w, h, "amp", shot=f"illust_idle_amp_ref_{w}x{h}.png")
    gate.check(not errors, f"{w}x{h} 収まり", "コンソールにエラーなし", " | ".join(errors[:3]))
    await ctx.close()


async def run_fit_small(gate, browser, base, w, h):
    """高さ 600〜740px の画面：送らずに、タブ・絵の全体・図の上半分・音量が帯より上に見える（手順の行は送れば届けばよい）。
    置く前の画面に見出しが1つある（読み上げ用）。名前の欄に入力するとき、欄が帯の後ろに入らない"""
    errors = []
    ctx, pg = await MT.new_page(browser, w, h, errors, False, base)
    for place in ("seat", "amp"):
        await fresh(pg, base, place)
        await fit_check(gate, pg, f"{place} 録る前", w, h, place, shot=f"illust_small_{place}_{w}x{h}.png", steps_required=False)
        n = await pg.get_by_role("heading").count()
        gate.check(n >= 1, f"{w}x{h} 見出し（{place}）", "置く前の画面に、読み上げに届く見出しが1つ以上ある", str(n))
    gate.check(not errors, f"{w}x{h} 収まり（小さい画面）", "コンソールにエラーなし", " | ".join(errors[:3]))
    await ctx.close()


KEY_JS = r"""(sel) => { const e = document.querySelector(sel); e.scrollIntoView({ block: 'nearest' }); const r = e.getBoundingClientRect();
  const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); const foot = document.querySelector('#app .foot').getBoundingClientRect();
  return { top: r.top, bottom: r.bottom, foot: foot.top, vh: innerHeight, focus: document.activeElement === e, hit: hit === e ? 'input' : (hit ? hit.tagName + '.' + hit.className : 'none') }; }"""


async def run_keyboard(gate, browser, base, w, h):
    """名前の欄を押し、キーボードが出たつもりで見える高さを縮める。見える所まで送られた欄が、録るボタンの帯の後ろに入らない"""
    errors = []
    for place, sel in (("seat", "#venue"), ("amp", "#amp-name")):
        for kh in (600, 640):
            ctx, pg = await MT.new_page(browser, w, h, errors, False, base)
            await fresh(pg, base, place)
            await pg.locator(sel).scroll_into_view_if_needed(); await pg.click(sel)
            await pg.set_viewport_size({"width": w, "height": kh}); await pg.wait_for_timeout(200)
            r = await pg.evaluate(KEY_JS, sel)
            gate.check(r["focus"] and r["hit"] == "input" and r["bottom"] <= r["foot"] + 0.5, f"{w}x{h}→高さ{kh} 入力（{place}）",
                       f"入力中の名前の欄が、帯（上端 {r['foot']:.0f}）より上に見える（欄 {r['top']:.0f}–{r['bottom']:.0f}）", json.dumps(r, ensure_ascii=False))
            await pg.keyboard.type("テスト"); v = await pg.input_value(sel)
            gate.check(v.endswith("テスト"), f"{w}x{h}→高さ{kh} 入力（{place}）", "そのまま字が打てる", v)
            await ctx.close()
    gate.check(not errors, f"{w}x{h} 入力", "コンソールにエラーなし", " | ".join(errors[:3]))


async def run_sizes(gate, browser, base, w, h, notes):
    """WIDE・NOTES の大きさ：録るボタンが画面の中、文字の重なりなし。低い画面は絵を省き、案内に要点が残る"""
    ctx = await browser.new_context(viewport={"width": w, "height": h})
    pg = await ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    await pg.goto(base + "index.html?mock=1" + ("&case=agc#d=zAAAA" if notes else ""))
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]"); await MT.settle(pg)
    tag = "注意あり" if notes else "広い・低い"
    for place, rec in (("seat", "rec-solo"), ("amp", "rec-amp")):
        await to_place(pg, place)
        await pg.evaluate("document.querySelector('#app').scrollTop = 0")
        r = await pg.evaluate(U.REACH if h < 560 else U.IN_VIEW, f"[data-act={rec}]")      # 低い画面は送れば届く（ui_test.py の WIDE と同じ決まり）
        await pg.evaluate("document.querySelector('#app').scrollTop = 0")
        ov = (await pg.evaluate(U.CHECK_JS))["overlap"]
        il = await pg.evaluate("(() => { const b = document.querySelector('#app [data-illust]'); if (!b) return 'なし'; const r = b.getBoundingClientRect(); return r.height > 0 ? 'あり' : '省いた'; })()")
        hint = (await pg.text_content("#app .foot .hint") or "")
        low = h <= 600      # 高さ 600px 以下は絵を省く
        if low:
            keys = ["ステージに向け"] if place == "seat" else ["スピーカーの正面", "50cm"]
            gate.check(il == "省いた" and all(k in hint for k in keys), f"{w}x{h} {tag}（{place}）", f"低い画面では絵を省き、案内に要点（{'・'.join(keys)}）が残る", f"{il} {hint}")
        else:
            gate.check(il == "あり", f"{w}x{h} {tag}（{place}）", "絵がある", il)
        gate.check(r == "ok" and not ov, f"{w}x{h} {tag}（{place}）", "録るボタンが画面の中（高さ 560px 未満は送れば届く）・文字の重なりなし", f"{r} {' / '.join(ov[:3])}")
        if h > 560:
            be = []
            for k in range(3):     # 送りながら（先頭・途中・最後）
                await pg.evaluate("(k) => { const a = document.querySelector('#app'); a.scrollTop = (a.scrollHeight - a.clientHeight) * k / 2; }", k)
                be += await pg.evaluate(BAND_EDGE_JS)
            await pg.evaluate("document.querySelector('#app').scrollTop = 0")
            gate.check(not be, f"{w}x{h} {tag}（{place}）", "送りながら見ても、帯の左右の外側のいちばん上は帯の地", " / ".join(be[:4]))
        await pg.screenshot(path=os.path.join(SHOTS, f"illust_{'notes' if notes else 'wide'}_{place}_{w}x{h}.png"))
    gate.check(not errs, f"{w}x{h} {tag}", "コンソールにエラーなし", " | ".join(errs[:3]))
    await ctx.close()


async def main():
    os.makedirs(SHOTS, exist_ok=True)
    for f in os.listdir(SHOTS):
        if (f.startswith("illust_") or f.startswith("motion_rec_")) and f.endswith(".png"): os.remove(os.path.join(SHOTS, f))
    port = U.free_port()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://localhost:{port}/"
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2): break
        except OSError: time.sleep(0.1)
    gate = MT.Gate()
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            jobs = []
            for w, h in [(390, 844), (360, 740)]:
                jobs += [(run_curtain, (w, h)), (run_illust, (w, h)), (run_fit, (w, h))]
            for w, h in [(320, 568), (360, 740), (390, 844)]:
                jobs.append((run_tabs, (w, h)))
            for w, h in [(360, 570), (390, 580), (360, 600), (390, 600), (360, 620), (360, 640), (390, 700)]:     # 620 以下：図は 60px 以上でよい（css の決まり）。600 以下：絵を省く
                jobs.append((run_fit_small, (w, h)))
            for w, h in [(390, 844), (360, 740)]:
                jobs.append((run_keyboard, (w, h)))
            for fn, (w, h) in jobs:
                print(f"== {fn.__name__} {w}x{h}")
                try: await fn(gate, browser, base, w, h)
                except Exception as e: gate.fail(f"{w}x{h} {fn.__name__}", f"操作の途中で止まった: {type(e).__name__}: {str(e).splitlines()[0]}")
            for notes, sizes in ((False, U.WIDE), (True, U.NOTES)):
                for w, h in sizes:
                    try: await run_sizes(gate, browser, base, w, h, notes)
                    except Exception as e: gate.fail(f"{w}x{h} 大きさ", f"操作の途中で止まった: {type(e).__name__}: {str(e).splitlines()[0]}")
            # 置く前（客席・アンプの前）を決まった大きさで残す（目で見る用）
            for w, h in [(390, 844), (360, 740), (320, 568), (1366, 700), (1280, 600)]:
                ctx = await browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2 if w < 500 else 1)
                pg = await ctx.new_page()
                await pg.goto(base + "index.html?mock=1"); await pg.wait_for_selector("#app.idle [data-act=rec-solo]"); await MT.settle(pg)
                for place in ("seat", "amp"):
                    await to_place(pg, place)
                    await pg.screenshot(path=os.path.join(SHOTS, f"illust_screen_{place}_{w}x{h}.png"))
                await ctx.close()
            await browser.close()
    finally:
        srv.terminate()
    print("ILLUST GATE: PASS" if gate.bad == 0 else f"ILLUST GATE: NG（{gate.bad}件）")
    sys.exit(0 if gate.bad == 0 else 1)


if __name__ == "__main__":
    asyncio.run(main())
