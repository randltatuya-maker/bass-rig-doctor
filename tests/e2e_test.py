"""通しの確認（本物の録音部品 × 本物の画面 × にせのマイク入力）と、オフラインの確認。
にせの入力 tests/e2e-input-48k.wav は、前半14秒がベース単体、後半16秒がバンド全体。
画面に出た判定を、同じ wav の同じ区間を analysis.js（node）にかけた結果と比べる。"""
import asyncio, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, wave
from playwright.async_api import async_playwright
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
WAV = os.path.join(ROOT, "tests", "e2e-input-48k.wav")
fails = []
AUD = "(() => { const P = AudioBufferSourceNode.prototype, st = P.start; window.__audio = { active: 0 }; P.start = function (...a) { if (this.context instanceof AudioContext) { window.__audio.active++; this.addEventListener('ended', () => { window.__audio.active--; }); } return st.apply(this, a); }; })();"     # いま鳴っている音の数を、試験から数えられるようにする
INIT = '(() => { const md = navigator.mediaDevices; if (!md) return; const g = md.getUserMedia.bind(md); md.getUserMedia = async (c) => { const s = await g(c); window.__testStream = s; return s; }; })();'
# 鳴らし始めた音（AudioContext の AudioBufferSourceNode）を数える。今ある window.__audio の数え方に足す
SRC_LOG = "(() => { const P = AudioBufferSourceNode.prototype; if (P.__logged) return; P.__logged = true; const st = P.start; P.start = function (...a) { if (this.context instanceof AudioContext && window.__audio.log) window.__audio.log.push(performance.now()); return st.apply(this, a); }; })()"
SCRUB_NOW = """(() => { const b = document.querySelector('[data-scrub-bar]'), l = document.querySelector('[data-listen]');
  return { now: b ? +b.getAttribute('aria-valuenow') : null, playing: l ? l.dataset.playing : null, active: window.__audio.active, loop: !!document.querySelector('[data-loop-line]') }; })()"""
def ok(m): print("  ok  ", m)
def ng(m): print("  NG  ", m); fails.append(m)

# 鳴らしている音量（AudioContext で作った GainNode）を、試験から読めるようにする
GAINS = "(() => { const P = BaseAudioContext.prototype, cg = P.createGain; window.__gains = []; P.createGain = function (...a) { const g = cg.apply(this, a); if (this instanceof AudioContext) window.__gains.push(g); return g; }; })();"

