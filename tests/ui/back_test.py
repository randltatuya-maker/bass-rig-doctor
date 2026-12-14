"""結果の画面の帯の左の「戻る」ボタン（BACK GATE）。12/15 の追加（本人の依頼：録音した結果の画面に、最初の画面へ戻るボタン）。
index.html?mock=1 を開き、実際に操作して次を確かめる：
  録った結果（客席・アンプの前）の帯の左に、ボタンがある（44px 四方以上、読み上げ用の名前「最初の画面に戻る」）。
  まだ記録に残していない結果：1回目は注意が出て結果のまま。2回目で最初の画面へ戻り、録りかけは片づく（読み込み直しても結果は戻らない）。
  記録に残した結果：1回で最初の画面へ戻る。記録は一覧に残る。
  一覧から開いた記録：ボタンは「記録の一覧に戻る」で、一覧へ戻る。
  2回目は、帯だけ聴いている途中で押す（音を止める処理は setMode が受け持つ。鳴っている音の数は e2e の今までの確認が見ている）。
  結果の画面の文字の重なり・押す所の大きさ・明暗差（今までの CHECK_JS）が、ボタンを足しても通る（320・360・390 幅）。
最後に BACK GATE: PASS か NG を出す（NG は終了コード1）。
"""
import asyncio, os, socket, subprocess, sys, time
from playwright.async_api import async_playwright
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_test as U   # noqa: E402
import motion_test as MT   # noqa: E402

ROOT, SHOTS = U.ROOT, U.SHOTS
BTN_JS = r"""() => { const b = document.querySelector('#app .hd [data-act=hd-back]'); if (!b) return null; const r = b.getBoundingClientRect(), hd = document.querySelector('#app .hd').getBoundingClientRect();
  const kids = [...document.querySelector('#app .hd').children]; const br = document.querySelector('#app .hd .brand').getBoundingClientRect();
  return { w: r.width, h: r.height, left: r.left, first: kids[0] === b, label: b.getAttribute('aria-label'), beforeBrand: r.right <= br.left + 0.5, inHd: r.top >= hd.top - 0.5 && r.bottom <= hd.bottom + 0.5 }; }"""
STATE_JS = r"""() => ({ cls: document.getElementById('app').className, status: (document.querySelector('#app .status') || {}).textContent || '',
  done: document.querySelectorAll('#app .step.done').length, rows: document.querySelectorAll('#app .band-row').length })"""


async def open_place(pg, base, place):
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle .mic:has-text('見本')"); await MT.settle(pg)
    if await pg.get_attribute(f"[data-act=place-{place}]", "aria-pressed") != "true":
        await pg.click(f"[data-act=place-{place}]")
    await MT.settle(pg)


