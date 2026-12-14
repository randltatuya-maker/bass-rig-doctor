"""動きの試験（MOTION GATE）。index.html?mock=1 を 390×844 と 360×740 で開き、A〜J の動きを確かめる：
  - 動きあり（既定）：きっかけの直後に動きが走っている（document.getAnimations()）／終わった後の文字・位置・選択が正しい
  - 動きを減らす設定（reduced_motion='reduce'）：transform・clip-path の動きが走らない／数字は最初から最終の値
  - 走っている動きの property は transform・opacity・clip-path だけ
  - 390×844 では、動きの途中のコマを tests/ui/shots/motion_*.png に残す（動きを止めて、その時刻へ送って撮る）
最後に MOTION GATE: PASS か NG を出す（NG は終了コード1）。
録り直して判定が変わる場面（B）は、見本の音の2回目のバンドだけ音量を半分にした mock-engine.js を、この試験の中だけで返して作る。
"""
import asyncio, contextlib, json, os, socket, subprocess, sys, time
from playwright.async_api import async_playwright

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SHOTS = os.path.join(ROOT, "tests", "ui", "shots")
VIEWPORTS = [(390, 844), (360, 740)]
ALLOWED = {"transform", "opacity", "clipPath", "clip-path"}
META = {"offset", "easing", "composite", "computedOffset"}

# いま走っている動き（有限のもの・無限のもの）を、相手・中身・長さで返す
ANIMS_JS = r"""() => document.getAnimations().map(a => {
  const t = a.effect && a.effect.target, tm = a.effect.getComputedTiming(), ti = a.effect.getTiming();
  let props = [];
  if (a.transitionProperty) props = [a.transitionProperty];
  else props = [...new Set(a.effect.getKeyframes().flatMap(k => Object.keys(k)))];
  const cls = t ? (t.className && (t.className.baseVal ?? t.className)) || '' : '';
  return { kind: a.constructor.name, cls: String(cls), tag: t ? t.tagName : '', id: t && t.id || '',
           sel: t && t.dataset ? Object.keys(t.dataset).join(',') : '', props, dur: ti.duration, delay: ti.delay,
           iter: ti.iterations === Infinity ? 'inf' : ti.iterations, end: tm.endTime, state: a.playState,
           frames: a.transitionProperty ? [] : a.effect.getKeyframes().map(k => k.transform || k.clipPath || k.opacity) };
})"""
SETTLED_JS = """() => document.getAnimations().filter(a => { const t = a.effect && a.effect.getComputedTiming();
  return (a.playState === 'running' || a.playState === 'pending') && t && Number.isFinite(t.endTime) && t.endTime < 5000; }).length === 0"""
FREEZE_JS = "() => { window.__frz = document.getAnimations(); window.__frz.forEach(a => a.pause()); return window.__frz.length; }"
SEEK_JS = """async (t) => { for (const a of window.__frz) { try { const e = a.effect.getComputedTiming().endTime;
  if (Number.isFinite(e) && t >= e) { if (a.playState !== 'finished') a.finish(); } else a.currentTime = t; } catch (e) {} }
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); }"""
THAW_JS = "() => (window.__frz || []).forEach(a => { if (a.playState === 'paused') a.play(); })"
EXPECT_JS = r"""async (half) => {
  const m = await import('./js/mock-engine.js'), a = await import('./js/analysis.js');
  const au = m.synthMockAudio({});
  const band = half ? au.band.map(x => x * 0.5) : au.band;
  const c = a.compareTakes(a.analyzeTake(au.solo, au.sampleRate), a.analyzeTake(band, au.sampleRate));
  const r = (g) => { const x = Math.round(g); return String(Object.is(x, -0) ? 0 : x); };
  return { gaps: c.bands.map(b => r(b.gapDb)), words: c.bands.map(b => a.VERDICT_WORD[b.verdict]), worst: c.worst };
}"""
# 時間のバーの再生位置の線（左からの px と、transform の値）
PH_JS = r"""() => { const ph = document.querySelector('#app .scrub-ph'), bar = document.querySelector('#app [data-scrub-bar]');
  if (!ph || !bar) return { x: -1, tf: '' }; return { x: ph.getBoundingClientRect().left - bar.getBoundingClientRect().left, tf: ph.style.transform }; }"""
READ_JS = r"""() => ({
  gaps: [...document.querySelectorAll('#app .band-row .gap')].map(s => s.firstChild.textContent.trim()),
  words: [...document.querySelectorAll('#app .band-row .vw')].map(s => s.firstChild.textContent.trim()),
  pressed: [...document.querySelectorAll('#app .band-row')].map(r => r.getAttribute('aria-pressed')),
  ghosts: document.querySelectorAll('.row-ghost, .screen-ghost, .vw-old, .row-flash, .pulse-ring, .tk').length,
})"""


def free_port():
    with contextlib.closing(socket.socket()) as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


class Gate:
    def __init__(self): self.bad = 0
    def fail(self, label, msg): self.bad += 1; print(f"   NG {label}: {msg}")
    def ok(self, label, msg): print(f"   ok {label}: {msg}")
    def check(self, cond, label, msg, detail=""):
        if cond: self.ok(label, msg)
        else: self.fail(label, msg + (f"（{detail}）" if detail else ""))


async def anims(pg): return await pg.evaluate(ANIMS_JS)