def expected_tone():
    """アンプの前の通し：1回目＝前半（ベース単体）の 1.5〜8.5 秒、2回目＝マイクを開き直してからの 17〜26 秒（バンドの区間）"""
    js = r'''
import fs from "node:fs"; import {analyzeTake, compareTone, TONE_WORD} from "./js/analysis.js";
const b=fs.readFileSync("tests/e2e-input-48k.wav"); const pcm=new Int16Array(b.buffer, b.byteOffset+44, (b.length-44)/2);
const f=Float32Array.from(pcm, v=>v/32767), sr=48000;
const t=compareTone(analyzeTake(f.subarray(sr*1.5, sr*8.5), sr), analyzeTake(f.subarray(sr*17, sr*26), sr));
console.log(JSON.stringify({words:t.bands.map(x=>TONE_WORD[x.verdict]), diffs:t.bands.map(x=>x.diffDb), level:t.levelDiffDb, focus:t.focus, names:t.bands.map(x=>x.name)}));'''
    out = subprocess.run(["node", "--input-type=module", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return json.loads(out)

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

def expected():
    js = r'''
import fs from "node:fs"; import {analyzeTake, compareTakes, VERDICT_KANJI, VERDICT_WORD} from "./js/analysis.js";
const b=fs.readFileSync("tests/e2e-input-48k.wav"); const pcm=new Int16Array(b.buffer, b.byteOffset+44, (b.length-44)/2);
const f=Float32Array.from(pcm, v=>v/32767), sr=48000;
const c=compareTakes(analyzeTake(f.subarray(sr*1.5, sr*8.5), sr), analyzeTake(f.subarray(sr*17, sr*26), sr));
console.log(JSON.stringify({kanji:c.bands.map(x=>VERDICT_KANJI[x.verdict]).join(""), words:c.bands.map(x=>VERDICT_WORD[x.verdict]), gaps:c.bands.map(x=>x.gapDb)}));'''
    out = subprocess.run(["node", "--input-type=module", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return json.loads(out)

async def main():
    exp = expected()
    print("node で計算した判定:", exp["kanji"], [round(g, 1) for g in exp["gaps"]])
    port = free_port()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://localhost:{port}/"
    await asyncio.sleep(0.8)
    try:
        async with async_playwright() as p:
            b = await p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={WAV}"])
            ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, permissions=["microphone"])
            await ctx.add_init_script(INIT)       # 開いたマイクを試験から見られるようにする
            await ctx.add_init_script(AUD)
            pg = await ctx.new_page(); errors = []
            pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
            pg.on("pageerror", lambda e: errors.append("uncaught: " + str(e)))
            print("== 通しの確認（本物の録音部品）")
            await pg.goto(base + "index.html")
            await pg.wait_for_selector("#app.idle [data-act=rec-solo]", timeout=15000)
            t0 = time.time()
            if await pg.locator("#app").get_by_text("見本の音").count(): ng("本物のマイク（にせの入力）のはずが、見本の音で動いている")
            else: ok("本物の録音部品で動いている（「見本の音」の表示なし）")
            # Chrome の標準の決まり（自動再生を許す起動オプションなし）：画面にふれる前は音の処理が止まっていてよいが、
            # そのことが画面に出ていて、ふれたら動き、録るボタンが1回で効くこと
            await pg.wait_for_function("document.querySelector('.live .mic') && document.querySelector('.live .mic').textContent.includes('内蔵')", timeout=8000)
            waiting = await pg.evaluate("!document.querySelector('[data-live-wait]').hidden")
            print("       ふれる前の音の処理:", "止まっている（案内が出ている）" if waiting else "動いている")
            await pg.screenshot(path=os.path.join(ROOT, "tests", "e2e_wait.png"))
            await pg.locator("h1.lead").tap()
            try:
                await pg.wait_for_function("document.querySelector('[data-live-wait]').hidden && document.querySelector('[data-live-path]') && document.querySelector('[data-live-path]').getAttribute('d').length > 100", timeout=5000)
                ok("画面にふれると案内が消え、いまの音の図が出る")
            except Exception:
                ng("画面にふれても、いまの音の図が出ない")
            await pg.wait_for_timeout(max(0, int((t0 + 1.5 - time.time()) * 1000)))
            await pg.click("[data-act=rec-solo]"); await pg.wait_for_selector("#app.rec")
            await pg.wait_for_timeout(3000); await pg.screenshot(path=os.path.join(ROOT, "tests", "e2e_rec.png"))
            await pg.wait_for_timeout(max(0, int((t0 + 8.5 - time.time()) * 1000)))
            await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.idle [data-act=rec-band]", timeout=15000)
            ok("単体を録って、置く前（1が済み）に戻った")
            await pg.wait_for_timeout(max(0, int((t0 + 17 - time.time()) * 1000)))
            await pg.click("[data-act=rec-band]"); await pg.wait_for_selector("#app.rec")
            await pg.wait_for_timeout(max(0, int((t0 + 26 - time.time()) * 1000)))
            await pg.click("[data-act=stop]"); await pg.wait_for_selector(".band-row", timeout=20000)
            await pg.wait_for_timeout(800)
            words = [s.strip() for s in await pg.locator(".band-row .vw").all_text_contents()]
            if words == exp["words"]: ok(f"結果B：画面の判定が node の計算と同じ（{exp['kanji']}）")
            else: ng(f"結果B：画面 {words} ≠ 計算 {exp['words']}")
            await pg.screenshot(path=os.path.join(ROOT, "tests", "e2e_resultB.png"))
            await pg.click("[data-act=view]"); await pg.wait_for_timeout(600)
            cards = "".join(s.strip() for s in await pg.locator(".card button > span").all_text_contents())
            if cards == exp["kanji"]: ok(f"結果A：札の漢字が同じ（{cards}）")
            else: ng(f"結果A：札 {cards} ≠ 計算 {exp['kanji']}")
            await pg.screenshot(path=os.path.join(ROOT, "tests", "e2e_resultA.png"))
            await pg.click("[data-act=play-band]"); await pg.wait_for_timeout(700)
            await pg.click("[data-act=play-band]"); await pg.wait_for_timeout(200)
            await pg.click("[data-act=play-all]"); await pg.wait_for_timeout(500); await pg.click("[data-act=play-all]")
            ok("帯だけ聴く・全体を聴くを押せた")
            await pg.click("[data-act=view]")
            # 「◯◯だけ聴く」を押した直後（音を作っている間）に別の帯を選んだら、新しい帯の音に切り替わり、前の帯の音は鳴らさない
            await pg.wait_for_timeout(1700)
            await pg.evaluate("window.__audio.log = []")
            await pg.evaluate(SRC_LOG)
            await pg.click(".band-row[data-i='4']")      # まだ音を作っていない帯（アタック）を選ぶ
            await pg.wait_for_timeout(300)
            # 押した直後（アタックの音を作っている間）に土台を選ぶ。間をあけないよう、ページの中で続けて押す
            await pg.evaluate("document.querySelector('[data-act=play-band]').click(); document.querySelector(\".band-row[data-i='0']\").click();")
            try: await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing === 'dodai'", timeout=15000)
            except Exception: pass
            await pg.wait_for_timeout(400)
            lab = (await pg.locator("[data-act=play-band]").text_content() or "").strip()
            sel = (await pg.locator(".band-row[aria-pressed=true] .nm b").text_content() or "").strip()
            st_ = await pg.evaluate("[document.querySelector('[data-listen]').dataset.playing, window.__audio.active, window.__audio.log.length]")
            if lab == "止める" and sel == "土台" and st_[0] == "dodai" and st_[1] == 1 and st_[2] == 1:
                ok("聴くの準備中に帯を変えると、新しい帯（土台）の音に切り替わり、前の帯（アタック）の音は鳴らない（鳴らした音は1つだけ）")
            else: ng(f"聴くの準備中に帯を変えたあとがおかしい（ボタン {lab!r}・選択 {sel}・鳴っている {st_}）")
            await pg.click("[data-act=play-band]")      # 止める
            await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing === ''", timeout=5000)
            await pg.wait_for_timeout(200)
            # 時間のバー：なぞって範囲を作る → 範囲より長く待っても鳴り続ける → 帯を変えても鳴り続け、表示が新しい帯 → やめる → 止める
            bb = await pg.locator("[data-scrub-bar]").bounding_box()
            y = bb["y"] + bb["height"] / 2
            await pg.mouse.move(bb["x"] + bb["width"] * 0.2, y); await pg.mouse.down()
            await pg.mouse.move(bb["x"] + bb["width"] * 0.45, y, steps=8); await pg.mouse.up()
            try:
                await pg.wait_for_selector("[data-loop-line]", timeout=3000)
                await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing === 'dodai'", timeout=15000)
            except Exception: pass
            line = (await pg.locator("[data-loop-line]").text_content() or "").strip() if await pg.locator("[data-loop-line]").count() else ""
            lo, hi = await pg.evaluate("(() => { const b = document.querySelector('[data-scrub-bar]'), d = +b.getAttribute('aria-valuemax'); return [d * 0.2, d * 0.45]; })()")
            if "をくり返し中" in line and await pg.locator("[data-act=loop-off]").count(): ok(f"バーをなぞると、範囲ができる（{line}）")
            else: ng(f"バーをなぞっても範囲ができない（{line!r}）")
            await pg.wait_for_timeout(int((hi - lo) * 1000) + 1200)       # 範囲より長く待つ
            st_ = await pg.evaluate(SCRUB_NOW)
            if st_["playing"] == "dodai" and st_["active"] == 1 and lo - 0.1 <= st_["now"] <= hi + 0.1:
                ok(f"範囲（{lo:.1f}〜{hi:.1f}秒）より長く待っても鳴り続け、位置は範囲の中（{st_['now']}秒・鳴っている音 {st_['active']}）")
            else: ng(f"範囲より長く待ったあとがおかしい（{st_}、範囲 {lo:.1f}〜{hi:.1f}）")
            await pg.click(".band-row[data-i='2']")
            try: await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing === 'dou'", timeout=15000)
            except Exception: pass
            await pg.wait_for_timeout(500)
            st_ = await pg.evaluate(SCRUB_NOW)
            lab = (await pg.locator("[data-act=play-band]").text_content() or "").strip()
            sel = (await pg.locator(".band-row[aria-pressed=true] .nm b").text_content() or "").strip()
            if st_["playing"] == "dou" and st_["active"] == 1 and lab == "止める" and sel == "胴" and lo - 0.1 <= st_["now"] <= hi + 0.1 and st_["loop"]:
                ok("くり返し中に帯を変えると、同じ範囲のまま新しい帯（胴）の音が鳴り、表示も胴（鳴っている音は1つ）")
            else: ng(f"くり返し中に帯を変えたあとがおかしい（{st_}・ボタン {lab!r}・選択 {sel}）")
            await pg.screenshot(path=os.path.join(ROOT, "tests", "e2e_loop.png"))
            await pg.click("[data-act=loop-off]")
            await pg.wait_for_timeout(700)
            st_ = await pg.evaluate(SCRUB_NOW)
            if not st_["loop"] and st_["playing"] == "dou" and st_["active"] == 1: ok("くり返しをやめると、範囲が消えて鳴り続ける")
            else: ng(f"くり返しをやめたあとがおかしい（{st_}）")
            await pg.click("[data-act=play-band]")
            await pg.wait_for_timeout(300)
            st_ = await pg.evaluate(SCRUB_NOW)
            if st_["playing"] == "" and st_["active"] == 0: ok("止めると、鳴っている音は0")
            else: ng(f"止めても音が残っている（{st_}）")
            # 保存していない結果を見ている間に、同じタブで持ち帰りのリンクを開いて戻っても、結果と録りかけが残る
            await pg.click("[data-act=share]"); await pg.wait_for_selector("[data-link]")
            link = await pg.get_attribute("[data-link]", "data-link")
            await pg.click("[data-act=back]"); await pg.wait_for_selector(".band-row")
            # 聴いている途中でリンクを開いたら、前の録音は止まる
            await pg.click("[data-act=play-all]"); await pg.wait_for_timeout(500)
            a1 = await pg.evaluate("window.__audio.active")
            await pg.evaluate("(h) => { location.hash = h; }", link[link.index("#"):])
            await pg.wait_for_selector(".no-audio", timeout=10000)
            await pg.wait_for_timeout(400)
            a2 = await pg.evaluate("window.__audio.active")
            if a1 == 1 and a2 == 0: ok("聴いている途中で持ち帰りのリンクを開くと、鳴っていた音は止まる")
            else: ng(f"リンクを開いても音が止まらない（開く前 {a1}、開いた後 {a2}）")
            lab = (await pg.locator("[data-act=new]").text_content() or "").strip()
            if lab == "録った結果に戻る": ok("保存していない結果があるときは、リンクの画面のボタンが「録った結果に戻る」になる")
            else: ng(f"リンクの画面のボタンが「{lab}」")
            await pg.click("[data-act=new]"); await pg.wait_for_selector("[data-act=play-band]", timeout=8000)
            await pg.wait_for_timeout(400)
            if await pg.evaluate("location.hash") == "": ok("リンクを閉じたら、アドレスからリンクが外れる")
            else: ng("リンクを閉じても、アドレスにリンクが残っている")
            await pg.evaluate("(h) => { location.hash = h; }", link[link.index("#"):])      # もう一度同じリンクを開ける
            await pg.wait_for_selector(".no-audio", timeout=10000)
            await pg.go_back()
            try:
                await pg.wait_for_selector("[data-act=play-band]", timeout=8000)
                st = (await pg.locator("#app .status").first.text_content()) if await pg.locator("#app .status").count() else ""
                wordsS = [x.strip() for x in await pg.locator(".band-row .vw").all_text_contents()]
                if wordsS == exp["words"] and "録った結果に戻りました" in (st or ""): ok("持ち帰りのリンクを開いて戻ると、保存していない結果に戻る")
                else: ng(f"リンクから戻ったあとの画面がおかしい（{wordsS} / {st!r}）")
            except Exception:
                ng("持ち帰りのリンクを開いて戻ると、保存していない結果が消える")
            # 結果の画面ではマイクを閉じている
            st_ = await pg.evaluate("window.__testStream ? window.__testStream.getAudioTracks()[0].readyState : 'none'")
            if st_ == "ended": ok("結果の画面ではマイクを閉じている")
            else: ng(f"結果の画面でマイクが開いたまま（{st_}）")
            # 保存する前に読み込み直しても、結果が戻る
            await pg.reload()
            await pg.wait_for_selector(".band-row", timeout=20000)
            words2 = [x.strip() for x in await pg.locator(".band-row .vw").all_text_contents()]
            st = (await pg.locator("#app .status").first.text_content()) if await pg.locator("#app .status").count() else ""
            if words2 == exp["words"] and "戻しました" in (st or ""): ok("保存する前に読み込み直しても、同じ結果が戻る")
            else: ng(f"読み込み直しで結果が戻らない（{words2} / {st!r}）")
            if await pg.locator("[data-act=play-band]").count(): ok("戻した結果でも、聴くボタンがある（録音も戻っている）")
            else: ng("戻した結果に聴くボタンがない")
            # 単体だけ録り直して読み込み直しても、バンドの録音が消えない
            await pg.locator("h1.lead").tap(); await pg.wait_for_timeout(300)
            await pg.click("[data-act=rec-solo]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(3500)
            await pg.click("[data-act=stop]"); await pg.wait_for_selector(".band-row", timeout=20000)
            await pg.wait_for_timeout(1800); await pg.reload()
            try:
                await pg.wait_for_selector(".band-row", timeout=20000)
                ok("単体だけ録り直して読み込み直しても、結果（単体とバンド）が戻る")
            except Exception:
                ng("単体だけ録り直して読み込み直すと、バンドの録音が消える")
            await pg.wait_for_timeout(1800)
            exp = dict(exp); exp["words"] = [x.strip() for x in await pg.locator(".band-row .vw").all_text_contents()]     # ここからは、録り直したあとの結果が基準
            await pg.locator("h1.lead").tap(); await pg.wait_for_timeout(300)
            # 結果から録り直して短すぎたとき：前の結果のまま、理由が出る
            await pg.click("[data-act=rec-band]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(600)
            await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.result", timeout=15000)
            st = (await pg.locator("#app .status").first.text_content()) if await pg.locator("#app .status").count() else ""
            words3 = [x.strip() for x in await pg.locator(".band-row .vw").all_text_contents()]
            if "短かった" in (st or "") and words3 == exp["words"]: ok("録り直しが短すぎたときは、前の結果のまま理由が出る")
            else: ng(f"録り直しが短すぎたときの動きがおかしい（{st!r} / {words3}）")
            # 記録に残す（メモ before）→ バンドを録り直す → 新しい記録として扱われ、前の記録は残る
            await pg.click("[data-act=save]"); await pg.fill("#f-memo", "before"); await pg.click("[data-act=save-do]"); await pg.wait_for_selector("#app.result")
            await pg.click("[data-act=rec-band]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(4500)
            await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.result", timeout=20000)
            label = (await pg.locator("[data-act=save]").text_content() or "").strip()
            if label == "記録に残す": ok("録り直した結果は、まだ残していない新しい結果として出る")
            else: ng(f"録り直した結果の保存ボタンが「{label}」")
            await pg.wait_for_timeout(600); await pg.reload()
            try:
                await pg.wait_for_selector(".band-row", timeout=20000)
                ok("記録に残したあとで録り直しても、読み込み直しで結果が戻る")
            except Exception:
                ng("記録に残したあとで録り直すと、読み込み直しで消える")
            await pg.locator("h1.lead").tap()        # ふれてから戻る（ふれる前の戻るは、ブラウザーがアプリの外へ出すことがある）
            await pg.wait_for_timeout(300)
            await pg.click("[data-act=save]")
            memo = await pg.input_value("#f-memo")
            await pg.fill("#f-memo", "after"); await pg.click("[data-act=save-do]"); await pg.wait_for_selector("#app.result")
            await pg.click(".status-row [data-act=list]"); await pg.wait_for_selector(".item")
            texts = " / ".join(await pg.locator(".item .item-main").all_text_contents())
            if await pg.locator(".item").count() == 2 and "before" in texts and "after" in texts and memo == "": ok("前の記録（before）と新しい記録（after）の2件が残る")
            else: ng(f"記録が上書きされた、またはメモが引き継がれた（{texts!r} / memo={memo!r}）")
            # 戻る：一覧 → 結果 → （残してあるので注意なし）最初へ。アプリの外へは出ない
            await pg.go_back(); await pg.wait_for_timeout(400)
            if not await pg.locator("#app.result").count(): ng("一覧で戻るを押しても結果に戻らない")
            await pg.go_back(); await pg.wait_for_timeout(600)
            if await pg.locator("#app.idle [data-act=rec-solo]").count() and "index.html" in pg.url: ok("戻るで、一覧 → 結果 → 最初の画面と戻る（アプリの中）")
            else: ng(f"戻るの動きがおかしい（{pg.url}）")
            await pg.wait_for_timeout(500); await pg.reload()
            await pg.wait_for_selector("#app.idle [data-act=rec-solo]", timeout=15000)
            ok("記録に残して閉じたあとは、読み込み直すと最初の画面から始まる")
            # 単体だけ録って読み込み直す → 単体が残っている
            await pg.click("[data-act=rec-solo]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(3000)
            await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.idle [data-act=rec-band]", timeout=15000)
            await pg.wait_for_timeout(500); await pg.reload()
            try:
                await pg.wait_for_selector("#app.idle [data-act=rec-band]", timeout=15000)
                ok("単体だけ録って読み込み直しても、単体が残っている")
            except Exception:
                ng("単体だけ録って読み込み直すと、単体が消える")
            # 短すぎる録音は使わない
            await pg.click("[data-act=rec-band]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(700)
            await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.idle", timeout=15000)
            note = (await pg.locator("#app .note").first.text_content()) if await pg.locator("#app .note").count() else ""
            if "短かった" in (note or "") and not await pg.locator(".band-row").count(): ok("短すぎる録音は使わず、録り直しを促す")
            else: ng(f"短すぎる録音で判定が出た、または説明がない（{note!r}）")
            await pg.screenshot(path=os.path.join(ROOT, "tests", "e2e_short.png"))
            if errors: ng("コンソールにエラー: " + " | ".join(errors[:5]))
            else: ok("コンソールにエラーなし")
            await ctx.close()

            print("== オフラインの確認")
            ctx = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, permissions=["microphone"])
            pg = await ctx.new_page(); errors = []
            pg.on("pageerror", lambda e: errors.append("uncaught: " + str(e)))
            await pg.goto(base + "index.html")
            await pg.wait_for_selector("#app.idle [data-act=rec-solo]", timeout=15000)
            ready = await pg.evaluate("""async () => { if (!('serviceWorker' in navigator)) return 'none'; const r = await Promise.race([navigator.serviceWorker.ready, new Promise(r => setTimeout(() => r(null), 10000))]); return r && r.active ? 'active' : 'no'; }""")
            if ready != "active": ng(f"オフライン用の仕組みが動いていない（{ready}）")
            else: ok("アプリのファイルを端末に取っておく仕組みが動いた")
            await pg.wait_for_timeout(1500)
            await ctx.set_offline(True)
            await pg.reload()
            try:
                await pg.wait_for_selector("#app.idle [data-act=rec-solo]", timeout=15000)
                fonts = await pg.evaluate("document.fonts.ready.then(() => [...document.fonts].filter(f => f.status === 'loaded').length)")
                ok(f"通信を切って読み込み直しても開いた（読めた書体 {fonts}）")
                if fonts < 2: ng("オフラインで書体が読めていない")
            except Exception as e:
                ng("通信を切ると開かない: " + str(e)[:200])
            await pg.click("[data-act=rec-solo]")
            try:
                await pg.wait_for_selector("#app.rec", timeout=8000); ok("オフラインのまま録音を始められた")
                await pg.wait_for_timeout(2800)
                tm = (await pg.locator("[data-time]").text_content() or "").strip()
                # ほかの所にふれず、最初の操作が録るボタンでも、音が届いて秒数が進むこと（Chrome の標準の決まりで）
                if tm in ("0:02", "0:03"): ok(f"最初の操作が録るボタンでも、録音が進む（{tm}）")
                else: ng(f"録るボタンを押しても秒数が進まない（{tm}）")
                await pg.click("[data-act=stop]")
            except Exception as e:
                ng("オフラインで録音を始められない: " + str(e)[:200])
            if errors: ng("オフラインでエラー: " + " | ".join(errors[:5]))
            await ctx.close(); await b.close()

            print("== 無音の録音")
            sil = os.path.join(tempfile.mkdtemp(prefix="brd-"), "silent.wav")
            with wave.open(sil, "wb") as wv:
                import random
                rnd = random.Random(3)      # 内蔵マイクの雑音のような、小さな雑音だけ（約 -70dBFS）。まったくの 0 ではない
                wv.setnchannels(1); wv.setsampwidth(2); wv.setframerate(48000)
                wv.writeframes(b"".join(struct.pack("<h", int(rnd.gauss(0, 10))) for _ in range(48000 * 10)))
            b = await p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={sil}"])
            ctx = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, permissions=["microphone"])
            await ctx.add_init_script(INIT)       # マイクが途中で止まる場面を作るため
            pg = await ctx.new_page(); errors = []
            pg.on("pageerror", lambda e: errors.append("uncaught: " + str(e)))
            await pg.goto(base + "index.html")
            await pg.wait_for_selector("#app.idle [data-act=rec-solo]", timeout=15000)
            await pg.click("[data-act=rec-solo]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(1500)
            await pg.evaluate("window.__testStream.getAudioTracks()[0].dispatchEvent(new Event('ended'))")
            try:
                await pg.wait_for_selector("#app.idle", timeout=8000)
                note = (await pg.locator("#app .note").first.text_content()) if await pg.locator("#app .note").count() else ""
                if "マイクが止まりました" in (note or ""): ok("録音中にマイクが止まると、録音をやめて知らせる")
                else: ng(f"マイクが止まったのに説明がない（{note!r}）")
                await pg.wait_for_function("document.querySelector('.live .mic') && document.querySelector('.live .mic').textContent.includes('内蔵')", timeout=8000)
                ok("そのあと、マイクを開き直している")
            except Exception as e:
                ng("録音中にマイクが止まっても、録音中の画面のまま: " + str(e)[:120])
            await pg.click("[data-act=rec-solo]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(4000)
            await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.idle", timeout=15000)
            note = (await pg.locator("#app .note").first.text_content()) if await pg.locator("#app .note").count() else ""
            if "音が入っていませんでした" in (note or "") and await pg.locator("[data-act=rec-solo]").count() and not await pg.locator("[data-act=rec-band]").count() and not await pg.locator("[data-act=use-held]").count():
                ok("演奏が入っていない録音（小さな雑音だけ）は使わず、「音が入っていませんでした」と出る")
            else: ng(f"無音の録音が受け取られた、または説明がない（{note!r}）")
            await pg.screenshot(path=os.path.join(ROOT, "tests", "e2e_silent.png"))
            if errors: ng("無音の確認でエラー: " + " | ".join(errors[:5]))
            await ctx.close(); await b.close()

            print("== とても小さい音（境目より小さいが、演奏は入っている）")
            qw = os.path.join(os.path.dirname(sil), "quiet.wav")
            with wave.open(WAV, "rb") as src:
                raw = src.readframes(src.getnframes())
            vals = struct.unpack("<%dh" % (len(raw) // 2), raw)
            with wave.open(qw, "wb") as wv:      # 通しの確認と同じ音を、約 33dB 小さくしたもの
                wv.setnchannels(1); wv.setsampwidth(2); wv.setframerate(48000)
                wv.writeframes(struct.pack("<%dh" % len(vals), *[int(round(v * 0.0224)) for v in vals]))
            b = await p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={qw}"])
            ctx = await b.new_context(viewport={"width": 360, "height": 740}, is_mobile=True, has_touch=True, permissions=["microphone"])
            pg = await ctx.new_page(); errors = []
            pg.on("pageerror", lambda e: errors.append("uncaught: " + str(e)))
            await pg.goto(base + "index.html")
            await pg.wait_for_selector("#app.idle [data-act=rec-solo]", timeout=15000)
            await pg.click("[data-act=rec-solo]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(4500)
            await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.idle", timeout=15000)
            await pg.wait_for_timeout(700)
            note = (await pg.locator("#app .note").first.text_content()) if await pg.locator("#app .note").count() else ""
            if "分かりませんでした" in (note or "") and await pg.locator("[data-act=use-held]").count() == 1 and not await pg.locator("[data-act=rec-band]").count():
                ok("とても小さい音は、そのままでは使わず、理由と「このまま使う」が出る")
            else: ng(f"とても小さい音のときの画面がおかしい（{note!r}）")
            await pg.screenshot(path=os.path.join(ROOT, "tests", "e2e_quiet.png"))
            over = await pg.evaluate("document.documentElement.scrollHeight > innerHeight + 1 || document.documentElement.scrollWidth > innerWidth + 1")
            if over: ng("「このまま使う」が出たとき、画面からはみ出す")
            await pg.click("[data-act=use-held]"); await pg.wait_for_selector("#app.idle [data-act=rec-band]", timeout=8000)
            await pg.click("[data-act=rec-band]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(5500)
            await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.idle [data-act=use-held]", timeout=15000)
            await pg.click("[data-act=use-held]"); await pg.wait_for_selector(".band-row", timeout=15000)
            await pg.wait_for_timeout(1800)
            notes = await pg.eval_on_selector_all(".note[data-note]", "els => els.map(e => e.dataset.note)")
            lead = (await pg.locator("h1.lead").text_content() or "").strip()
            if notes[:2] == ["solo_quiet", "band_quiet"] and "判定は不確か" in lead: ok("このまま使った結果は、見出しで言い切らず、「判定は不確か」の注意が付く")
            else: ng(f"このまま使った結果の表示がおかしい（{notes} / {lead!r}）")
            await pg.reload()
            try:
                await pg.wait_for_selector(".band-row", timeout=20000)
                notes2 = await pg.eval_on_selector_all(".note[data-note]", "els => els.map(e => e.dataset.note)")
                if notes2[:2] == ["solo_quiet", "band_quiet"]: ok("このまま使った録音は、読み込み直しても残り、注意も付いたまま")
                else: ng(f"読み込み直したあとの注意がおかしい（{notes2}）")
            except Exception:
                ng("このまま使った録音が、読み込み直しで消える")
            await pg.screenshot(path=os.path.join(ROOT, "tests", "e2e_quiet_result.png"))
            if errors: ng("小さい音の確認でエラー: " + " | ".join(errors[:5]))
            await ctx.close(); await b.close()

            # 12/22：Android の実機で、アンプの音量を下げても割れの印が出た報告への直し。
            # 天井の手前（ピーク 0.99）まで持ち上がった音では印も「大きすぎる」も出ず、天井で頭打ちの音では出ることを、本物の録音部品で確かめる
            with wave.open(WAV, "rb") as src:
                raw = src.readframes(src.getnframes())
            vals = struct.unpack("<%dh" % (len(raw) // 2), raw)[:48000 * 14]     # ベース単体の区間だけ
            vpk = max(abs(v) for v in vals)
            for case, gain in (("hot", 0.99 * 32767 / vpk), ("clip", 2.2 * 32767 / vpk)):
                print(f"== 割れの見方（{'天井の手前まで大きい音' if case == 'hot' else '天井で頭打ちの音'}・アンプの前）")
                cw = os.path.join(os.path.dirname(sil), f"{case}.wav")
                with wave.open(cw, "wb") as wv:
                    wv.setnchannels(1); wv.setsampwidth(2); wv.setframerate(48000)
                    wv.writeframes(struct.pack("<%dh" % len(vals), *[max(-32767, min(32767, int(round(v * gain)))) for v in vals]))
                b = await p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={cw}"])
                ctx = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, permissions=["microphone"])
                pg = await ctx.new_page(); errors = []
                pg.on("pageerror", lambda e: errors.append("uncaught: " + str(e)))
                await pg.goto(base + "index.html")
                await pg.wait_for_selector("#app.idle [data-act=place-amp]", timeout=15000)
                await pg.click("[data-act=place-amp]"); await pg.wait_for_selector("#app.idle [data-act=rec-amp]", timeout=8000)
                await pg.wait_for_timeout(800)
                await pg.click("[data-act=rec-amp]"); await pg.wait_for_selector("#app.rec")
                seen_clip, words = False, set()
                for _ in range(45):
                    st_ = await pg.evaluate("[document.getElementById('app').classList.contains('clipping'), (document.querySelector('#app.rec [data-meter-word]') || {}).textContent || '']")
                    seen_clip = seen_clip or st_[0]; words.add(st_[1])
                    await pg.wait_for_timeout(100)
                if case == "clip": await pg.screenshot(path=os.path.join(ROOT, "tests", "e2e_clip_rec.png"))
                await pg.click("[data-act=stop]")
                try:
                    await pg.wait_for_selector("#app.result", timeout=15000); await pg.wait_for_timeout(1200)
                    notes = await pg.eval_on_selector_all(".note[data-note]", "els => els.map(e => e.dataset.note)")
                except Exception as e:
                    notes = None; ng(f"[{case}] 結果の画面が出ない: " + str(e)[:120])
                # 録った音をファイルにする（12/22）：出てきた WAV が、いま録った音そのもの（16bit・モノラル・音の処理と同じ標本化の速さ、割れの数え方も同じ）
                async def export_check(label):
                    try:
                        async with pg.expect_download(timeout=10000) as dli:
                            await pg.click("[data-act=export]")
                        dl = await dli.value
                        fn, fp = dl.suggested_filename, await dl.path()
                        with wave.open(str(fp), "rb") as wr:
                            ch, sw, fr, nfr = wr.getnchannels(), wr.getsampwidth(), wr.getframerate(), wr.getnframes()
                            smp = struct.unpack("<%dh" % nfr, wr.readframes(nfr))
                        rail = sum(1 for x in smp if abs(x) >= 32735) / max(1, nfr)     # |x| >= 0.999（analysis.js の CLIP_LEVEL）
                        st = (await pg.locator(".status").first.text_content()) if await pg.locator(".status").count() else ""
                        good = fn.startswith("amp_") and fn.endswith(".wav") and (ch, sw) == (1, 2) and fr in (44100, 48000) and 2.5 <= nfr / fr <= 5.5 and fn in (st or "")
                        good = good and ((rail > 0.001) if case == "clip" else (rail == 0))
                        if good: ok(f"[{case}{label}] 録った音をファイルにできる（{fn}・{fr}Hz・{nfr / fr:.2f}秒・天井 {rail * 100:.2f}%）")
                        else: ng(f"[{case}{label}] ファイルがおかしい（{fn} {ch}ch {sw * 8}bit {fr}Hz {nfr / fr:.2f}秒 天井 {rail:.4f} 知らせ={st!r}）")
                        return nfr
                    except Exception as e:
                        ng(f"[{case}{label}] 録った音をファイルにできない: " + str(e)[:160]); return None
                n_live = await export_check("・録った結果") if notes is not None else None
                if case == "clip" and n_live:
                    # 記録に残して、一覧から開いても同じ長さのファイルになり、割れの注意も付いたまま
                    await pg.click("[data-act=save]"); await pg.wait_for_selector("[data-act=save-do]", timeout=8000)
                    await pg.click("[data-act=save-do]"); await pg.wait_for_selector("#app.result [data-act=list]", timeout=8000)
                    await pg.click("#app.result [data-act=list]"); await pg.wait_for_selector("[data-act=open]", timeout=8000)
                    await pg.click("[data-act=open]"); await pg.wait_for_selector("#app.result [data-act=export]", timeout=8000); await pg.wait_for_timeout(800)
                    notes_l = await pg.eval_on_selector_all(".note[data-note]", "els => els.map(e => e.dataset.note)")
                    n_list = await export_check("・記録から開いた結果")
                    if n_list == n_live and "cur_clipped" in notes_l: ok(f"記録から開いても、同じ長さのファイルになり、割れの注意も付いたまま（{notes_l}）")
                    else: ng(f"記録から開いたときのファイルか注意がおかしい（{n_list} / {n_live}、{notes_l}）")
                if case == "hot":
                    if not seen_clip and "大きすぎる" not in words: ok(f"天井の手前（ピーク 0.99）の音では、割れの印も「大きすぎる」も出ない（{sorted(w for w in words if w)}）")
                    else: ng(f"天井の手前の音で、割れの印か「大きすぎる」が出た（印={seen_clip}, 言葉={sorted(words)}）")
                    if notes is not None and "cur_clipped" not in notes: ok(f"天井の手前の音は、結果に「割れていました」が付かない（{notes}）")
                    elif notes is not None: ng(f"天井の手前の音に「割れていました」が付いた（{notes}）")
                else:
                    if seen_clip and "大きすぎる" in words: ok("天井で頭打ちの音では、録音中に割れの印と「大きすぎる」が出る")
                    else: ng(f"天井で頭打ちの音なのに、割れの印が出ない（印={seen_clip}, 言葉={sorted(words)}）")
                    if notes is not None and "cur_clipped" in notes: ok(f"天井で頭打ちの音は、結果に「割れていました」が付く（{notes}）")
                    elif notes is not None: ng(f"天井で頭打ちの音に「割れていました」が付かない（{notes}）")
                if errors: ng(f"[{case}] エラー: " + " | ".join(errors[:5]))
                await ctx.close(); await b.close()

            print("== 120秒の録音（録りかけに直接入れて、読み込み直す）")
            b = await p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={WAV}"])
            ctx = await b.new_context(viewport={"width": 360, "height": 740}, is_mobile=True, has_touch=True, permissions=["microphone"])
            await ctx.add_init_script(AUD)
            pg = await ctx.new_page(); errors = []
            pg.on("pageerror", lambda e: errors.append("uncaught: " + str(e)))
            await pg.goto(base + "index.html")
            await pg.wait_for_selector("#app.idle [data-act=rec-solo]", timeout=15000)
            # 通しの確認と同じ音の、単体の区間とバンドの区間を、それぞれ 120 秒まで繰り返して並べる
            await pg.evaluate("""async () => {
              const st = await import('./js/store.js');
              const buf = await (await fetch('tests/e2e-input-48k.wav')).arrayBuffer();
              const i16 = new Int16Array(buf, 44, (buf.byteLength - 44) >> 1), sr = 48000;
              const tile = (a, b) => { const seg = i16.subarray(a * sr, b * sr), out = new Float32Array(120 * sr);
                for (let i = 0; i < out.length; i++) out[i] = seg[i % seg.length] / 32767; return out; };
              await st.saveTakePcm('pending', 'solo', sr, tile(1.5, 8.5));
              await new Promise(r => setTimeout(r, 20));
              await st.saveTakePcm('pending', 'band', sr, tile(17, 26));
            }""")
            t_reload = time.time()
            await pg.reload()
            await pg.wait_for_selector(".band-row", timeout=60000)
            t_result = time.time() - t_reload
            await pg.wait_for_timeout(1500)
            info = await pg.evaluate("""(() => { const b = document.querySelector('[data-scrub-bar]');
              return { max: b && +b.getAttribute('aria-valuemax'), times: [...document.querySelectorAll('.scrub-t')].map(t => t.textContent.trim()),
                env: performance.getEntriesByName('brd-scrub-env').map(e => +e.duration.toFixed(1)) }; })()""")
            # タブを変えて単体の120秒も描く（押してから次のコマが描かれるまで）
            lag = await pg.evaluate("""async () => { const t0 = performance.now(); document.querySelector('[data-act=src-solo]').click();
              await new Promise(r => requestAnimationFrame(() => r())); return +(performance.now() - t0).toFixed(1); }""")
            env2 = await pg.evaluate("performance.getEntriesByName('brd-scrub-env').map(e => +e.duration.toFixed(1))")
            print(f"       読み込み直してから結果まで {t_result:.1f}秒（録りかけの読み込みと計算を含む）／棒の計算 {env2} ms／単体のタブに変えて描くまで {lag} ms")
            if info["max"] and abs(info["max"] - 120) < 0.5 and info["times"] == ["0:00", "2:00"]: ok("120秒の録音で、バーが 0:00〜2:00 で出る")
            else: ng(f"120秒の録音のバーがおかしい（{info}）")
            if len(env2) >= 2 and max(env2) <= 200: ok(f"棒の計算は1回 200ms 以内（{env2} ms）")
            else: ng(f"棒の計算が重い、または2回計算されていない（{env2}）")
            if lag <= 400: ok(f"タブを変えてバーを描き替えるまで {lag}ms（固まらない）")
            else: ng(f"タブを変えてからバーが出るまで {lag}ms かかる")
            # 2分の録音でも、なぞると範囲ができて鳴る
            await pg.locator("h1.lead").tap(); await pg.wait_for_timeout(200)
            bb = await pg.locator("[data-scrub-bar]").bounding_box(); y = bb["y"] + bb["height"] / 2
            await pg.mouse.move(bb["x"] + bb["width"] * 0.5, y); await pg.mouse.down()
            await pg.mouse.move(bb["x"] + bb["width"] * 0.56, y, steps=6); await pg.mouse.up()
            try:
                await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing !== ''", timeout=20000)
                await pg.wait_for_timeout(400)
                st_ = await pg.evaluate(SCRUB_NOW)
                if st_["loop"] and 59.5 <= st_["now"] <= 67.5 and st_["active"] == 1: ok(f"120秒の録音でも、なぞった範囲（約1:00〜）から鳴る（{st_['now']}秒）")
                else: ng(f"120秒の録音でなぞったあとがおかしい（{st_}）")
            except Exception as e:
                ng("120秒の録音で、なぞっても鳴らない: " + str(e)[:120])
            await pg.click("[data-act=play-band]"); await pg.wait_for_timeout(200)
            await pg.screenshot(path=os.path.join(ROOT, "tests", "e2e_120s.png"))
            if errors: ng("120秒の確認でエラー: " + " | ".join(errors[:5]))
            await pg.evaluate("import('./js/store.js').then(st => Promise.all([st.deleteTakePcm('pending', 'solo'), st.deleteTakePcm('pending', 'band')]))")
            await ctx.close(); await b.close()
            print("== アンプの前で確かめる（本物の録音部品）")
            et = expected_tone()
            print("       node で計算した差:", et["words"], [round(d, 1) for d in et["diffs"]], "全体の音量の差", round(et["level"], 1))
            b = await p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={WAV}"])
            ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, permissions=["microphone"])
            await ctx.add_init_script(AUD); await ctx.add_init_script(GAINS)
            pg = await ctx.new_page(); errors = []
            pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
            pg.on("pageerror", lambda e: errors.append("uncaught: " + str(e)))
            await pg.goto(base + "index.html")
            await pg.wait_for_selector("#app.idle [data-act=rec-solo]", timeout=15000)
            await pg.wait_for_function("document.querySelector('.live .mic') && document.querySelector('.live .mic').textContent.includes('内蔵')", timeout=8000)
            t0 = time.time()       # マイクを開いた（にせの入力が頭から流れ始めた）時刻
            await pg.locator("h1.lead").tap()
            await pg.click("[data-act=place-amp]"); await pg.wait_for_selector("#app.idle [data-act=rec-amp]")
            if (await pg.text_content("#app .brand")).strip() == "アンプ前チェック": ok("アンプの前に切り替えた（マイクは開いたまま）")
            else: ng("アンプの前に切り替えられない")
            await pg.fill("#amp-name", "スタジオのアンプ")
            await pg.wait_for_timeout(max(0, int((t0 + 1.5 - time.time()) * 1000)))
            await pg.click("[data-act=rec-amp]"); await pg.wait_for_selector("#app.rec")
            await pg.wait_for_timeout(max(0, int((t0 + 8.5 - time.time()) * 1000)))
            await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.result .band-row", timeout=15000)
            await pg.wait_for_timeout(800)
            lead = (await pg.text_content("h1.lead") or "").strip()
            if lead == "録った音の形。" and not await pg.locator(".band-row .vw").count(): ok("1回目：比べる相手なしの結果（形だけ、判定の言葉なし）")
            else: ng(f"1回目の結果がおかしい（{lead!r}）")
            # この音を、比べる相手にする → 記録に残す画面 → 置く前（マイクを開き直す）
            await pg.click("[data-act=ref-this]"); await pg.wait_for_selector("#f-name")
            await pg.click("[data-act=save-do]"); await pg.wait_for_selector("#app.idle [data-act=rec-amp]", timeout=10000)
            await pg.wait_for_function("document.querySelector('.live .mic') && document.querySelector('.live .mic').textContent.includes('内蔵')", timeout=8000)
            t1 = time.time()       # マイクを開き直すと、にせの入力は頭からもう一度流れる
            ref_row = (await pg.text_content("[data-ref-row]") or "").replace("\n", " ")
            if "スタジオのアンプ" in ref_row: ok("比べる相手にして、置く前の画面に戻った（比べる相手の行に名前）")
            else: ng(f"比べる相手の行がおかしい（{ref_row!r}）")
            # 2回目：にせの入力の別の区間（17〜26 秒＝ほかの楽器が入った区間）を録る
            await pg.wait_for_timeout(max(0, int((t1 + 17 - time.time()) * 1000)))
            await pg.click("[data-act=rec-amp]"); await pg.wait_for_selector("#app.rec")
            await pg.wait_for_timeout(max(0, int((t1 + 26 - time.time()) * 1000)))
            await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.result .band-row .vw", timeout=20000)
            await pg.wait_for_timeout(1800)
            words = [x.strip() for x in await pg.locator(".band-row .vw").all_text_contents()]
            lead = (await pg.text_content("h1.lead") or "").replace("\n", "").strip()
            want = f"{et['names'][et['focus']]}が、{words[et['focus']] if et['focus'] is not None else ''}。"
            if words == et["words"]: ok(f"2回目：画面の帯の判定が node の compareTone と同じ（{words}）")
            else: ng(f"2回目：画面 {words} ≠ 計算 {et['words']}")
            if et["focus"] is not None and lead == want: ok(f"見出しがいちばん違う帯（{lead}）")
            else: ng(f"見出しがおかしい（{lead!r}）")
            await pg.screenshot(path=os.path.join(ROOT, "tests", "e2e_amp_result.png"))
            # 聴き比べ：いま録った音 → 比べる相手。2つの音量をそろえて鳴らす（大きい方を全体の音量の差だけ下げる）
            ui_gain = lambda: pg.evaluate("+document.querySelector('[data-listen]').dataset.gainDb")
            last_gain = "window.__gains[window.__gains.length - 1].gain.value"
            await pg.click("[data-act=play-all]"); await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing === 'all'", timeout=8000)
            await pg.wait_for_timeout(300)
            g_cur, u_cur, a_cur = await pg.evaluate(last_gain), await ui_gain(), await pg.evaluate("window.__audio.active")
            await pg.click("[data-act=src-ref]")
            await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing === ''", timeout=5000)
            await pg.wait_for_timeout(250)       # 止めた音の ended が届くまで
            a_stop = await pg.evaluate("window.__audio.active")
            await pg.click("[data-act=play-all]"); await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing === 'all'", timeout=8000)
            await pg.wait_for_timeout(300)
            g_ref, u_ref, a_ref, kind = await pg.evaluate(last_gain), await ui_gain(), await pg.evaluate("window.__audio.active"), await pg.evaluate("document.querySelector('[data-listen]').dataset.kind")
            import math
            ratio_db = 20 * math.log10(g_cur / g_ref)
            if a_cur == 1 and a_stop == 0 and a_ref == 1 and kind == "ref" and abs(ratio_db - (u_cur - u_ref)) < 0.05 and abs(-ratio_db - et["level"]) < 1.0:
                ok(f"タブを切り替えて聴き比べられ、2つの音量をそろえて鳴らす（いま録った音 {20*math.log10(g_cur):.1f}dB／比べる相手 {20*math.log10(g_ref):.1f}dB、差 {ratio_db:.1f}dB ≒ −全体の音量の差 {et['level']:.1f}dB）")
            else: ng(f"聴き比べの音量がおかしい（cur {g_cur} {u_cur} / ref {g_ref} {u_ref} / 鳴っている {a_cur},{a_stop},{a_ref} / {kind}）")
            await pg.click("[data-act=play-all]"); await pg.wait_for_timeout(200)
            # 帯だけ聴く：2つの録音で補う量をそろえ、そのうえで同じく音量の差をそろえる
            await pg.click("[data-act=play-band]"); await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing !== '' && document.querySelector('[data-listen]').dataset.playing !== 'all'", timeout=15000)
            await pg.wait_for_timeout(200); gb_ref = await pg.evaluate(last_gain); u_ref2 = await ui_gain()
            await pg.click("[data-act=src-cur]"); await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing === ''", timeout=5000)
            await pg.click("[data-act=play-band]"); await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing !== '' && document.querySelector('[data-listen]').dataset.playing !== 'all'", timeout=15000)
            await pg.wait_for_timeout(200); gb_cur = await pg.evaluate(last_gain); u_cur2 = await ui_gain()
            rb = 20 * math.log10(gb_cur / gb_ref)
            if abs(rb - (u_cur2 - u_ref2)) < 0.05 and abs(rb + et["level"]) < 1.0 and await pg.evaluate("window.__audio.active") == 1: ok(f"帯だけ聴くときも、補う量は2つで同じで、差は全体の音量の差だけ（{rb:.2f}dB）")
            else: ng(f"帯だけ聴くときの音量がおかしい（{gb_ref} {u_ref2} / {gb_cur} {u_cur2}）")
            # 小さい方（比べる相手）は上げ、大きい方は足りない分だけ下げる。画面の差と実際の GainNode の差の一致は上で 0.05dB まで確かめている。ここは node の計算（区間が少しずれる）との比べ
            if u_ref > 0 and u_cur <= 0 and abs((u_cur - u_ref) + et["level"]) < 1.0: ok(f"聴き比べは、小さい方（比べる相手）を {u_ref:.1f}dB 上げ、足りない分だけ大きい方を {u_cur:.1f}dB 下げる")
            else: ng(f"聴き比べの上げ下げがおかしい（比べる相手 {u_ref} / いま録った音 {u_cur}）")
            await pg.click("[data-act=play-band]"); await pg.wait_for_timeout(300)
            if await pg.evaluate("window.__audio.active") == 0: ok("止めると、鳴っている音は0")
            else: ng("止めても音が残っている")
            # 読み込み直しても、結果が戻る（アンプの前の録りかけ）
            await pg.reload()
            try:
                await pg.wait_for_selector("#app.result .band-row .vw", timeout=20000)
                await pg.wait_for_timeout(1500)
                words2 = [x.strip() for x in await pg.locator(".band-row .vw").all_text_contents()]
                st = (await pg.locator("#app .status").first.text_content()) if await pg.locator("#app .status").count() else ""
                if words2 == et["words"] and "戻しました" in (st or "") and (await pg.text_content("#app .brand")).strip() == "アンプ前チェック": ok("読み込み直しても、アンプの前の結果が戻る")
                else: ng(f"読み込み直したあとの結果がおかしい（{words2} / {st!r}）")
            except Exception:
                ng("読み込み直すと、アンプの前の結果が消える")
            # 保存していない結果を見ている間に、客席の持ち帰りリンクを開いて読み込み直し、戻るでリンクを閉じる
            # → 保存していない結果（比べた結果）に戻る。比べる相手もそのまま
            code = await pg.evaluate("""async () => { const m = await import('./js/mock-engine.js'), a = await import('./js/analysis.js'); const au = m.synthMockAudio({});
              const c = a.compareTakes(a.analyzeTake(au.solo, au.sampleRate), a.analyzeTake(au.band, au.sampleRate));
              return (await import('./js/share.js')).encodeSession({ venue: '共有の会場', date: '2026-12-02', comparison: c, soloSpectrum: [], bandSpectrum: [], mock: false }); }""")
            await pg.evaluate("(c) => { location.hash = 'd=' + c; }", code)
            await pg.wait_for_selector("#app.result .no-audio", timeout=10000)
            await pg.reload()
            await pg.wait_for_selector("#app.result .no-audio", timeout=20000); await pg.wait_for_timeout(1500)
            await pg.locator("h1.lead").tap(); await pg.wait_for_timeout(300)
            lab = (await pg.locator("[data-act=new]").text_content() or "").strip()
            await pg.go_back()
            try:
                await pg.wait_for_selector("#app.result .band-row .vw", timeout=10000); await pg.wait_for_timeout(1500)
                words3 = [x.strip() for x in await pg.locator(".band-row .vw").all_text_contents()]
                st = (await pg.locator("#app .status").first.text_content()) if await pg.locator("#app .status").count() else ""
                sub = (await pg.locator("#app .lead-sub").first.text_content() or "").strip()
                if lab == "録った結果に戻る" and words3 == et["words"] and "録った結果に戻りました" in (st or "") and "スタジオのアンプ" in sub and (await pg.text_content("#app .brand")).strip() == "アンプ前チェック":
                    ok("リンクを見ている間に読み込み直しても、閉じると保存していないアンプの前の結果（比べる相手つき）に戻る")
                else: ng(f"リンクを閉じたあとがおかしい（{lab!r} / {words3} / {st!r} / {sub!r}）")
            except Exception:
                ng("リンクを見ている間に読み込み直すと、閉じても保存していないアンプの前の結果に戻らない")
            await pg.locator("h1.lead").tap(); await pg.wait_for_timeout(300)
            # 記録に残す → 一覧に出る
            await pg.locator("h1.lead").tap(); await pg.wait_for_timeout(200)
            await pg.click("[data-act=save]"); await pg.fill("#f-name", "会場のアンプ"); await pg.click("[data-act=save-do]")
            await pg.wait_for_selector("#app.result .status")
            await pg.click(".status-row [data-act=list]"); await pg.wait_for_selector("#app.list .item")
            items = await pg.evaluate("[...document.querySelectorAll('.item')].map(i => [i.dataset.mode, i.querySelector('.item-main b').textContent.trim(), (i.querySelector('.item-ref') || {}).textContent || ''])")
            if len(items) == 2 and all(x[0] == "amp" for x in items) and any("会場のアンプ" in x[1] and "比べる相手：スタジオのアンプ" in x[2] for x in items): ok(f"記録に残すと、一覧に出る（{[x[1] for x in items]}）")
            else: ng(f"一覧がおかしい（{items}）")
            left = await pg.evaluate("import('./js/store.js').then(async st => !!(await st.loadTakePcm('pending-amp', 'solo')))")
            if not left: ok("記録に残したら、アンプの前の録りかけは片づく")
            else: ng("記録に残しても、アンプの前の録りかけが残っている")
            if errors: ng("アンプの前の通しでエラー: " + " | ".join(errors[:5]))
            else: ok("アンプの前の通しで、コンソールにエラーなし")
            await ctx.close(); await b.close()
    finally:
        srv.terminate()

    print("== 新しい版への入れ替わり（サブフォルダに置いた写しで）")
    site = tempfile.mkdtemp(prefix="brd-site-"); sub = os.path.join(site, "bass-rig-doctor")
    shutil.copytree(ROOT, sub, ignore=shutil.ignore_patterns("node_modules", "ref", "tests", "tools", "src", "*.md", "check.sh", "package*.json", ".git"))
    mk = [sys.executable, os.path.join(ROOT, "tools", "make_sw.py"), sub]
    subprocess.run(mk, check=True, stdout=subprocess.DEVNULL)
    port2 = free_port()
    srv2 = subprocess.Popen([sys.executable, "-m", "http.server", str(port2), "--bind", "127.0.0.1"], cwd=site, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    await asyncio.sleep(0.8)
    try:
        async with async_playwright() as p:
            b = await p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
            ctx = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, permissions=["microphone"])
            pg = await ctx.new_page(); outside = []
            pg.on("request", lambda r: (not r.url.startswith(f"http://localhost:{port2}/bass-rig-doctor/")) and outside.append(r.url))
            url = f"http://localhost:{port2}/bass-rig-doctor/"
            await pg.goto(url)
            await pg.wait_for_selector("#app.idle [data-act=rec-solo]", timeout=15000)
            scope = await pg.evaluate("navigator.serviceWorker.ready.then(r => r.scope)")
            if scope.endswith("/bass-rig-doctor/"): ok("サブフォルダに置いても動く（取っておく範囲はそのフォルダの中だけ）")
            else: ng(f"取っておく範囲がおかしい: {scope}")
            await pg.wait_for_timeout(1000); await pg.reload()
            await pg.wait_for_selector("#app.idle [data-act=rec-solo]", timeout=15000)
            # 中身を変えて、新しい版を作る
            with open(os.path.join(sub, "css", "app.css"), "a") as f: f.write("\n:root { --e2e-mark: 1; }\n")
            subprocess.run(mk, check=True, stdout=subprocess.DEVNULL)
            await pg.reload()      # 開き直すと、裏で新しい版を取りに行く
            try:
                await pg.wait_for_function("getComputedStyle(document.documentElement).getPropertyValue('--e2e-mark').trim() === '1'", timeout=20000)
                await pg.wait_for_selector("#app.idle [data-act=rec-solo]", timeout=15000)
                ok("新しい版を置くと、開き直したときに自動で入れ替わる")
            except Exception:
                ng("新しい版に入れ替わらない")
            await pg.wait_for_timeout(1500)
            n = await pg.evaluate("caches.keys().then(ks => ks.filter(k => k.startsWith('brd-kyakuseki-')).length)")
            if n == 1: ok("古い版の控えは消えている")
            else: ng(f"控えが {n} つ残っている")
            await ctx.set_offline(True); await pg.reload()
            try:
                await pg.wait_for_selector("#app.idle [data-act=rec-solo]", timeout=15000)
                v = await pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--e2e-mark').trim()")
                if v == "1": ok("入れ替えたあと、通信なしでも新しい版が開く")
                else: ng("通信なしで開いたが、古い版だった")
            except Exception:
                ng("入れ替えたあと、通信なしで開かない")
            if outside: ng("アプリのフォルダの外への通信がある: " + " | ".join(outside[:3]))
            else: ok("アプリのフォルダの外への通信は0件")
            await ctx.close(); await b.close()
    finally:
        srv2.terminate(); shutil.rmtree(site, ignore_errors=True)
    print("E2E GATE: PASS" if not fails else f"E2E GATE: FAIL ({len(fails)})")
    sys.exit(0 if not fails else 1)
asyncio.run(main())
