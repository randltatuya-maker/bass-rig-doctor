"""アンプの前で確かめる：画面の確認（AMP UI GATE）。
index.html?mock=1 を 390×844 と 360×740 で開き、置く前の画面の切り替え（客席／アンプの前）から、アンプの前の録音・結果（比べる相手なし・あり・
どの帯も同じくらい）・比べる相手の選び方・記録の一覧・開く・消すまでを実際に操作する。状態ごとに tests/ui/shots/amp_*.png を撮り、
ui_test.py と同じ判定（はみ出し・重なり・明暗差・押す所44px・最小文字11px・書体・コンソール）をかける。
画面の帯の値と見出しは、同じ見本の音（mock-engine.js の synthAmpAudio）を analysis.js の compareTone・shapeOf にかけた結果と比べる。
読み込み直しで録りかけが戻ること（見本の音では録りかけを置かないので、にせのマイクで開いたページに直接入れて確かめる）と、
広い画面・低い画面（ui_test.py の WIDE と NOTES の大きさ）も確かめる。最後に AMP UI GATE: PASS か NG を出す。
ui_test.py は最初に shots/*.png を消すので、この試験は ui_test.py のあとに走らせる（tests/ui/run.sh）。"""
import asyncio, json, os, socket, subprocess, sys, time
from playwright.async_api import async_playwright
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_test as U   # noqa: E402  判定（CHECK_JS など）は今までの物をそのまま使う

ROOT, SHOTS = U.ROOT, U.SHOTS

# 同じ見本の音を、ページの中の analysis.js にかけた結果（画面の値は使わない）。i, j は synthAmpAudio の番号（0＝A、1＝B、2＝C）
EXPECT_JS = r"""async ([i, j]) => {
  const m = await import('./js/mock-engine.js'), a = await import('./js/analysis.js');
  const an = (k) => { const x = m.synthAmpAudio(k); return a.analyzeTake(x.pcm, x.sampleRate); };
  const sd = (g) => { const r = Math.round(g); return r > 0 ? '+' + r : (r < 0 ? '−' + Math.abs(r) : '0'); };
  if (j === null) {
    const s = a.shapeOf(an(i)); let top = 0; s.forEach((b, k) => { if (b.relDb > s[top].relDb) top = k; });
    return { kind: 'shape', top, gaps: s.map((b, k) => k === top ? 'いちばん大きい' : sd(b.relDb)) };
  }
  const t = a.compareTone(an(i), an(j));
  return { kind: 'tone', gaps: t.bands.map(b => sd(b.diffDb)), words: t.bands.map(b => a.TONE_WORD[b.verdict]), focus: t.focus,
           names: t.bands.map(b => b.name), level: t.levelDiffDb, focusWord: t.focus === null ? null : a.TONE_WORD[t.bands[t.focus].verdict],
           lo: t.focus === null ? null : t.bands[t.focus].lo, hi: t.focus === null ? null : t.bands[t.focus].hi, notes: t.notes };
}"""
READ_JS = r"""() => ({
  lead: (document.querySelector('#app h1.lead') || {}).textContent || '',
  sub: [...document.querySelectorAll('#app .lead-sub')].map(e => e.textContent.trim()),
  gaps: [...document.querySelectorAll('#app .band-row .gap')].map(s => s.firstChild.textContent.trim()),
  words: [...document.querySelectorAll('#app .band-row .vw')].map(s => s.textContent.trim()),
  pressed: [...document.querySelectorAll('#app .band-row')].map(r => r.getAttribute('aria-pressed')),
  brand: (document.querySelector('#app .brand') || {}).textContent || '',
  tryText: (document.querySelector('#app .try') || {}).textContent || null,
  tabs: [...document.querySelectorAll('#app .res-scroll .src-tab')].map(t => t.textContent.trim()),
  acts: [...document.querySelectorAll('#app [data-act]')].map(b => b.dataset.act),
  listen: (() => { const l = document.querySelector('#app [data-listen]'); return l ? Object.assign({}, l.dataset) : null; })(),
  noRef: !!document.querySelector('#app [data-no-ref]'),
})"""


# 判定は ui_test.py の CHECK_JS と同じ。1か所だけ：明暗差を測る点が、不透明な貼り付けた帯（置く前の画面の録るボタンの帯）の後ろに
# 送られて隠れているとき（その点で elementFromPoint が帯かその中身を返すとき）は、その点を測らない（重なりの判定で、帯の後ろに隠れた部分を数えないのと同じ考え。見えている文字は今までどおり測る）。
# 注意の行と「このまま使う」が出て長くなったアンプの前の置く前の画面（360×740）で、帯の後ろの手順の行を測ってしまうため
_SRC = "      const bg = bgAt(e, x, y); if (bg === \"pattern\")"
assert _SRC in U.CHECK_JS, "ui_test.py の CHECK_JS が想定と違う"
# 測らなかった点の数は out.hiddenPts に数え、状態ごとの1行に出す（多すぎないかを人が見られるように）
CHECK_JS = U.CHECK_JS.replace(_SRC, "      if (stuck.some(k => { if (k.el.contains(e) || x < k.l || x > k.r || y < k.t || y > k.b) return false; const hit = document.elementFromPoint(x, y); return !!hit && (hit === k.el || k.el.contains(hit)); })) { out.hiddenPts = (out.hiddenPts || 0) + 1; out.hiddenEls = (out.hiddenEls || []).concat(sel(e)); continue; }\n" + _SRC)


# 見本の音のピーク（synthAmpAudio(i) の pcm）。聴き比べで割れないかを確かめるため
PEAK_JS = r"""async ([i, j]) => { const m = await import('./js/mock-engine.js'); const pk = (k) => { let p = 0; for (const v of m.synthAmpAudio(k).pcm) p = Math.max(p, Math.abs(v)); return p; }; return [pk(i), pk(j)]; }"""


def gains_ok(g_ref, g_cur, L, p_ref, p_cur):
    """聴き比べの音量の決まり：差は L（いま録った音 − 比べる相手）だけ補う／どちらも割れない／小さい方は割れない所まで上げる"""
    import math
    diff_ok = abs((g_cur - g_ref) + L) < 0.02
    clip_ok = p_ref * 10 ** (g_ref / 20) <= 0.89 + 1e-6 and p_cur * 10 ** (g_cur / 20) <= 0.89 + 1e-6
    q_gain, q_peak = (g_ref, p_ref) if L > 0 else (g_cur, p_cur)
    room = 20 * math.log10(0.88 / q_peak) if q_peak > 0 else abs(L)
    up_ok = q_gain >= min(abs(L), max(0, room)) - 0.02
    return diff_ok and clip_ok and up_ok