def bad_props(lst):
    out = []
    for a in lst:
        p = set(a["props"]) - META
        if a["kind"] == "CSSTransition": p = {a["props"][0]}
        extra = p - ALLOWED
        if extra: out.append(f"{a['cls'] or a['tag']}:{','.join(sorted(extra))}")
    return out


def has(lst, cls=None, prop=None, tag=None, sel=None):
    for a in lst:
        if cls and cls not in a["cls"].split(): continue
        if tag and a["tag"] != tag: continue
        if sel and sel not in a["sel"].split(","): continue
        if prop and prop not in a["props"]: continue
        return True
    return False


async def settle(pg):
    await pg.wait_for_function(SETTLED_JS, timeout=8000)
    await pg.evaluate("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")


async def frames(pg, name, ts, shots):
    """動きを止めて、各時刻へ送って撮る（撮るのにかかる時間で、コマの時刻がずれないように）"""
    if shots:
        for t in ts:
            await pg.evaluate(SEEK_JS, t)
            await pg.screenshot(path=os.path.join(SHOTS, f"motion_{name}_{t:04d}ms.png"))
    await pg.evaluate(THAW_JS)


async def new_page(browser, w, h, errors, reduced, base):
    ctx = await browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True,
                                    reduced_motion="reduce" if reduced else "no-preference")
    # 2回目のバンドの録音だけ音量を半分にする（録り直して判定が変わる場面を作るため。試験の中だけ）
    async def patch(route):
        body = open(os.path.join(ROOT, "js", "mock-engine.js"), encoding="utf-8").read()
        src = "const pcm = audio[kind];"
        assert src in body, "mock-engine.js の stopTake が想定と違う"
        body = body.replace(src, "let pcm = audio[kind]; if (kind === 'band' && window.__halfBand && (window.__bandN = (window.__bandN || 0) + 1) > 1) pcm = pcm.map((x) => x * 0.5);")
        await route.fulfill(status=200, content_type="text/javascript", body=body)
    await ctx.route("**/js/mock-engine.js", patch)
    pg = await ctx.new_page()
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errors.append("pageerror " + str(e)))
    return ctx, pg


async def js_click(pg, sel, wait_for=None):
    """JS で押して、動きが作られたらすぐ止める（Playwright の click は戻るまでに時間がかかることがあるため）"""
    return await pg.evaluate("""async ([s, w]) => {
      document.querySelector(s).click();
      if (w) { const t0 = performance.now(); while (!document.querySelector(w) && performance.now() - t0 < 4000) await new Promise(r => setTimeout(r, 0)); }
      else await new Promise(r => setTimeout(r, 0));
      window.__frz = document.getAnimations(); window.__frz.forEach(a => a.pause()); return window.__frz.length; }""", [sel, wait_for])


async def drag_bar(pg, f0, f1):
    """時間のバーをなぞり、離した直後に動きを止めて返す"""
    bb = await pg.locator("#app [data-scrub-bar]").bounding_box()
    y = bb["y"] + bb["height"] / 2
    await pg.mouse.move(bb["x"] + bb["width"] * f0, y); await pg.mouse.down()
    await pg.mouse.move(bb["x"] + bb["width"] * f1, y, steps=6)
    await pg.mouse.up()
    await pg.evaluate(FREEZE_JS)
    return await anims(pg)