async def record_result(pg, place):
    if place == "seat":
        await pg.click("[data-act=rec-solo]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(1700)
        await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.idle [data-act=rec-band]"); await MT.settle(pg)
        await pg.click("[data-act=rec-band]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(3300)
    else:
        await pg.click("[data-act=rec-amp]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(1700)
    await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.result .band-row"); await MT.settle(pg)


async def run_place(gate, browser, base, w, h, place):
    L = f"{w}x{h} {place}"
    errors = []
    ctx, pg = await MT.new_page(browser, w, h, errors, False, base)
    rec = "rec-solo" if place == "seat" else "rec-amp"
    # まだ記録に残していない結果
    await open_place(pg, base, place); await record_result(pg, place)
    b = await pg.evaluate(BTN_JS)
    gate.check(bool(b) and b["first"] and b["beforeBrand"] and b["inHd"] and b["w"] >= 44 and b["h"] >= 44 and b["label"] == "最初の画面に戻る", L,
               "録った結果の帯の左に「最初の画面に戻る」ボタンがある（44px 四方以上）", str(b))
    chk = await pg.evaluate(U.CHECK_JS)
    gate.check(not chk.get("overlap"), L, "ボタンを足しても、結果の画面の文字が重ならない", " / ".join(chk.get("overlap", [])[:3]))
    if (w, h) == (390, 844): await pg.screenshot(path=os.path.join(SHOTS, f"back_{place}_{w}x{h}_1_result.png"))
    await pg.click("[data-act=hd-back]"); await MT.settle(pg)
    s = await pg.evaluate(STATE_JS)
    gate.check("result" in s["cls"] and "まだ記録に残していません" in s["status"] and s["rows"] > 0, L, "残していない結果：1回目は注意が出て、結果のまま", str(s))
    if (w, h) == (390, 844): await pg.screenshot(path=os.path.join(SHOTS, f"back_{place}_{w}x{h}_2_warn.png"))
    # 聴いている途中で2回目を押す
    await pg.click("[data-act=play-band]")
    await pg.wait_for_function("document.querySelector('#app [data-listen]').dataset.playing !== ''", timeout=8000)
    await pg.click("[data-act=hd-back]"); await pg.wait_for_selector(f"#app.idle [data-act={rec}]"); await MT.settle(pg)
    s = await pg.evaluate(STATE_JS)
    gate.check("idle" in s["cls"] and s["done"] == 0 and not await pg.locator("#app [data-act=hd-back]").count(), L, "帯だけ聴いている途中で押した2回目で、最初の画面へ戻る（録った物は残らず、手順は最初から）", str(s))
    await pg.reload(); await pg.wait_for_selector("#app.idle .mic:has-text('見本')"); await MT.settle(pg)
    s = await pg.evaluate(STATE_JS)
    gate.check("idle" in s["cls"] and s["done"] == 0 and "戻しました" not in s["status"], L, "読み込み直しても、捨てた結果は戻らない（録りかけは片づいている）", str(s))
    # 記録に残した結果は1回で戻る
    await open_place(pg, base, place); await record_result(pg, place)
    await pg.click("[data-act=save]"); await pg.wait_for_selector("[data-act=save-do]"); await pg.click("[data-act=save-do]")
    await pg.wait_for_selector("#app.result .band-row"); await MT.settle(pg)
    await pg.click("[data-act=hd-back]"); await pg.wait_for_selector(f"#app.idle [data-act={rec}]"); await MT.settle(pg)
    s = await pg.evaluate(STATE_JS)
    gate.check("idle" in s["cls"] and "まだ記録に残していません" not in s["status"], L, "記録に残した結果：1回で最初の画面へ戻る", str(s))
    # 一覧から開いた記録：一覧へ戻る
    await pg.click("[data-act=list]"); await pg.wait_for_selector("#app.list [data-act=open]"); await MT.settle(pg)
    n = await pg.locator("#app.list [data-act=open]").count()
    await pg.locator("#app.list [data-act=open]").first.click(); await pg.wait_for_selector("#app.result .band-row"); await MT.settle(pg)
    b = await pg.evaluate(BTN_JS)
    gate.check(n >= 1 and bool(b) and b["label"] == "記録の一覧に戻る", L, "残した記録は一覧にあり、開いた記録のボタンは「記録の一覧に戻る」", f"{n} {b}")
    await pg.click("[data-act=hd-back]"); await pg.wait_for_selector("#app.list [data-act=open]"); await MT.settle(pg)
    gate.check(await pg.locator("#app.list [data-act=open]").count() == n, L, "押すと、記録の一覧へ戻る")
    gate.check(not errors, L, "コンソールにエラーなし", " | ".join(errors[:3]))
    await ctx.close()


async def main():
    with socket.socket() as s0:
        s0.bind(("127.0.0.1", 0)); port = s0.getsockname()[1]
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
            for w, h in [(390, 844), (360, 740), (320, 568)]:
                for place in ("seat", "amp"):
                    print(f"== 戻るボタン {w}x{h} {place}")
                    try: await run_place(gate, browser, base, w, h, place)
                    except Exception as e: gate.fail(f"{w}x{h} {place}", f"操作の途中で止まった: {type(e).__name__}: {str(e).splitlines()[0]}")
            await browser.close()
    finally:
        srv.terminate()
    print("BACK GATE: PASS" if not gate.bad else f"BACK GATE: NG（{gate.bad}件）")
    sys.exit(1 if gate.bad else 0)


if __name__ == "__main__":
    asyncio.run(main())