def sd(g):
    r = round(g)
    return f"+{r}" if r > 0 else (f"−{abs(r)}" if r < 0 else "0")


async def check_state(gate, pg, name, w, h, errors):
    """ui_test.py の check_state と同じ判定。スクリーンショットの名前だけ amp_ で始める"""
    label = f"{w}x{h} {name}"
    await U.settle(pg)
    await pg.evaluate("document.fonts.ready")
    await pg.wait_for_timeout(150)
    await pg.screenshot(path=os.path.join(SHOTS, f"amp_{w}x{h}_{name}.png"))
    res = await pg.evaluate(CHECK_JS)
    fams = await U.font_families(pg)
    okf = all(k.startswith("Zen Kaku Gothic New") or k.startswith("Big Shoulders") for k in fams)
    probs = res["overflow"] + res["clip"] + res["contrast"] + res["tap"] + res["small"] + res["overlap"]
    if not okf: probs.append("想定外の書体 " + json.dumps(fams, ensure_ascii=False))
    if errors: probs += ["コンソール: " + e for e in errors]; errors.clear()
    bold = (res["jpBold"] / res["jpChars"] * 100) if res["jpChars"] else 0
    if bold > 30: probs.append(f"和文の太字が {bold:.0f}%（3割まで）")
    hid = res.get("hiddenPts", 0)
    names = sorted(set(res.get("hiddenEls", [])))
    print(f"[{label}] 文字 {res['texts']}か所 / 和文の太字 {bold:.0f}% / 帯の後ろに隠れて明暗差を測らなかった点 {hid}" + (f"（{' '.join(names)}）" if names else "") + f" / 問題 {len(probs)}")
    for x in probs: gate.fail(label, x)


# 選んでいる帯の行が、送る箱の見える範囲に全部入っているか（なめらかに送るので、動きが終わってから少し待つ）
SEL_IN_BOX = """() => { const box = document.querySelector('#app .res-scroll'), row = document.querySelector('#app .band-row[aria-pressed="true"]');
  if (!box || !row) return null; const b = box.getBoundingClientRect(), r = row.getBoundingClientRect();
  return { inside: r.top >= b.top - 0.5 && r.bottom <= b.bottom + 0.5, top: Math.round(r.top - b.top), bottom: Math.round(r.bottom - b.top), box: Math.round(b.height), scrollTop: Math.round(box.scrollTop), name: row.querySelector('.nm b').textContent }; }"""


async def sel_in_box(pg):
    inside = "(() => { const box = document.querySelector('#app .res-scroll'), row = document.querySelector('#app .band-row[aria-pressed=true]'); if (!box || !row) return false; const b = box.getBoundingClientRect(), r = row.getBoundingClientRect(); return r.top >= b.top - 0.5 && r.bottom <= b.bottom + 0.5; })()"
    try: await pg.wait_for_function(inside, timeout=3000)
    except Exception: pass
    return await pg.evaluate(SEL_IN_BOX)


async def rec_amp(pg, secs=0.8):
    await pg.click("[data-act=rec-amp]")
    await pg.wait_for_selector("#app.rec")
    await pg.wait_for_timeout(int(secs * 1000))


async def stop_to_result(pg):
    await pg.click("[data-act=stop]")
    await pg.wait_for_selector("#app.result .band-row")
    await U.settle(pg)