async def run_motion(gate, browser, base, w, h):
    L = f"{w}x{h}"
    shots = (w, h) == (390, 844)
    errors = []
    ctx, pg = await new_page(browser, w, h, errors, False, base)
    await pg.goto(base + "index.html?mock=1")
    await pg.evaluate("window.__halfBand = true")
    await pg.wait_for_selector("#app.idle .mic:has-text('見本')")
    await pg.wait_for_function("document.querySelector('[data-live-path]').getAttribute('d').length > 100")
    allseen = []

    # E. 録音の始まり：朱の画面が上から幕のように開く（12/14 に丸く広がる形から変えた。#app は clip-path の inset で開き、位置は動かさない。細かい確かめは illust_test.py の幕の試験）
    await js_click(pg, "[data-act=rec-solo]", "#app.rec")
    a = await anims(pg); allseen += a
    gate.check(has(a, tag="MAIN", prop="clipPath") and not has(a, tag="MAIN", prop="transform") and await pg.locator(".screen-ghost.under").count() == 1, f"{L} E 録音の始まり", "#app が clip-path の inset で上から開き（位置は動かさない）、前の画面の写しが下にある", json.dumps([x["cls"] or x["tag"] for x in a], ensure_ascii=False))
    await frames(pg, "rec_start", [0, 150, 300, 500], shots)
    await settle(pg)
    gate.check(await pg.locator(".screen-ghost").count() == 0 and await pg.evaluate("getComputedStyle(document.getElementById('app')).clipPath") == "none"
               and await pg.evaluate("getComputedStyle(document.getElementById('app')).transform") == "none", f"{L} E 終わった後", "写しが消え、#app に clip-path・transform が残っていない")
    await pg.wait_for_timeout(900)

    # E→G. 止める：朱が引いて、置く前（1が済み）へ。「済み」が判を押すように出て、数字が 1→2
    await js_click(pg, "[data-act=stop]", ".screen-ghost.over")
    a = await anims(pg); allseen += a
    gate.check(has(a, cls="screen-ghost", prop="clipPath"), f"{L} E 止めたとき", "録音中の画面の写しが clip-path の inset で下から上へ閉じていく")
    gate.check(has(a, cls="s", prop="transform") and has(a, sel="stepN", prop="transform") and has(a, cls="ln", prop="transform"), f"{L} G 単体を録り終えた", "「済み」の判・ボタンの数字・見出しが動いている", json.dumps([x["cls"] + "/" + x["sel"] for x in a], ensure_ascii=False))
    await frames(pg, "idle_after_solo", [0, 150, 300, 600], shots)
    await settle(pg)
    st = await pg.evaluate("[document.querySelector('.step.done .s').textContent.trim(), document.querySelector('[data-step-n]').textContent.trim(), document.querySelector('h1.lead').textContent.trim(), document.querySelectorAll('.screen-ghost').length]")
    gate.check(st[0].startswith("済み") and st[1] == "2" and st[2] == "つぎは、バンドで録る。" and st[3] == 0, f"{L} G 終わった後", "「済み」・数字 2・見出しが最終の状態", str(st))

    # A. 結果が出た瞬間
    await pg.click("[data-act=rec-band]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(1000)
    await js_click(pg, "[data-act=stop]", "#app.result .band-row .tk")
    a = await anims(pg); allseen += a
    exp = await pg.evaluate(EXPECT_JS, False)
    mid = await pg.evaluate(READ_JS)
    tk0 = await pg.evaluate("[...document.querySelectorAll('#app .band-row .tk')].map(t => t.firstChild.textContent)")
    gate.check(has(a, cls="ln", prop="transform") and has(a, cls="reg-b", prop="clipPath") and has(a, cls="reg-w") and has(a, cls="b", prop="transform") and has(a, cls="tk") and has(a, cls="row-ghost", prop="clipPath") and has(a, cls="pulse-ring"),
               f"{L} A 結果が出た瞬間", "見出し・図（青は clip-path）・バー・数字・選択の印・脈が動いている")
    gate.check(mid["gaps"] == exp["gaps"] and mid["words"] == exp["words"], f"{L} A 数えている途中", f"テストが読む .gap・.vw は最初から最終の値 {mid['gaps']}", str(mid))
    gate.check(len(tk0) == 5 and all(t == "0" for t in tk0), f"{L} A 数字", "上に重ねた札は 0 から数え始める", str(tk0))
    ends = [x["end"] for x in a if x["cls"] != "screen-ghost" and isinstance(x["end"], (int, float))]
    gate.check(max(ends) <= 1500, f"{L} A 長さ", f"結果の動きは朱が引き始めてから {max(ends):.0f}ms で終わる（朱が引く 320ms と重ねる）")
    await frames(pg, "result_enter", [0, 150, 400, 800, 1500], shots)
    await settle(pg)
    fin = await pg.evaluate(READ_JS)
    gate.check(fin["gaps"] == exp["gaps"] and fin["words"] == exp["words"] and fin["ghosts"] == 0 and fin["pressed"] == [str(i == exp["worst"]).lower() for i in range(5)],
               f"{L} A 終わった後", "数字・言葉・選択（いちばん埋もれている帯）が正しく、重ねた物が残っていない", str(fin))
    lbl = (await pg.text_content("[data-act=play-band]")).strip()
    gate.check(lbl == "胴だけ聴く", f"{L} A 聴くボタン", f"「{lbl}」")
    if shots: await pg.screenshot(path=os.path.join(SHOTS, "motion_result_final.png"))

    # C. 帯を選ぶ（結果B）
    x_before = await pg.evaluate("[...document.querySelectorAll('[data-sel-line]')].map(l => l.style.transform)")
    await js_click(pg, ".band-row[data-i='3']")
    a = await anims(pg); allseen += a
    gate.check(sum(1 for x in a if "row-ghost" in x["cls"].split() and "clipPath" in x["props"]) == 2, f"{L} C 選択の印", "前の行から抜け、新しい行に左から刷られる（clip-path）")
    gate.check(sum(1 for x in a if x["kind"] == "CSSTransition" and "selLine" in x["sel"]) == 2, f"{L} C 破線", "2本の破線が transform で横にすべる")
    gate.check(any(x["tag"] == "SPAN" and "transform" in x["props"] for x in a), f"{L} C 聴くボタン", "「◯◯だけ聴く」の文字が入れ替わる")
    await frames(pg, "select_band", [0, 100, 250], shots)
    await settle(pg)
    fin = await pg.evaluate(READ_JS)
    x_after = await pg.evaluate("[...document.querySelectorAll('[data-sel-line]')].map(l => l.style.transform)")
    lbl = (await pg.text_content("[data-act=play-band]")).strip()
    gate.check(fin["pressed"] == ["false", "false", "false", "true", "false"] and fin["ghosts"] == 0 and x_after != x_before and lbl == "芯だけ聴く",
               f"{L} C 終わった後", "選んだ行だけが選ばれ、破線が動き、ボタンは「芯だけ聴く」", f"{fin} {x_before}→{x_after} {lbl}")
    # 続けて速く押しても、選択が1つだけ残る
    await pg.evaluate("document.querySelector(\".band-row[data-i='0']\").click(); document.querySelector(\".band-row[data-i='4']\").click(); document.querySelector(\".band-row[data-i='1']\").click();")
    await settle(pg)
    fin = await pg.evaluate(READ_JS)
    gate.check(fin["pressed"] == ["false", "true", "false", "false", "false"] and fin["ghosts"] == 0, f"{L} C 連打", "最後に押した行だけが選ばれている", str(fin))

    # D. 聴く録音のタブ：下線がすべる
    await js_click(pg, "[data-act=src-solo]")
    a = await anims(pg); allseen += a
    gate.check(any(x["kind"] == "CSSTransition" and "src-ind" in x["cls"] and x["props"] == ["transform"] for x in a), f"{L} D タブ", "下線が transform ですべる")
    await pg.evaluate(THAW_JS); await settle(pg)
    al = await pg.evaluate("(() => { const i = document.querySelector('.src-ind').getBoundingClientRect(), t = document.querySelector('[data-act=src-solo]').getBoundingClientRect(); return [Math.abs(i.left - t.left), Math.abs(i.right - t.right), document.querySelector('[data-act=src-solo]').getAttribute('aria-pressed')]; })()")
    gate.check(al[0] < 1 and al[1] < 1 and al[2] == "true", f"{L} D 終わった後", "下線が「ベース単体」の真下", str(al))

    # F. 聴いている間：進み具合の線と、破線の脈
    await pg.click("[data-act=play-band]")
    await pg.wait_for_function("document.querySelector('[data-act=play-band]').textContent.includes('止める')")
    a = await anims(pg); allseen += a
    # 再生の位置は、時間のバーの線（engine.position() を毎フレーム読んで transform で動かす）。ボタンの下の線（.prog）はなくした
    ph0 = await pg.evaluate(PH_JS); await pg.wait_for_timeout(500); ph1 = await pg.evaluate(PH_JS)
    gate.check(ph1["x"] > ph0["x"] + 2 and ph1["tf"].startswith("translateX(") and await pg.locator(".prog").count() == 0 and sum(1 for x in a if x["iter"] == "inf" and "selLine" in x["sel"]) == 2,
               f"{L} F 聴いている間", "時間のバーの再生位置の線が transform で進み、破線が脈打つ（ボタンの下の線はない）", f"{ph0}→{ph1}")
    await pg.click("[data-act=play-band]")
    await pg.wait_for_function("document.querySelector('[data-act=play-band]').textContent.includes('だけ聴く')")
    await settle(pg)
    a = await anims(pg)
    gate.check(not any(x["iter"] == "inf" for x in a) and await pg.locator(".prog").count() == 0, f"{L} F 止めたら", "脈がすぐ消える")
    # F2. 時間のバーをなぞって範囲を作る：出るときの動きは opacity だけ
    a = await drag_bar(pg, 0.3, 0.6); allseen += a
    gate.check(await pg.locator("[data-loop-line]").count() == 1 and all(not ((set(x["props"]) - META) - {"opacity"}) for x in a if "scrub" in x["cls"] or x["sel"].startswith("scrub")),
               f"{L} F2 くり返しの範囲", "範囲と1行が出る（動きは opacity だけ）", json.dumps([(x["cls"], x["props"]) for x in a], ensure_ascii=False))
    await pg.evaluate(THAW_JS); await settle(pg)
    await pg.click("[data-act=loop-off]"); await settle(pg)
    await pg.click("[data-act=play-band]"); await settle(pg)
    await pg.click("[data-act=src-band]")

    # D. 図で見る／言葉で見る
    await js_click(pg, "[data-act=view]")
    a = await anims(pg); allseen += a
    gate.check(has(a, cls="res-scroll", prop="opacity"), f"{L} D 図／言葉", "中身がふわっと入れ替わる")
    await pg.evaluate(THAW_JS); await settle(pg)

    # C. 結果A：札の枠がすべり、下の文が入れ替わる
    await js_click(pg, ".card button[data-i='3']")
    a = await anims(pg); allseen += a
    gate.check(has(a, cls="card-frame", prop="transform") and has(a, cls="say"), f"{L} C 結果A", "札の枠がすべり、下の文が入れ替わる")
    await frames(pg, "select_card", [0, 100, 250], shots)
    await settle(pg)
    fr = await pg.evaluate("(() => { const f = document.querySelector('.card-frame').getBoundingClientRect(), b = document.querySelector('.card button[data-i=\"3\"]').getBoundingClientRect(); return [f.left <= b.left - 3, f.right >= b.right + 3, document.querySelector('.say b').textContent, document.querySelector('.card button[data-i=\"3\"]').getAttribute('aria-pressed')]; })()")
    gate.check(fr[0] and fr[1] and fr[2].startswith("芯が") and fr[3] == "true", f"{L} C 結果A 終わった後", "枠が「芯」の札を囲み、下の文が「芯が…」", str(fr))
    await pg.click("[data-act=view]"); await settle(pg)

    # 録り直す前の結果を1件残しておく（一覧に2件並べるため）
    await pg.click("[data-act=save]"); await settle(pg); await pg.click("[data-act=save-do]"); await pg.wait_for_selector("#app.result .status"); await settle(pg)

    # B. 録り直して結果が変わった：前の値から数え直し、言葉が入れ替わった行は合図
    prev = await pg.evaluate(READ_JS)
    await pg.click("[data-act=rec-band]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(1000)
    await js_click(pg, "[data-act=stop]", "#app.result .band-row .tk")
    a = await anims(pg); allseen += a
    exp2 = await pg.evaluate(EXPECT_JS, True)
    tk0 = await pg.evaluate("[...document.querySelectorAll('#app .band-row')].map(r => { const t = r.querySelector('.tk'); return t ? t.firstChild.textContent : null; })")
    changed = [i for i in range(5) if exp["words"][i] != exp2["words"][i]]
    olds = await pg.evaluate("[...document.querySelectorAll('#app .band-row')].map(r => { const o = r.querySelector(':scope > .vw-old'); return o ? o.textContent : null; })")
    flashes = await pg.evaluate("[...document.querySelectorAll('#app .band-row')].map(r => !!r.querySelector('.row-flash'))")
    gate.check(tk0 == prev["gaps"], f"{L} B 数字", f"前の結果の値 {prev['gaps']} から数え始める", str(tk0))
    gate.check(len(changed) > 0 and all(olds[i] == exp["words"][i] and flashes[i] for i in changed) and all(olds[i] is None for i in range(5) if i not in changed),
               f"{L} B 言葉", f"判定が変わった行（{changed}）だけ、前の言葉が抜けて行が1回明るくなる", f"{olds} {flashes}")
    await frames(pg, "rerecord_change", [0, 300, 600, 900, 1500], shots)
    await settle(pg)
    fin = await pg.evaluate(READ_JS)
    gate.check(fin["gaps"] == exp2["gaps"] and fin["words"] == exp2["words"] and fin["ghosts"] == 0, f"{L} B 終わった後", f"新しい値 {exp2['gaps']} と言葉", str(fin))

    # H. ページの出入り（記録に残す→一覧→消す確認）と、知らせの1行（G）
    await js_click(pg, "[data-act=save]")
    a = await anims(pg); allseen += a
    gate.check(has(a, cls="page", prop="transform"), f"{L} H 記録に残す", "12px 下から出る")
    await pg.evaluate(THAW_JS); await settle(pg)
    await pg.click("[data-act=save-do]"); await pg.wait_for_selector("#app.result .status")
    a = await anims(pg); allseen += a
    gate.check(has(a, cls="status", prop="transform"), f"{L} G 知らせの1行", "「記録に残しました」が 4px 下から出る")
    await settle(pg)
    await js_click(pg, ".status-row [data-act=list]", "#app.list .item")
    await pg.wait_for_timeout(0)
    a = await anims(pg); allseen += a
    items = sorted([x["delay"] for x in a if "item" in x["cls"].split()])
    gate.check(has(a, cls="page-title") and len(items) >= 2 and items[1] - items[0] == 40, f"{L} H 一覧", f"項目が 40ms ずつずれて出る {items}")
    await pg.evaluate(THAW_JS); await settle(pg)
    await js_click(pg, ".item [data-act=del]", ".confirm")
    a = await anims(pg); allseen += a
    gate.check(has(a, cls="confirm", prop="opacity"), f"{L} H 消す確認", "その場でふわっと出る")
    await pg.evaluate(THAW_JS); await settle(pg)
    await pg.click("[data-act=del-no]")
    await js_click(pg, "[data-act=back]")
    await pg.evaluate(THAW_JS); await settle(pg)
    await js_click(pg, "[data-act=share]", "[data-qr] svg")
    a = await anims(pg); allseen += a
    gate.check(has(a, cls="page", prop="transform"), f"{L} H 家へ持ち帰る", "リンクを作り終えて描き直しても、出る動きが続く")
    await pg.evaluate(THAW_JS); await settle(pg)

    # I. 押した反応：:active で scale(0.97)
    await pg.click("[data-act=back]"); await settle(pg)
    box = await pg.locator("[data-act=src-solo]").bounding_box()
    await pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2); await pg.mouse.down(); await pg.wait_for_timeout(250)
    tr = await pg.evaluate("[getComputedStyle(document.querySelector('[data-act=src-solo]')).transform, getComputedStyle(document.querySelector('[data-act=src-solo]')).transitionDuration]")
    await pg.mouse.up()
    gate.check(tr[0].startswith("matrix(0.97,") and "0.12s" in tr[1], f"{L} I 押した反応", f"押している間 {tr[0]}（{tr[1]}）")

    gate.check(not bad_props(allseen), f"{L} property", "動かしているのは transform・opacity・clip-path だけ", ", ".join(bad_props(allseen)[:5]))
    gate.check(not errors, f"{L} コンソール", "エラーなし", " | ".join(errors[:3]))
    await ctx.close()

    # H. エラーの画面
    errs = []
    ctx, pg = await new_page(browser, w, h, errs, False, base)
    await pg.goto(base + "index.html?mock=1&case=denied")
    await pg.wait_for_selector("[data-error=denied]")
    a = await anims(pg)
    gate.check(has(a, cls="page", prop="transform") or await pg.evaluate("document.getAnimations().length === 0 && performance.now() > 400"), f"{L} H エラー", "12px 下から出る（読み込みが遅く、もう終わっていてもよい）")
    await ctx.close()


async def run_reduced(gate, browser, base, w, h):
    L = f"{w}x{h} 動きを減らす"
    errors = []
    ctx, pg = await new_page(browser, w, h, errors, True, base)
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]")
    seen = []
    await js_click(pg, "[data-act=rec-solo]", "#app.rec"); seen += await anims(pg)
    gate.check(await pg.locator(".screen-ghost").count() == 0, L, "録音の始まりに幕の動きがない（写しを置かない）")
    await pg.evaluate(THAW_JS); await pg.wait_for_timeout(700)
    await js_click(pg, "[data-act=stop]", "#app.idle [data-act=rec-band]"); seen += await anims(pg)
    await pg.evaluate(THAW_JS); await pg.wait_for_timeout(300)
    await pg.click("[data-act=rec-band]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(700)
    await js_click(pg, "[data-act=stop]", "#app.result .band-row")
    seen += await anims(pg)
    exp = await pg.evaluate(EXPECT_JS, False)
    rd = await pg.evaluate(READ_JS)
    tks = await pg.locator(".tk").count()
    gate.check(tks == 0 and rd["gaps"] == exp["gaps"] and rd["pressed"] == [str(i == exp["worst"]).lower() for i in range(5)], L, "数字は最初から最終の値、選択の印も最初から付いている", f"{rd} tk={tks}")
    await pg.evaluate(THAW_JS); await settle(pg)
    await js_click(pg, ".band-row[data-i='3']"); seen += await anims(pg)
    rd = await pg.evaluate(READ_JS)
    gate.check(rd["pressed"][3] == "true" and rd["ghosts"] == 0, L, "帯を選ぶと、その場で印が付く（刷る動きなし）")
    await pg.evaluate(THAW_JS)
    await js_click(pg, "[data-act=src-solo]"); seen += await anims(pg)
    await pg.evaluate(THAW_JS)
    await pg.click("[data-act=play-band]")
    await pg.wait_for_function("document.querySelector('[data-act=play-band]').textContent.includes('止める')")
    a = await anims(pg)
    ph0 = await pg.evaluate(PH_JS); await pg.wait_for_timeout(500); ph1 = await pg.evaluate(PH_JS)
    gate.check(ph1["x"] > ph0["x"] + 2 and not any(x["iter"] == "inf" for x in a), L, "再生位置の線（情報）は動き、脈打つ動きは止まっている", f"{ph0}→{ph1}")
    seen += [x for x in a if "prog" not in x["cls"].split()]
    await pg.click("[data-act=play-band]")
    seen += await drag_bar(pg, 0.2, 0.5)
    gate.check(await pg.locator("[data-loop-line]").count() == 1, L, "なぞるとくり返しの範囲ができる")
    await pg.evaluate(THAW_JS)
    await js_click(pg, "[data-act=view]"); seen += await anims(pg)
    await pg.evaluate(THAW_JS)
    moved = [f"{x['cls'] or x['tag']}:{x['props']}" for x in seen if (set(x["props"]) - META) - {"opacity"}]
    long_ = [f"{x['cls'] or x['tag']}:{x['dur']}" for x in seen if isinstance(x["dur"], (int, float)) and x["dur"] > 150]
    gate.check(not moved, L, "transform・clip-path の動きが走らない", ", ".join(moved[:5]))
    gate.check(not long_, L, "opacity の動きは 150ms 以内", ", ".join(long_[:5]))
    gate.check(not errors, L, "コンソールにエラーなし", " | ".join(errors[:3]))
    await ctx.close()


# アンプの前：タブの下線（客席／アンプの前、比べる相手／いま録った音）と、結果が出た瞬間の順番の案内（比べる相手なし・あり・録り直し）
AMP_READ_JS = r"""() => ({
  gaps: [...document.querySelectorAll('#app .band-row .gap')].map(s => s.firstChild.textContent.trim()),
  words: [...document.querySelectorAll('#app .band-row .vw')].map(s => s.textContent.trim()),
  pressed: [...document.querySelectorAll('#app .band-row')].map(r => r.getAttribute('aria-pressed')),
  ghosts: document.querySelectorAll('.row-ghost, .screen-ghost, .vw-old, .row-flash, .pulse-ring, .tk').length,
})"""
AMP_EXPECT_JS = r"""async ([i, j]) => {
  const m = await import('./js/mock-engine.js'), a = await import('./js/analysis.js');
  const an = (k) => { const x = m.synthAmpAudio(k); return a.analyzeTake(x.pcm, x.sampleRate); };
  const sd = (g) => { const r = Math.round(g); return r > 0 ? '+' + r : (r < 0 ? '−' + Math.abs(r) : '0'); };
  const t = a.compareTone(an(i), an(j));
  return { gaps: t.bands.map(b => sd(b.diffDb)), words: t.bands.map(b => a.TONE_WORD[b.verdict]), focus: t.focus };
}"""


async def run_amp_motion(gate, browser, base, w, h):
    L = f"{w}x{h} アンプ"
    shots = (w, h) == (390, 844)
    errors = []
    ctx, pg = await new_page(browser, w, h, errors, False, base)
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle .mic:has-text('見本')")
    seen = []
    # タブの下線（客席 → アンプの前）：作り直した線が前の位置から transform ですべる
    await js_click(pg, "[data-act=place-amp]")
    a = await anims(pg); seen += a
    gate.check(any("src-ind" in x["cls"] and x["props"] and "transform" in x["props"] for x in a) and has(a, cls="ln", prop="transform"),
               f"{L} 置く場所のタブ", "下線が transform ですべり、見出しが下から入る", json.dumps([(x["cls"], x["props"]) for x in a], ensure_ascii=False))
    await frames(pg, "amp_place_tab", [0, 120, 250], shots)
    await settle(pg)
    al = await pg.evaluate("(() => { const i = document.querySelector('.place-tabs .src-ind').getBoundingClientRect(), t = document.querySelector('[data-act=place-amp]').getBoundingClientRect(); return [Math.abs(i.left - t.left) < 1, Math.abs(i.right - t.right) < 1]; })()")
    gate.check(al == [True, True], f"{L} 置く場所のタブ 終わった後", "下線が「アンプの前」の真下", str(al))
    # 録音の始まり・終わり（客席と同じ）
    await js_click(pg, "[data-act=rec-amp]", "#app.rec")
    a = await anims(pg); seen += a
    gate.check(has(a, tag="MAIN", prop="clipPath") and not has(a, tag="MAIN", prop="transform"), f"{L} 録音の始まり", "朱が上から開く（clip-path。位置は動かさない）")
    await pg.evaluate(THAW_JS); await settle(pg); await pg.wait_for_timeout(600)
    # 結果（比べる相手なし）が出た瞬間：見出し → 図（青）→ 帯の行のバーと数字 → 選んだ帯 → 聴くボタン
    await js_click(pg, "[data-act=stop]", "#app.result .band-row .tk")
    a = await anims(pg); seen += a
    gate.check(has(a, cls="screen-ghost", prop="clipPath") and has(a, cls="ln", prop="transform") and has(a, cls="reg-b", prop="clipPath") and has(a, cls="b", prop="transform")
               and has(a, cls="tk") and has(a, cls="row-ghost", prop="clipPath") and has(a, cls="pulse-ring"),
               f"{L} 結果（相手なし）が出た瞬間", "朱が上へ閉じ、見出し・図（青は clip-path）・バー・数字・選択の印・脈が動く")
    ends = [x["end"] for x in a if x["cls"] != "screen-ghost" and isinstance(x["end"], (int, float))]
    gate.check(max(ends) <= 1500, f"{L} 結果（相手なし） 長さ", f"{max(ends):.0f}ms で終わる")
    await frames(pg, "amp_result_noref", [0, 200, 500, 1000, 1500], shots)
    await settle(pg)
    fin = await pg.evaluate(AMP_READ_JS)
    gate.check(fin["ghosts"] == 0 and fin["pressed"].count("true") == 1, f"{L} 結果（相手なし） 終わった後", "重ねた物が残らず、選んだ帯は1つ", str(fin))
    # 比べる相手にして、もう一度録る → 結果（比べる相手あり）
    await pg.click("[data-act=ref-this]"); await pg.wait_for_selector("#f-name"); await settle(pg)
    await pg.click("[data-act=save-do]"); await pg.wait_for_selector("#app.idle [data-act=rec-amp]"); await settle(pg)
    await pg.click("[data-act=rec-amp]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(700)
    await js_click(pg, "[data-act=stop]", "#app.result .band-row .tk")
    a = await anims(pg); seen += a
    exp = await pg.evaluate(AMP_EXPECT_JS, [0, 1])
    mid = await pg.evaluate(AMP_READ_JS)
    tk0 = await pg.evaluate("[...document.querySelectorAll('#app .band-row .tk')].map(t => t.firstChild.textContent)")
    gate.check(has(a, cls="reg-w", prop="clipPath") and has(a, cls="reg-b", prop="clipPath") and has(a, cls="reg-l", prop="clipPath") and has(a, cls="d", prop="transform") and has(a, cls="tk") and has(a, cls="row-ghost", prop="clipPath"),
               f"{L} 結果（相手あり）が出た瞬間", "紙白の版（比べる相手）→ 青の版（いま録った音）が刷られ、差のバーが中央から伸び、数字が数える")
    gate.check(mid["gaps"] == exp["gaps"] and mid["words"] == exp["words"] and len(tk0) == 5 and all(t == "0" for t in tk0),
               f"{L} 結果（相手あり） 数えている途中", f"本当の文字は最初から最終の値 {exp['gaps']}、重ねた札は 0 から", f"{mid} {tk0}")
    await frames(pg, "amp_result_ref", [0, 200, 500, 1000, 1500], shots)
    await settle(pg)
    fin = await pg.evaluate(AMP_READ_JS)
    gate.check(fin["gaps"] == exp["gaps"] and fin["ghosts"] == 0 and fin["pressed"] == [str(i == exp["focus"]).lower() for i in range(5)],
               f"{L} 結果（相手あり） 終わった後", "数字・選択（いちばん違う帯）が正しく、重ねた物が残らない", str(fin))
    # 聴く録音のタブ（比べる相手／いま録った音）：下線がすべる
    await js_click(pg, "[data-act=src-ref]")
    a = await anims(pg); seen += a
    gate.check(any(x["kind"] == "CSSTransition" and "src-ind" in x["cls"] and x["props"] == ["transform"] for x in a), f"{L} 聴くタブ", "下線が transform ですべる")
    await pg.evaluate(THAW_JS); await settle(pg)
    # 録り直す（3回目：形が同じ音）→ 前の差から数え直し、言葉が変わった行は合図
    prev = await pg.evaluate(AMP_READ_JS)
    await pg.click("[data-act=rec-amp]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(700)
    await js_click(pg, "[data-act=stop]", "#app.result .band-row .tk")
    a = await anims(pg); seen += a
    exp2 = await pg.evaluate(AMP_EXPECT_JS, [0, 2])
    tk0 = await pg.evaluate("[...document.querySelectorAll('#app .band-row')].map(r => { const t = r.querySelector('.tk'); return t ? t.firstChild.textContent : null; })")
    changed = [i for i in range(5) if exp["words"][i] != exp2["words"][i]]
    olds = await pg.evaluate("[...document.querySelectorAll('#app .band-row')].map(r => { const o = r.querySelector(':scope > .vw-old'); return o ? o.textContent : null; })")
    gate.check(tk0 == prev["gaps"], f"{L} 録り直し 数字", f"前の差 {prev['gaps']} から数え始める", str(tk0))
    gate.check(len(changed) > 0 and all(olds[i] == exp["words"][i] for i in changed) and all(olds[i] is None for i in range(5) if i not in changed),
               f"{L} 録り直し 言葉", f"言葉が変わった行（{changed}）だけ、前の言葉が抜ける", str(olds))
    await frames(pg, "amp_rerecord", [0, 400, 900, 1500], shots)
    await settle(pg)
    fin = await pg.evaluate(AMP_READ_JS)
    gate.check(fin["gaps"] == exp2["gaps"] and fin["words"] == exp2["words"] and fin["ghosts"] == 0, f"{L} 録り直し 終わった後", "新しい値と言葉", str(fin))
    # 比べる相手を選ぶ画面：ページの出入り
    await js_click(pg, "[data-act=ref-pick]", "#app.pick .item")
    a = await anims(pg); seen += a
    gate.check(has(a, cls="page-title", prop="transform") and has(a, cls="item"), f"{L} 比べる相手を選ぶ", "見出しと項目が順に出る")
    await pg.evaluate(THAW_JS); await settle(pg)
    gate.check(not bad_props(seen), f"{L} property", "動かしているのは transform・opacity・clip-path だけ", ", ".join(bad_props(seen)[:5]))
    gate.check(not errors, f"{L} コンソール", "エラーなし", " | ".join(errors[:3]))
    await ctx.close()

    # 動きを減らす設定：位置・切り抜きの動きはなく、数字は最初から最終の値
    errs = []
    ctx, pg = await new_page(browser, w, h, errs, True, base)
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]")
    seen = []
    await js_click(pg, "[data-act=place-amp]"); seen += await anims(pg)
    await pg.evaluate(THAW_JS); await settle(pg)
    await pg.click("[data-act=rec-amp]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(500)
    await js_click(pg, "[data-act=stop]", "#app.result .band-row"); seen += await anims(pg)
    tks = await pg.locator(".tk").count()
    pressed = (await pg.evaluate(AMP_READ_JS))["pressed"]
    gate.check(tks == 0 and pressed.count("true") == 1, f"{L} 動きを減らす", "結果の数字は最初から最終の値、選択の印も最初から")
    await pg.evaluate(THAW_JS); await settle(pg)
    await pg.click("[data-act=ref-this]"); await pg.wait_for_selector("#f-name"); await pg.click("[data-act=save-do]")
    await pg.wait_for_selector("#app.idle [data-act=rec-amp]"); await settle(pg)
    await pg.click("[data-act=rec-amp]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(500)
    await js_click(pg, "[data-act=stop]", "#app.result .band-row .vw"); seen += await anims(pg)
    await pg.evaluate(THAW_JS); await settle(pg)
    await js_click(pg, "[data-act=src-ref]"); seen += await anims(pg)
    await pg.evaluate(THAW_JS)
    moved = [f"{x['cls'] or x['tag']}:{x['props']}" for x in seen if (set(x["props"]) - META) - {"opacity"}]
    long_ = [f"{x['cls'] or x['tag']}:{x['dur']}" for x in seen if isinstance(x["dur"], (int, float)) and x["dur"] > 150]
    gate.check(not moved, f"{L} 動きを減らす", "transform・clip-path の動きが走らない（タブの下線も）", ", ".join(moved[:5]))
    gate.check(not long_, f"{L} 動きを減らす", "opacity の動きは 150ms 以内", ", ".join(long_[:5]))
    gate.check(not errs, f"{L} 動きを減らす", "コンソールにエラーなし", " | ".join(errs[:3]))
    await ctx.close()


async def main():
    os.makedirs(SHOTS, exist_ok=True)
    for f in os.listdir(SHOTS):
        if f.startswith("motion_") and f.endswith(".png"): os.remove(os.path.join(SHOTS, f))
    port = free_port()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"], cwd=ROOT,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://localhost:{port}/"
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2): break
        except OSError: time.sleep(0.1)
    gate = Gate()
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            for w, h in VIEWPORTS:
                print(f"== {w}x{h}")
                for fn in (run_motion, run_reduced, run_amp_motion):
                    try:
                        await fn(gate, browser, base, w, h)
                    except Exception as e:
                        gate.fail(f"{w}x{h} {fn.__name__}", f"操作の途中で止まった: {type(e).__name__}: {str(e).splitlines()[0]}")
            await browser.close()
    finally:
        srv.terminate()
    print("MOTION GATE: PASS" if gate.bad == 0 else f"MOTION GATE: NG（{gate.bad}件）")
    sys.exit(0 if gate.bad == 0 else 1)


if __name__ == "__main__":
    asyncio.run(main())