async def run_amp(gate, browser, base, w, h):
    L = f"{w}x{h} アンプ"
    errors = []
    ctx, pg = await U.new_page(browser, w, h, errors)
    def chk(cond, msg, detail=""):
        if cond: gate.ok(L, msg)
        else: gate.fail(L, msg + (f"（{detail}）" if detail else ""))
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle .mic:has-text('見本')")
    await pg.wait_for_function("document.querySelector('[data-live-path]').getAttribute('d').length > 100")
    # 客席で単体だけ録っておく（アンプの前へ切り替えても消えないこと）
    # 12/14 からタブは2行（1行目が名前、2行目が目的）。名前と目的を分けて読む
    tabs = await pg.evaluate("[...document.querySelectorAll('.place-tabs [data-act]')].map(b => [b.dataset.act, b.querySelector('.pl-name').textContent.trim(), b.getAttribute('aria-pressed'), b.querySelector('.pl-aim').textContent.trim()])")
    chk(tabs == [["place-seat", "客席", "true", "バンドの中での聞こえ方"], ["place-amp", "アンプの前", "false", "アンプやつまみの違い"]], "置く前の画面に「客席」「アンプの前」のタブ（客席を選んでいる）と、それぞれの目的", str(tabs))
    await U.record(pg, "rec-solo", 0.6); await pg.click("[data-act=stop]")
    await pg.wait_for_selector("#app.idle [data-act=rec-band]"); await U.settle(pg)

    # 1. アンプの前へ切り替える
    await pg.click("[data-act=place-amp]"); await U.settle(pg)
    r = await pg.evaluate(READ_JS)
    lead = r["lead"].replace("\n", "")
    under = await pg.evaluate("(() => { const i = document.querySelector('.place-tabs .src-ind').getBoundingClientRect(), t = document.querySelector('[data-act=place-amp]').getBoundingClientRect(); return Math.abs(i.left - t.left) < 1 && Math.abs(i.right - t.right) < 1; })()")
    place = await pg.evaluate("localStorage.getItem('kyakuseki.place')")
    chk(r["brand"] == "アンプ前チェック" and lead == "アンプの前に置いて、録る。" and under and place == "amp",
        "切り替えると、見出しの帯が「アンプ前チェック」、見出しが「アンプの前に置いて、録る。」、下線がアンプの前の下、端末に覚える", f"{r['brand']} {lead} {under} {place}")
    ref_row = (await pg.text_content("[data-ref-row]")).replace("\n", " ")
    chk("比べる相手" in ref_row and "なし" in ref_row and "選ぶ" in ref_row, "比べる相手の行は「なし」と「選ぶ」", ref_row)
    steps = await pg.locator("#app .step").count()
    hint = await pg.text_content("#app .foot .hint")
    hl = await pg.evaluate("(() => { const h = document.querySelector('#app .foot .hint'); return [h.innerHTML.split('<br>').map(x => x.trim()), Math.round(h.getBoundingClientRect().height / parseFloat(getComputedStyle(h).lineHeight))]; })()")
    chk(hl == [["スピーカーの正面、50cmくらいに置く。", "比べるときは、毎回同じ距離で。"], 2], "録るボタンの下は2行（語の途中で折れない）", str(hl))
    chk(steps == 1 and "50cm" in hint and await pg.locator("[data-act=rec-amp]").count() == 1 and await pg.locator("#amp-name").count() == 1,
        "手順は1行、録るボタン「アンプの音を録る」、アンプの名前の欄、距離の1行", f"{steps} {hint}")
    await check_state(gate, pg, "01_idle_noref", w, h, errors)
    # 比べる相手を選ぶ（記録がまだない）
    await pg.click("[data-act=ref-pick]"); await pg.wait_for_selector("#app.pick")
    t = await pg.text_content("#app .page")
    chk("まだありません" in t and "まず1回録って、記録に残す" in t, "記録がないときは、その旨と「まず1回録って、記録に残す」", t[:80])
    await check_state(gate, pg, "07a_pick_empty", w, h, errors)
    await pg.click(".page [data-act=back]"); await pg.wait_for_selector("#app.idle [data-act=rec-amp]")
    # 客席へ切り替えて戻っても、客席の録りかけ（単体）が残っている
    await pg.click("[data-act=place-seat]"); await U.settle(pg)
    chk(await pg.locator("#app.idle [data-act=rec-band]").count() == 1, "客席に戻ると、録った単体が残っている（つぎはバンド）")
    await pg.click("[data-act=place-amp]"); await U.settle(pg)
    await pg.fill("#amp-name", "スタジオのアンプ")

    # 2. 録音中
    await rec_amp(pg)
    what = (await pg.text_content("#app .rec-what")).strip()
    chk(what == "アンプの音", "録音中の題は「アンプの音」", what)
    await check_state(gate, pg, "02_rec", w, h, errors)

    # 3. 結果（比べる相手なし）
    await stop_to_result(pg)
    exp = await pg.evaluate(EXPECT_JS, [0, None])
    r = await pg.evaluate(READ_JS)
    sub_lines = await pg.evaluate("(() => { const e = document.querySelector('#app .lead-sub'); return Math.round(e.getBoundingClientRect().height / parseFloat(getComputedStyle(e).lineHeight)); })()")
    chk(r["lead"].replace("\n", "") == "録った音の形。" and r["sub"][0] == "スマホのマイクのくせも入った形です。同じ置き方で録った音どうしを比べると、違いが分かります。" and r["words"] == [] and sub_lines <= 2,
        "見出し「録った音の形。」、マイクのくせも入った形だという1〜2行、判定の言葉は出ない", f"{r['sub']} {sub_lines}行")
    chk(r["gaps"] == exp["gaps"] and r["pressed"][exp["top"]] == "true", f"帯の値が shapeOf の計算と同じ {exp['gaps']}", str(r["gaps"]))
    chk("share" not in r["acts"] and "ref-this" in r["acts"] and "rec-amp" in r["acts"] and "save" in r["acts"] and not r["tabs"],
        "下のボタンは「この音を、比べる相手にする」「録り直す」「記録に残す」（家へ持ち帰るはない）", str(r["acts"]))
    nl = await pg.evaluate("(() => { const n = [...document.querySelectorAll('#app .amp-note')].pop(); const lh = parseFloat(getComputedStyle(n).lineHeight); return [n.textContent.trim(), Math.round(n.getBoundingClientRect().height / lh)]; })()")
    chk(nl == ["数字は、いちばん大きい帯から何dB小さいか。", 1], "行の下の注記は「数字は、いちばん大きい帯から何dB小さいか。」の1行", str(nl))
    await check_state(gate, pg, "03_result_noref", w, h, errors)

    # 4. この音を、比べる相手にする → 記録に残す画面 → 置く前（比べる相手の行に出る）
    await pg.click("[data-act=ref-this]"); await pg.wait_for_selector("#f-name")
    nm = await pg.input_value("#f-name")
    chk(nm == "スタジオのアンプ" and "比べる相手になります" in (await pg.text_content("#app .page")), "まだ残していないので、記録に残す画面を通る（名前は引き継ぐ）", nm)
    await check_state(gate, pg, "04_save_as_ref", w, h, errors)
    await pg.click("[data-act=save-do]"); await pg.wait_for_selector("#app.idle [data-act=rec-amp]"); await U.settle(pg)
    info = (await pg.text_content("#app .info")) if await pg.locator("#app .info").count() else ""
    ref_row = (await pg.text_content("[data-ref-row]")).replace("\n", " ")
    chk(info.startswith("比べる相手：スタジオのアンプ・見本の音。") and "違いが出ます" in info and "スタジオのアンプ・見本の音" in ref_row and "変える" in ref_row,
        "置く前に戻り、「比べる相手：スタジオのアンプ・見本の音。…」と、比べる相手の行に名前と見本の印が出る", f"{info} / {ref_row}")
    nm = await pg.input_value("#amp-name")
    chk(nm == "", "記録に残して比べる相手にしたら、アンプの名前の欄は空に戻る（例の文字）", nm)
    await check_state(gate, pg, "05_idle_ref", w, h, errors)

    # 5. もう一度録る（名前を付けて）→ 結果（比べる相手あり）。帯の行と見出しが compareTone の計算と同じ
    await pg.fill("#amp-name", "会場のアンプ")
    await rec_amp(pg); await stop_to_result(pg)
    hd = (await pg.text_content("#app .hd-sub")).strip()
    chk("スタジオのアンプ" not in hd and "会場のアンプ" in hd, "いま録った音は自分の名前（会場のアンプ）で、比べる相手の名前を名乗らない（見出しの帯）", hd)
    sb = await sel_in_box(pg)
    chk(sb and sb["inside"] and sb["scrollTop"] == 0 and sb["name"] == "胴", "送らなくても（scrollTop 0）、いちばん違う帯（胴）の行が全部見える", str(sb))
    exp = await pg.evaluate(EXPECT_JS, [0, 1])
    r = await pg.evaluate(READ_JS)
    want_lead = f"{exp['names'][exp['focus']]}が、{exp['focusWord']}。"
    chk(r["gaps"] == exp["gaps"] and r["words"] == exp["words"], f"帯の差と言葉が compareTone の計算と同じ {exp['gaps']} {exp['words']}", f"{r['gaps']} {r['words']}")
    chk(set(exp["words"]) == {"強い", "弱い", "同じくらい"}, "見本の音で「強い」「弱い」「同じくらい」の3つが出る", str(exp["words"]))
    chk(r["lead"].replace("\n", "") == want_lead and r["pressed"][exp["focus"]] == "true", f"見出しはいちばん違う帯「{want_lead}」で、その帯を選んでいる", r["lead"])
    lv = round(exp["level"])
    want_lv = "全体の音量は、比べる相手とほぼ同じ。" if lv == 0 else f"全体の音量は、比べる相手より {abs(lv)}dB {'大きい' if lv > 0 else '小さい'}。"
    lvl = (await pg.text_content("#app [data-level]")).strip()
    chk(len(r["sub"]) == 1 and r["sub"][0].startswith("比べる相手（スタジオのアンプ・見本の音）より、") and r["sub"][0].endswith("。") and r["sub"][0].count("。") == 1
        and lvl == "全体の音量をそろえて比べています。" + want_lv and await pg.evaluate("!!document.querySelector('#app .rows + [data-level]')"),
        "見出しの下は何と比べたかの1文だけ。全体の音量をそろえたことと差は、帯の行のすぐ下の注記", f"{r['sub']} / {lvl}")
    chk(r["tryText"] and "アンプのつまみで、この帯を少し" in r["tryText"] and r["tabs"] and "比べる相手" in r["tabs"][0] and "いま録った音" in r["tabs"][1],
        "試す候補と、聴くタブ「比べる相手／いま録った音」", f"{r['tryText']} {r['tabs']}")
    chk("share" not in r["acts"] and "ref-pick" in r["acts"], "下のボタンに「比べる相手を変える」（家へ持ち帰るはない）", str(r["acts"]))
    await check_state(gate, pg, "06_result_ref", w, h, errors)

    # 6. 聴き比べ：音量をそろえて鳴らす（差は levelDiffDb だけ補う。小さい方を割れない所まで上げ、足りない分だけ大きい方を下げる）
    Lv = exp["level"]
    await pg.click("[data-act=play-all]")
    await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing === 'all'")
    d1 = (await pg.evaluate(READ_JS))["listen"]
    await pg.click("[data-act=src-ref]")
    await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing === ''")
    await pg.click("[data-act=play-all]")
    await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing === 'all'")
    d2 = (await pg.evaluate(READ_JS))["listen"]
    bar_kind = await pg.evaluate("document.querySelector('[data-scrub-bar]').classList.contains('k-solo')")
    pk = await pg.evaluate(PEAK_JS, [0, 1])
    chk(d1["kind"] == "cur" and d2["kind"] == "ref" and bar_kind and gains_ok(float(d2["gainDb"]), float(d1["gainDb"]), Lv, pk[0], pk[1]),
        f"聴き比べは、2つの差を全体の音量の差 {Lv:.2f}dB だけ補い、小さい方を割れない所まで上げる（比べる相手 {float(d2['gainDb']):.2f}dB／いま録った音 {float(d1['gainDb']):.2f}dB）。タブを変えると止まり、バーは紙白", f"{d1} {d2} {pk}")
    await pg.click("[data-act=play-band]")
    await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing !== '' && document.querySelector('[data-listen]').dataset.playing !== 'all'")
    d3 = (await pg.evaluate(READ_JS))["listen"]
    # 見本の音の帯の補う量は固定（peak は 0 として扱う）。比べる相手の帯の音量が、小さい方なら上がり、差は L だけ
    want3 = max(0.0, Lv)
    chk(abs(float(d3["gainDb"]) - want3) < 0.01 and d3["bandGainDb"] != "", "帯だけ聴くときも、同じく音量をそろえ（小さい方を上げる）、帯の補う量は2つで同じ", str(d3))
    await pg.click("[data-act=play-band]")
    await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing === ''")
    await pg.click("[data-act=src-cur]")

    # 7. 比べる相手を変える画面
    await pg.click("[data-act=ref-pick]"); await pg.wait_for_selector("#app.pick .item")
    t = await pg.text_content("#app .page")
    chk("いまの比べる相手" in t and await pg.locator("[data-act=ref-none]").count() == 1, "選ぶ画面に、いまの比べる相手の印と「比べる相手なしにする」", t[:60])
    await check_state(gate, pg, "07_pick", w, h, errors)
    await pg.click("[data-act=back]"); await pg.wait_for_selector("#app.result .band-row")

    # 8. もう一度録る（見本の3回目＝A を 6dB 小さくした音）→ どの帯も同じくらい
    await rec_amp(pg); await stop_to_result(pg)
    exp = await pg.evaluate(EXPECT_JS, [0, 2])
    r = await pg.evaluate(READ_JS)
    hd = (await pg.text_content("#app .hd-sub")).strip()
    chk("会場のアンプ" in hd, "録り直しても、まだ残していない録音の名前は消えない", hd)
    lvl = (await pg.text_content("#app [data-level]")).strip()
    chk(r["lead"].replace("\n", "") == "どの帯も、同じくらい。" and r["words"] == exp["words"] and r["gaps"] == exp["gaps"] and r["tryText"] is None and len(r["sub"]) == 1 and "6dB 小さい" in lvl,
        "形が同じなら「どの帯も、同じくらい。」（試す候補は出さない）、上は1文、全体の音量は 6dB 小さい（行の下）", f"{r['lead']} {r['sub']} {r['tryText']} {lvl}")
    await check_state(gate, pg, "08_result_same", w, h, errors)
    # いま録った音の方が 6dB 小さい：小さい方（いま録った音）を割れない所まで上げ、比べる相手は下げない
    Lv = exp["level"]
    await pg.click("[data-act=play-all]"); await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing === 'all'")
    g_cur = float((await pg.evaluate(READ_JS))["listen"]["gainDb"])
    await pg.click("[data-act=src-ref]"); await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing === ''")
    await pg.click("[data-act=play-all]"); await pg.wait_for_function("document.querySelector('[data-listen]').dataset.playing === 'all'")
    g_ref = float((await pg.evaluate(READ_JS))["listen"]["gainDb"])
    await pg.click("[data-act=play-all]"); await pg.click("[data-act=src-cur]")
    pk = await pg.evaluate(PEAK_JS, [0, 2])
    chk(gains_ok(g_ref, g_cur, Lv, pk[0], pk[1]) and g_cur > 5.9 and abs(g_ref) < 0.01, f"小さい方（いま録った音）を {g_cur:.2f}dB 上げて、比べる相手はそのまま（{g_ref:.2f}dB）。割れない", f"{g_ref} {g_cur} {pk}")

    # 9. この結果を「会場のアンプ」として残す → 比べる相手なしにする（同じ録音で、形だけの新しい結果）→ 捨てて置く前へ → 選び直す
    await pg.click("[data-act=save]"); await pg.fill("#f-name", "会場のアンプ"); await pg.click("[data-act=save-do]")
    await pg.wait_for_selector("#app.result .status")
    await pg.click("[data-act=ref-pick]"); await pg.wait_for_selector("#app.pick .item")
    await pg.click("[data-act=ref-none]"); await pg.wait_for_selector("#app.result .band-row"); await U.settle(pg)
    r = await pg.evaluate(READ_JS)
    chk(r["lead"].replace("\n", "") == "録った音の形。" and await pg.evaluate("localStorage.getItem('kyakuseki.ampRef.mock')") is None and "ref-this" in r["acts"],
        "比べる相手なしにすると、同じ録音で形だけの結果になり、設定が外れる", r["lead"])
    await pg.go_back(); await pg.wait_for_timeout(300)
    st = (await pg.locator("#app .status").first.text_content()) if await pg.locator("#app .status").count() else ""
    chk(await pg.locator("#app.result").count() == 1 and "まだ記録に残していません" in st, "保存していない結果で戻る1回目は、結果のまま注意", st)
    await pg.go_back(); await pg.wait_for_selector("#app.idle [data-act=rec-amp]"); await U.settle(pg)
    ref_row = (await pg.text_content("[data-ref-row]")).replace("\n", " ")
    chk("なし" in ref_row, "置く前に戻ると、比べる相手は「なし」", ref_row)
    await pg.click("[data-act=ref-pick]"); await pg.wait_for_selector("#app.pick [data-act=ref-set]")
    await pg.locator("#app .item", has_text="スタジオのアンプ").locator("[data-act=ref-set]").click()
    await pg.wait_for_selector("#app.idle .info"); await U.settle(pg)
    ref_row = (await pg.text_content("[data-ref-row]")).replace("\n", " ")
    chk("スタジオのアンプ" in ref_row and "スタジオのアンプ" in (await pg.text_content("#app .info")), "選ぶ画面で選び直すと、置く前の画面の比べる相手が変わる", ref_row)

    # 10. 客席もバンドまで録って残す → 一覧に両方が見分けられて並ぶ
    await pg.click("[data-act=place-seat]"); await U.settle(pg)
    chk(await pg.locator("#app.idle [data-act=rec-band]").count() == 1, "アンプの前で録って捨てたあとも、客席の単体は残っている")
    await U.record(pg, "rec-band", 0.6); await pg.click("[data-act=stop]")
    await pg.wait_for_selector("#app.result .band-row"); await U.settle(pg)
    chk((await pg.text_content("#app .brand")).strip() == "客席チェック", "客席の結果の見出しの帯は「客席チェック」")
    await pg.click("[data-act=save]"); await pg.click("[data-act=save-do]"); await pg.wait_for_selector("#app.result .status")
    await pg.click(".status-row [data-act=list]"); await pg.wait_for_selector("#app.list .item")
    items = await pg.evaluate("[...document.querySelectorAll('#app .item')].map(i => ({ mode: i.dataset.mode, tag: !!i.querySelector('.tag-amp'), title: i.querySelector('.item-main b').textContent.trim(), sub: (i.querySelector('.item-ref') || {}).textContent || '', refLines: i.querySelector('.item-ref') ? Math.round(i.querySelector('.item-ref').scrollHeight / parseFloat(getComputedStyle(i.querySelector('.item-ref')).lineHeight)) : 0 }))")
    modes = sorted(x["mode"] for x in items)
    chk(modes == ["amp", "amp", "seat"] and all(x["tag"] == (x["mode"] == "amp") for x in items) and any(x["sub"] == "比べる相手：スタジオのアンプ・見本の音" and x["refLines"] == 1 for x in items),
        "一覧に客席1件・アンプの前2件。アンプの前には「アンプ」の札と名前、比べる相手は自分の1行", json.dumps(items, ensure_ascii=False))
    await check_state(gate, pg, "09_list_mixed", w, h, errors)

    # 11. アンプの前の記録を開く（比べる相手の写しで結果が出る）→ 比べる相手にする
    idx = next(i for i, x in enumerate(items) if "会場のアンプ" in x["title"])
    await pg.locator("#app .item").nth(idx).locator("[data-act=open]").click()
    await pg.wait_for_selector("#app.result .band-row .vw"); await U.settle(pg)
    r = await pg.evaluate(READ_JS)
    chk(r["words"] == exp["words"] and r["brand"] == "アンプ前チェック" and "ref-this" in r["acts"] and "share" not in r["acts"],
        "開いた記録に、比べた結果と「比べる相手にする」が出る", str(r["acts"]))
    await check_state(gate, pg, "10_open_record", w, h, errors)
    await pg.click("[data-act=ref-this]"); await pg.wait_for_selector("#app.idle [data-act=rec-amp]"); await U.settle(pg)
    ref_row = (await pg.text_content("[data-ref-row]")).replace("\n", " ")
    chk("会場のアンプ" in ref_row, "比べる相手が「会場のアンプ」になり、アンプの前の置く前の画面へ", ref_row)

    # 12. 比べる相手だった記録を消すと、設定が外れる。元の比べる相手（スタジオのアンプ）を消しても、写しで結果は見られる
    await pg.click("[data-act=list]"); await pg.wait_for_selector("#app.list .item")
    await pg.locator("#app .item", has_text="会場のアンプ").locator("[data-act=del]").click()
    cf = await pg.text_content(".confirm")
    chk("比べる相手なしになります" in cf, "比べる相手の記録を消す前に、その旨が出る", cf)
    await check_state(gate, pg, "11_list_confirm_ref", w, h, errors)
    await pg.click("[data-act=del-yes]"); await pg.wait_for_function("!document.querySelector('.confirm')")
    st = await pg.text_content("#app .page-text[role=status]")
    chk("比べる相手なし" in st and await pg.evaluate("localStorage.getItem('kyakuseki.ampRef.mock')") is None, "消すと設定が外れる", st)
    await pg.click("[data-act=back]"); await pg.wait_for_selector("#app.idle [data-ref-row]")
    ref_row = (await pg.text_content("[data-ref-row]")).replace("\n", " ")
    chk("なし" in ref_row and "選ぶ" in ref_row, "置く前の画面の比べる相手は「なし」", ref_row)
    # スタジオのアンプを比べる相手にしてから、もう一度録って残す → スタジオのアンプを消す → 残した記録を開く
    await pg.click("[data-act=ref-pick]"); await pg.click("[data-act=ref-set]"); await pg.wait_for_selector("#app.idle [data-act=rec-amp]")
    await rec_amp(pg); await stop_to_result(pg)            # 4回目（見本は A にもどる）
    await pg.click("[data-act=save]"); await pg.fill("#f-name", "つまみを変えた後"); await pg.click("[data-act=save-do]"); await pg.wait_for_selector("#app.result .status")
    await pg.click(".status-row [data-act=list]"); await pg.wait_for_selector("#app.list .item")
    await pg.locator("#app .item", has_text="スタジオのアンプ").filter(has_not_text="つまみ").locator("[data-act=del]").click()
    await pg.click("[data-act=del-yes]"); await pg.wait_for_function("!document.querySelector('.confirm')")
    await pg.locator("#app .item", has_text="つまみを変えた後").locator("[data-act=open]").click()
    await pg.wait_for_selector("#app.result .band-row .vw"); await U.settle(pg)
    exp = await pg.evaluate(EXPECT_JS, [0, 0])
    r = await pg.evaluate(READ_JS)
    chk(r["words"] == exp["words"] and r["noRef"] and r["listen"] is not None and "スタジオのアンプ" in r["sub"][0],
        "比べる相手の記録を消しても、写しで結果が見られる。録音は「この端末にありません」と出て、いま録った音だけ聴ける", f"{r['words']} {r['noRef']}")
    await check_state(gate, pg, "12_open_ref_deleted", w, h, errors)
    if errors: gate.fail(L, "コンソール: " + " | ".join(errors[:3]))
    await ctx.close()

    # 動きを減らす設定でも、同じ流れが通り、エラーがない
    errs = []
    ctx, pg = await U.new_page(browser, w, h, errs, reduced=True)
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]")
    await pg.click("[data-act=place-amp]")
    await rec_amp(pg, 0.4); await stop_to_result(pg)
    r = await pg.evaluate(READ_JS)
    chk(r["lead"].replace("\n", "") == "録った音の形。" and await pg.locator(".tk").count() == 0, "動きを減らす設定：結果は最初から最終の値")
    if errs: gate.fail(L, "動きを減らす設定でコンソール: " + " | ".join(errs[:3]))
    await ctx.close()


# とても小さい音のまま使ったとき（*_quiet）：見出しで言い切らない。見本の音の2回目だけ、この試験の中で音を小さくして作る
async def run_quiet(gate, browser, base, w, h):
    L = f"{w}x{h} アンプ 小さい音"
    errors = []
    ctx, pg = await U.new_page(browser, w, h, errors)
    async def patch(route):
        body = open(os.path.join(ROOT, "js", "mock-engine.js"), encoding="utf-8").read()
        src = "const x = synthAmpAudio(ampN++);"
        assert src in body, "mock-engine.js の stopTake が想定と違う"
        body = body.replace(src, "const x = synthAmpAudio(ampN++); if (ampN === 2) x.pcm = x.pcm.map((v) => v * 0.04);")
        await route.fulfill(status=200, content_type="text/javascript", body=body)
    await ctx.route("**/js/mock-engine.js", patch)
    def chk(cond, msg, detail=""):
        if cond: gate.ok(L, msg)
        else: gate.fail(L, msg + (f"（{detail}）" if detail else ""))
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]")
    await pg.click("[data-act=place-amp]")
    await rec_amp(pg); await stop_to_result(pg)
    await pg.click("[data-act=ref-this]"); await pg.wait_for_selector("#f-name"); await pg.click("[data-act=save-do]")
    await pg.wait_for_selector("#app.idle [data-act=rec-amp]")
    await rec_amp(pg); await pg.click("[data-act=stop]")
    await pg.wait_for_selector("#app.idle [data-act=use-held]"); await U.settle(pg)
    note = await pg.text_content("#app .note")
    chk("アンプの音量を少し上げる" in note, "とても小さい音は、そのままでは使わず、理由と「このまま使う」が出る", note)
    await check_state(gate, pg, "14_idle_quiet", w, h, errors)
    await pg.click("[data-act=use-held]"); await pg.wait_for_selector("#app.result .band-row .vw"); await U.settle(pg)
    r = await pg.evaluate(READ_JS)
    notes = await pg.eval_on_selector_all(".note[data-note]", "els => els.map(e => e.dataset.note)")
    chk(r["lead"].replace("\n", "") == "音が小さく、判定は不確か。" and notes[:1] == ["cur_quiet"], "このまま使った結果は、見出しで言い切らず、注意が付く", f"{r['lead']} {notes}")
    await check_state(gate, pg, "15_result_quiet", w, h, errors)
    if errors: gate.fail(L, "コンソール: " + " | ".join(errors[:3]))
    await ctx.close()


# 見本の音で作った記録は、本物の録音の比べる相手にならない。見本のページでは、比べる相手に「見本の音」の印が出る
async def run_mock_ref(gate, p, base, w, h):
    L = f"{w}x{h} 見本と本物"
    b = await p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
    ctx = await b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True, permissions=["microphone"])
    pg = await ctx.new_page(); errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    def chk(cond, msg, detail=""):
        if cond: gate.ok(L, msg)
        else: gate.fail(L, msg + (f"（{detail}）" if detail else ""))
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]")
    await pg.click("[data-act=place-amp]"); await pg.fill("#amp-name", "見本のアンプ")
    await rec_amp(pg); await stop_to_result(pg)
    await pg.click("[data-act=ref-this]"); await pg.wait_for_selector("#f-name"); await pg.click("[data-act=save-do]")
    await pg.wait_for_selector("#app.idle [data-ref-row]"); await U.settle(pg)
    row = (await pg.text_content("[data-ref-row]")).replace("\n", " ")
    keys = await pg.evaluate("[localStorage.getItem('kyakuseki.ampRef'), localStorage.getItem('kyakuseki.ampRef.mock')]")
    chk("見本のアンプ・見本の音" in row and keys[0] is None and keys[1], "見本のページ：比べる相手の行に「見本の音」の印。設定は見本用の置き場だけに書く", f"{row} {keys}")
    # 本物のマイクのページ
    await pg.goto(base + "index.html")
    await pg.wait_for_selector("#app.idle [data-ref-row]", timeout=15000); await U.settle(pg)
    row = (await pg.text_content("[data-ref-row]")).replace("\n", " ")
    chk("なし" in row and "見本" not in row, "本物のページ：見本の音の記録は比べる相手にならない（なし）", row)
    await pg.click("[data-act=ref-pick]"); await pg.wait_for_selector("#app.pick")
    t = await pg.text_content("#app .page")
    chk(await pg.locator("#app [data-act=ref-set]").count() == 0 and "まだありません" in t, "本物のページ：選ぶ画面に、見本の音の記録は出ない", t[:60])
    await pg.click(".page [data-act=back]"); await pg.wait_for_selector("#app.idle")
    await pg.click("[data-act=list]"); await pg.wait_for_selector("#app.list .item")
    await pg.locator("#app .item", has_text="見本のアンプ").locator("[data-act=open]").click()
    await pg.wait_for_selector("#app.result .band-row"); await U.settle(pg)
    acts = (await pg.evaluate(READ_JS))["acts"]
    chk("ref-this" not in acts and "見本の音" in (await pg.text_content("#app .hd-sub")), "本物のページ：見本の音の記録を開いても「比べる相手にする」は出ない（見本の印は出る）", str(acts))
    # 見本のページに戻ると、見本の比べる相手はそのまま
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle [data-ref-row]"); await U.settle(pg)
    row = (await pg.text_content("[data-ref-row]")).replace("\n", " ")
    chk("見本のアンプ・見本の音" in row, "見本のページに戻ると、見本の比べる相手はそのまま（印つき）", row)
    await rec_amp(pg); await stop_to_result(pg)
    sub = (await pg.evaluate(READ_JS))["sub"][0]
    chk("比べる相手（見本のアンプ・見本の音）" in sub, "結果の下の文にも「見本の音」の印", sub)
    if errors: gate.fail(L, "コンソール: " + " | ".join(errors[:3]))
    await ctx.close(); await b.close()


# 読み込み直しで、アンプの前の録りかけが戻る（客席の録りかけも消えない）。
# 見本の音では録りかけを置かないので、にせのマイクで開いたページの端末に、見本の音を録りかけとして直接入れて確かめる
async def run_reload(gate, p, base, w, h):
    L = f"{w}x{h} 読み込み直し"
    b = await p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
    ctx = await b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True, permissions=["microphone"])
    pg = await ctx.new_page(); errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    def chk(cond, msg, detail=""):
        if cond: gate.ok(L, msg)
        else: gate.fail(L, msg + (f"（{detail}）" if detail else ""))
    await pg.goto(base + "index.html")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]", timeout=15000)
    await pg.evaluate("""async () => {
      const st = await import('./js/store.js'), m = await import('./js/mock-engine.js');
      const au = m.synthMockAudio({}), b = m.synthAmpAudio(1);
      await st.saveTakePcm(st.pendingId('seat'), 'solo', au.sampleRate, au.solo);       // 客席：単体だけ録った録りかけ
      await st.saveTakePcm(st.pendingId('amp'), 'solo', b.sampleRate, b.pcm);           // アンプの前：録った音（まだ残していない）
      localStorage.setItem('kyakuseki.place', 'amp'); localStorage.setItem('kyakuseki.ampName', 'スタジオのアンプ');
    }""")
    await pg.reload()
    await pg.wait_for_selector("#app.result .band-row", timeout=20000)
    await U.settle(pg)
    r = await pg.evaluate(READ_JS)
    st = (await pg.locator("#app .status").first.text_content()) if await pg.locator("#app .status").count() else ""
    exp = await pg.evaluate(EXPECT_JS, [1, None])
    hd = (await pg.text_content("#app .hd-sub")).strip()
    chk(r["brand"] == "アンプ前チェック" and r["gaps"] == exp["gaps"] and "戻しました" in st and "rec-amp" in r["acts"] and "スタジオのアンプ" in hd,
        "読み込み直すと、アンプの前の録りかけが結果として戻る（まだ残していない録音の名前も残る）", f"{r['brand']} {r['gaps']} {st!r} {hd}")
    await pg.screenshot(path=os.path.join(SHOTS, f"amp_{w}x{h}_13_reload_restored.png"))
    # 捨てて置く前へ → 客席に切り替えると、客席の録りかけ（単体）が残っている
    await pg.locator("h1.lead").tap(); await pg.wait_for_timeout(200)
    await pg.go_back(); await pg.wait_for_timeout(300); await pg.go_back()
    await pg.wait_for_selector("#app.idle [data-act=rec-amp]", timeout=8000)
    await pg.click("[data-act=place-seat]")
    chk(await pg.locator("#app.idle [data-act=rec-band]").count() == 1, "客席に切り替えると、客席の録りかけ（単体）も残っている")
    left = await pg.evaluate("import('./js/store.js').then(async st => [!!(await st.loadTakePcm('pending', 'solo')), !!(await st.loadTakePcm('pending-amp', 'solo'))])")
    chk(left == [True, False], "アンプの前の録った音を捨てても、客席の録りかけは端末に残る（アンプの前の分だけ片づく）", str(left))
    if errors: gate.fail(L, "コンソール: " + " | ".join(errors[:3]))
    await pg.evaluate("import('./js/store.js').then(st => st.deleteTakePcm('pending', 'solo'))")
    await ctx.close(); await b.close()


# 広い画面・低い画面：アンプの前の画面でも、主な操作が画面の中にあり、文字が重ならない
async def run_wide(gate, browser, base, w, h):
    errors = []
    ctx = await browser.new_context(viewport={"width": w, "height": h})
    pg = await ctx.new_page()
    pg.on("pageerror", lambda e: errors.append(str(e)))
    low = h < 560
    async def need(sel, label):
        r = await pg.evaluate(U.REACH if low and "stop" not in sel else U.IN_VIEW, sel)
        if r == "ok": gate.ok(f"{w}x{h} アンプ {label}", "画面の中にある" if not (low and "stop" not in sel) else "縦に送れば届く")
        else: gate.fail(f"{w}x{h} アンプ {label}", f"{sel} が {r}")
    async def no_overlap(label):
        await pg.evaluate("(() => { document.querySelector('#app').scrollTop = 0; const s = document.querySelector('#app [data-scroll-y]'); if (s) s.scrollTop = 0; })()")
        ov = (await pg.evaluate(U.CHECK_JS))["overlap"]
        if ov: gate.fail(f"{w}x{h} アンプ {label}", "文字の重なり: " + " / ".join(ov[:3]))
        else: gate.ok(f"{w}x{h} アンプ {label}", "文字の重なりなし")
    await pg.goto(base + "index.html?mock=1")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]")
    await pg.evaluate("document.querySelector('[data-act=place-amp]').click()")
    await pg.wait_for_selector("#app.idle [data-act=rec-amp]"); await U.settle(pg)
    await need("[data-act=rec-amp]", "置く前：録るボタン")
    await need("[data-act=ref-pick]", "置く前：比べる相手を選ぶ")
    colw = await pg.evaluate("document.querySelector('.lead').getBoundingClientRect().width")
    if colw > 482: gate.fail(f"{w}x{h} アンプ", f"中身の幅が {colw:.0f}px（480px まで）")
    await no_overlap("置く前")
    await pg.screenshot(path=os.path.join(SHOTS, f"amp_wide_{w}x{h}_idle.png"))
    async def rec_once(label):
        await pg.evaluate("document.querySelector('[data-act=rec-amp]').scrollIntoView({ block: 'center' })")
        await pg.click("[data-act=rec-amp]"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(700)
        await need("[data-act=stop]", f"録音中（{label}）：止めるボタン")
        await pg.click("[data-act=stop]"); await pg.wait_for_selector("#app.result .band-row"); await U.settle(pg)
    await rec_once("1回目")
    await need("[data-act=play-band]", "結果（相手なし）：聴くボタン")
    await need("[data-act=ref-this]", "結果（相手なし）：比べる相手にする")
    await need("[data-act=save]", "結果（相手なし）：記録に残す")
    await no_overlap("結果（相手なし）")
    await pg.screenshot(path=os.path.join(SHOTS, f"amp_wide_{w}x{h}_result_noref.png"))
    await pg.evaluate("document.querySelector('[data-act=ref-this]').click()"); await pg.wait_for_selector("#f-name")
    await pg.evaluate("document.querySelector('[data-act=save-do]').click()"); await pg.wait_for_selector("#app.idle [data-act=rec-amp]"); await U.settle(pg)
    await no_overlap("置く前（比べる相手あり・知らせの1行）")
    await need("[data-act=rec-amp]", "置く前（比べる相手あり）：録るボタン")
    await rec_once("2回目")
    await need("[data-act=play-band]", "結果（相手あり）：聴くボタン")
    await need("[data-act=src-ref]", "結果（相手あり）：聴くタブ")
    await need("[data-act=ref-pick]", "結果（相手あり）：比べる相手を変える")
    await need("[data-act=save]", "結果（相手あり）：記録に残す")
    sb = await sel_in_box(pg)
    if sb and sb["inside"]: gate.ok(f"{w}x{h} アンプ 結果（相手あり）", f"動きのあと、選んでいる帯（{sb['name']}）の行が送る箱の中に全部見える（送った量 {sb['scrollTop']}px、行 {sb['top']}–{sb['bottom']} / 箱 {sb['box']}px）")
    else: gate.fail(f"{w}x{h} アンプ 結果（相手あり）", f"選んでいる帯の行が隠れている（{sb}）")
    await pg.screenshot(path=os.path.join(SHOTS, f"amp_wide_{w}x{h}_result_ref_revealed.png"))
    await no_overlap("結果（相手あり）")
    await pg.screenshot(path=os.path.join(SHOTS, f"amp_wide_{w}x{h}_result_ref.png"))
    if errors: gate.fail(f"{w}x{h} アンプ", "コンソールにエラー: " + " | ".join(errors[:3]))
    await ctx.close()


# 注意の行（自動の音量調整）と知らせの1行が出て長くなったアンプの前の置く前の画面：送りながら重なりがなく、録るボタンが押せる
async def run_notes(gate, browser, base, w, h):
    ctx = await browser.new_context(viewport={"width": w, "height": h})
    pg = await ctx.new_page()
    await pg.goto(base + "index.html?mock=1&case=agc")
    await pg.wait_for_selector("#app.idle [data-act=rec-solo]")
    await pg.evaluate("document.querySelector('[data-act=place-amp]').click()")
    await pg.wait_for_selector("#app.idle [data-act=rec-amp]")
    await pg.evaluate("document.querySelector('[data-act=rec-amp]').click()"); await pg.wait_for_selector("#app.rec"); await pg.wait_for_timeout(500)
    await pg.evaluate("document.querySelector('[data-act=stop]').click()"); await pg.wait_for_selector("#app.result .band-row")
    await pg.evaluate("document.querySelector('[data-act=ref-this]').click()"); await pg.wait_for_selector("#f-name")
    await pg.evaluate("document.querySelector('[data-act=save-do]').click()"); await pg.wait_for_selector("#app.idle .info"); await U.settle(pg)
    gapb = await pg.evaluate("innerHeight - document.querySelector('#app .foot').getBoundingClientRect().bottom")
    if gapb > 1: gate.fail(f"{w}x{h} アンプ 注意あり", f"録るボタンの帯の下に {gapb:.0f}px のすき間")
    top = await pg.evaluate("document.querySelector('#app').scrollHeight - document.querySelector('#app').clientHeight")
    bad = []
    for k in range(0, 5):
        y = round(top * k / 4)
        await pg.evaluate("(y) => { document.querySelector('#app').scrollTop = y; }", y)
        ov = (await pg.evaluate(U.CHECK_JS))["overlap"]
        if ov: bad.append(f"送り {y}px: " + " / ".join(ov[:2]))
        if top <= 0: break
    if bad: gate.fail(f"{w}x{h} アンプ 注意あり", "文字の重なり: " + " ｜ ".join(bad[:3]))
    else: gate.ok(f"{w}x{h} アンプ 注意あり", f"送りながら調べて、文字の重なりなし（送れる量 {top}px）")
    r = await pg.evaluate(U.IN_VIEW, "[data-act=rec-amp]")
    if r != "ok": gate.fail(f"{w}x{h} アンプ 注意あり", f"録るボタンが {r}")
    await pg.screenshot(path=os.path.join(SHOTS, f"amp_notes_{w}x{h}_idle.png"))
    await ctx.close()


async def main():
    os.makedirs(SHOTS, exist_ok=True)
    for f in os.listdir(SHOTS):
        if f.startswith("amp_") and f.endswith(".png"): os.remove(os.path.join(SHOTS, f))
    port = U.free_port()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"], cwd=ROOT,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://localhost:{port}/"
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2): break
        except OSError: time.sleep(0.1)
    gate = U.Gate()
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            for w, h in U.VIEWPORTS:
                for fn in (run_amp, run_quiet):
                    try: await fn(gate, browser, base, w, h)
                    except Exception as e: gate.fail(f"{w}x{h} アンプ", f"操作の途中で止まった: {type(e).__name__}: {str(e).splitlines()[0]}")
                try: await run_mock_ref(gate, p, base, w, h)
                except Exception as e: gate.fail(f"{w}x{h} 見本と本物", f"操作の途中で止まった: {type(e).__name__}: {str(e).splitlines()[0]}")
                try: await run_reload(gate, p, base, w, h)
                except Exception as e: gate.fail(f"{w}x{h} 読み込み直し", f"操作の途中で止まった: {type(e).__name__}: {str(e).splitlines()[0]}")
            for w, h in U.NOTES:
                try: await run_notes(gate, browser, base, w, h)
                except Exception as e: gate.fail(f"{w}x{h} アンプ 注意あり", f"途中で止まった: {type(e).__name__}: {str(e).splitlines()[0]}")
            for w, h in U.WIDE:
                try: await run_wide(gate, browser, base, w, h)
                except Exception as e: gate.fail(f"{w}x{h} アンプ", f"広い画面の確認の途中で止まった: {type(e).__name__}: {str(e).splitlines()[0]}")
            await browser.close()
    finally:
        srv.terminate()
    print("AMP UI GATE: PASS" if gate.bad == 0 else f"AMP UI GATE: NG（{gate.bad}件）")
    sys.exit(0 if gate.bad == 0 else 1)


if __name__ == "__main__":
    asyncio.run(main())
