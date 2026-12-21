"""engine.js の通しの確認（Chromium・にせの音声入力）。
にせの入力 = make_wav.py の wav（110Hz 振幅0.3 ＋ 1000Hz 振幅0.03）を繰り返し再生したもの。
localhost の http.server でフォルダを配り、tests/engine/harness.html を開く。
最後に ENGINE BROWSER: OK / NG を出す（NG なら終了コード1）。"""
import functools
import http.server
import math
import os
import socketserver
import sys
import threading
import time

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
WAV = os.path.join(HERE, 'fake-input-48k.wav')

# wav の中身から決まる期待値
EXP_FUTOSA_DB = 10 * math.log10(0.3 ** 2 / 2)      # -13.47dB（110Hz は帯「太さ」）
EXP_ATTACK_DB = 10 * math.log10(0.03 ** 2 / 2)     # -33.47dB（1000Hz は帯「アタック」）
EXP_PEAK_DB = 20 * math.log10(0.33)                # 約 -9.6dB

fails = []
notes = []


def check(cond, msg):
    print(('  ok   ' if cond else '  NG   ') + msg)
    if not cond:
        fails.append(msg)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()


def serve():
    handler = functools.partial(QuietHandler, directory=ROOT)
    httpd = socketserver.TCPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


def wait_js(page, expr, timeout=10.0, step=0.05):
    end = time.time() + timeout
    while time.time() < end:
        v = page.evaluate(expr)
        if v:
            return v
        time.sleep(step)
    return page.evaluate(expr)


def run_case(browser, port, mode):
    print(f'[{mode}]')
    ctx = browser.new_context()
    page = ctx.new_page()
    errors = []
    page.on('console', lambda m: errors.append(f'console.{m.type}: {m.text}') if m.type == 'error' else None)
    page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
    q = '?noworklet=1' if mode == 'script' else ''
    page.goto(f'http://localhost:{port}/tests/engine/harness.html{q}')
    check(bool(wait_js(page, 'window.H && window.H.ready')), 'ページが読み込めた')

    # open の前の呼び出しは code 付きの Error
    check(page.evaluate("H.tryCode(() => H.eng.startTake('solo'))") == 'notopen', 'open 前の startTake は code=notopen')
    check(page.evaluate("H.tryCode(() => H.eng.stopTake())") == 'notrecording', '録音していない stopTake は code=notrecording')

    # 1) open（ボタンを押す＝利用者の操作）
    page.click('#open')
    wait_js(page, 'H.opened || H.error')
    opened = page.evaluate('H.opened')
    check(opened is not None, f'open() が成功（error={page.evaluate("H.error")}）')
    if not opened:
        ctx.close()
        return errors
    sr = opened['sampleRate']
    check(sr in (44100, 48000, 96000) or (8000 <= sr <= 192000), f'sampleRate が返る（{sr}）')
    check(isinstance(opened.get('settings'), dict), f"settings が返る（{opened.get('settings')}）")
    s = opened.get('settings') or {}
    if 'autoGainControl' in s:
        check(s['autoGainControl'] is False, 'settings.autoGainControl が false')
    else:
        notes.append(f'[{mode}] settings に autoGainControl がない（端末による）')
    check(opened.get('capture') == mode, f"取り込みの方式が {mode}（{opened.get('capture')}）")
    check(page.evaluate("H.eng.open().then(r => r === H.opened)"), '2度目の open() は同じ結果を返す')

    # 2) 'level'：約12回/秒、図の山が 110Hz
    time.sleep(2.2)
    lv = page.evaluate("""(() => { const L = H.levels.filter(x => !x.autoStopped);
        const t1 = L[L.length-1].t, recent = L.filter(x => x.t > t1 - 1000);
        const last = L[L.length-1];
        return { perSec: recent.length, rmsDb: last.rmsDb, peakDb: last.peakDb, clipping: last.clipping,
                 n: last.spectrum.length, isF32: last.spectrum instanceof Float32Array, peakFreq: H.peakFreq(last.spectrum),
                 spec1k: last.spectrum[H.levels.length ? (() => { let b=0, bd=1e9; for (let i=0;i<H.N_POINTS;i++){ const d=Math.abs(Math.log(H.peakFreq(Array.from({length:H.N_POINTS},(_,j)=>j===i?1:0))/1000)); if(d<bd){bd=d;b=i;} } return b; })() : 0],
                 spec400: null };
      })()""")
    check(9 <= lv['perSec'] <= 14, f"'level' が約12回/秒（直近1秒に {lv['perSec']} 回）")
    check(lv['n'] == page.evaluate('H.N_POINTS') and lv['isF32'], f"spectrum は Float32Array({lv['n']})")
    check(100 <= lv['peakFreq'] <= 121, f"spectrum の山が 110Hz 付近（{lv['peakFreq']:.1f}Hz）")
    check(abs(lv['peakDb'] - EXP_PEAK_DB) < 1.5, f"peakDb が wav と合う（{lv['peakDb']:.2f} / 期待 {EXP_PEAK_DB:.2f}）")
    check(abs(lv['rmsDb'] - 10 * math.log10(0.3 ** 2 / 2 + 0.03 ** 2 / 2)) < 1.5, f"rmsDb が wav と合う（{lv['rmsDb']:.2f}）")
    check(lv['clipping'] is False, '割れなし（clipping=false）')

    # 3) 録音 3秒
    page.evaluate("H.eng.startTake('band')")
    time.sleep(3.0)
    el = page.evaluate('H.eng.elapsed()')
    check(2.6 <= el <= 3.4, f'elapsed() が約3秒（{el:.2f}）')
    t = page.evaluate("H.eng.stopTake().then(tk => { H.take = tk; return H.summary(tk); })")
    a = t['a']
    check(t['kind'] == 'band' and t['sampleRate'] == sr, f"Take の kind と sampleRate（{t['kind']}, {t['sampleRate']}）")
    # 12/22：録音の頭と尻を落とす（録る・止めるボタンを押した指の音を混ぜない）。落とした分だけ短い
    trim = page.evaluate('H.eng._trim')
    cut = (trim or {}).get('head', 0) + (trim or {}).get('tail', 0)
    check(bool(trim) and abs(cut - 0.45) < 1e-9, f"頭と尻を落とす長さ（{trim}）")
    check(abs(a['duration'] - (el - cut)) < 0.25 and t['n'] == round(a['duration'] * sr),
          f"pcm の長さ（{t['n']} サンプル = {a['duration']:.2f}秒。録った {el:.2f}秒 − 落とした {cut:.2f}秒）")
    bd = a['bandDb']
    names = [b['name'] for b in page.evaluate('H.BANDS')]
    print('       bandDb: ' + ' '.join(f'{n}={v:.1f}' for n, v in zip(names, bd)))
    check(max(range(5), key=lambda i: bd[i]) == 1, '帯「太さ」が最大（110Hz）')
    check(abs(bd[1] - EXP_FUTOSA_DB) < 1.5, f'太さの大きさが wav と合う（{bd[1]:.2f} / 期待 {EXP_FUTOSA_DB:.2f}）')
    check(abs(bd[4] - EXP_ATTACK_DB) < 2.0, f'アタックの大きさが wav と合う（{bd[4]:.2f} / 期待 {EXP_ATTACK_DB:.2f}）')
    check(bd[0] < bd[1] - 30 and bd[2] < bd[1] - 30 and bd[3] < bd[1] - 30, '鳴っていない帯（土台・胴・芯）は 30dB 以上小さい')
    check(100 <= a['peakFreq'] <= 121, f"analysis.spectrum の山が 110Hz 付近（{a['peakFreq']:.1f}Hz）")
    check(a['clipRatio'] == 0, 'clipRatio = 0')

    # 4) 再生（全体 → 胴だけ → 止める）
    page.click('#play')
    check(bool(wait_js(page, "H.plays.some(p => p.playing && p.bandId === null && p.kind === 'band')", 5)), "play(take) で 'play' {playing:true}")
    page.click('#playband')
    ok = wait_js(page, "H.plays.some(p => p.playing && p.bandId === 'dou')", 10)
    check(bool(ok), "play(take,{bandId:'dou'}) で 'play' {playing:true, bandId:'dou'}")
    lp = page.evaluate('H.eng._lastPlay')
    check(lp is not None and lp['bandId'] == 'dou' and lp['gain'] > 1 and lp['peak'] <= 0.891,
          f"帯だけのときは音量を補い、ピークは割れない（gain={lp and round(lp['gain'], 2)}, peak={lp and round(lp['peak'], 3)}）")
    n_before = page.evaluate('H.plays.length')
    page.click('#stop')
    check(bool(wait_js(page, f"H.plays.length > {n_before} && H.plays[H.plays.length-1].playing === false", 3)), "stop() で 'play' {playing:false}")
    check(page.evaluate('H.playErr') is None, f"再生のエラーなし（{page.evaluate('H.playErr')}）")
    check(page.evaluate("H.tryCode(() => H.eng.play(H.take, { bandId: 'xxx' }))") == 'badband', '知らない bandId は code=badband')

    # 4b) 位置と範囲（offset・loop・position()）。H.take は約3秒のバンドの録音
    check(page.evaluate('H.pos()') is None, '鳴っていないとき position() は null')
    dur = page.evaluate('H.take.pcm.length / H.take.sampleRate')

    def play_at(opts, wait_band=None):
        n = page.evaluate('H.plays.length')
        page.evaluate(f'H.next = {opts}')
        page.click('#playat')
        ok_ = wait_js(page, f"H.plays.slice({n}).some(p => p.playing)", 10)
        return page.evaluate(f"H.plays.slice({n}).filter(p => p.playing).pop() || null") if ok_ else None

    for label, extra in (('全体', ''), ('帯だけ（太さ）', ", bandId: 'futosa'")):
        ev = play_at('{ offset: 1.2' + extra + ' }')
        check(ev is not None and abs(ev.get('offset', -1) - 1.2) < 1e-6 and abs(ev.get('duration', 0) - dur) < 1e-6 and ev.get('loop') is None
              and ev['kind'] == 'band' and ev['bandId'] == (None if not extra else 'futosa'),
              f"[{label}] offset 1.2秒から鳴り、'play' に duration・offset・loop が付く（{ev}）")
        p0 = page.evaluate('H.pos()'); time.sleep(0.5); p1 = page.evaluate('H.pos()')
        check(p0 is not None and 1.15 <= p0 <= 1.5 and p1 is not None and 0.3 <= p1 - p0 <= 0.75,
              f'[{label}] position() が offset から時間とともに進む（{p0} → {p1}）')
        check(page.evaluate('window.__audio.active') == 1, f"[{label}] 鳴っている音は1つ（{page.evaluate('window.__audio.active')}）")
        # くり返し：0.6〜1.4秒。offset が範囲の外（0）なら start から
        ev = play_at('{ offset: 0, loop: { start: 0.6, end: 1.4 }' + extra + ' }')
        check(ev is not None and ev.get('loop') == {'start': 0.6, 'end': 1.4} and abs(ev.get('offset', -1) - 0.6) < 1e-6,
              f"[{label}] loop つきでは 'play' に loop が付き、範囲の外の offset は start になる（{ev}）")
        lp = page.evaluate('H.eng._lastPlay')
        check(lp and lp.get('loop') == {'start': 0.6, 'end': 1.4}, f'[{label}] AudioBufferSourceNode の loopStart・loopEnd に渡した（{lp and lp.get("loop")}）')
        n_ev = page.evaluate('H.plays.length')
        samples = []
        t_end = time.time() + 2.2              # 範囲の長さ（0.8秒）と、録音の終わりまで（約1.8秒）より長く待つ
        while time.time() < t_end:
            samples.append(page.evaluate('H.pos()')); time.sleep(0.07)
        inside = all(x is not None and 0.6 - 1e-6 <= x <= 1.4 + 1e-6 for x in samples)
        wrapped = any(samples[i + 1] < samples[i] - 0.2 for i in range(len(samples) - 1))
        check(inside and wrapped, f'[{label}] end を過ぎると start へ折り返し、position() はいつも範囲の中（{min(samples):.2f}〜{max(samples):.2f}、折り返し {"あり" if wrapped else "なし"}）')
        check(page.evaluate(f'H.plays.length') == n_ev and page.evaluate('window.__audio.active') == 1,
              f"[{label}] 録音の終わりより長く待っても、止まらずに鳴り続けている（'play' の知らせなし・鳴っている音 {page.evaluate('window.__audio.active')}）")
        # play を呼び直すと、前の音は止まる（知らせなしで入れ替わる）
        started = page.evaluate('window.__audio.started')
        ev = play_at('{ offset: 2.0' + extra + ' }')
        time.sleep(0.15)
        check(ev is not None and page.evaluate('window.__audio.started') == started + 1 and page.evaluate('window.__audio.active') == 1,
              f"[{label}] play を呼び直すと前の音は止まり、鳴っているのは新しい音だけ（{page.evaluate('window.__audio.active')}）")
        p2 = page.evaluate('H.pos()')
        check(p2 is not None and 2.0 <= p2 <= 2.5, f'[{label}] 呼び直した音の位置（{p2}）')
    # 範囲が 0.5 秒未満ならくり返さない／範囲の外の offset は丸める
    ev = play_at('{ offset: 0.2, loop: { start: 1.0, end: 1.3 } }')
    check(ev is not None and ev.get('loop') is None and abs(ev['offset'] - 0.2) < 1e-6, f"0.5秒未満の範囲はくり返しなし（{ev}）")
    ev = play_at('{ offset: -5 }')
    check(ev is not None and ev['offset'] == 0, f"負の offset は 0 に丸める（{ev and ev['offset']}）")
    ev = play_at('{ offset: 2.5, loop: { start: 9, end: 0.5 } }')
    check(bool(ev and ev.get('loop') and ev['loop']['start'] == 0.5 and abs(ev['loop']['end'] - dur) < 1e-6 and abs(ev['offset'] - 2.5) < 1e-6),
          f"範囲は録音の長さに丸め、start と end の逆も直す（{ev and ev.get('loop')}）")
    page.click('#stop')
    time.sleep(0.15)
    check(page.evaluate('H.pos()') is None and page.evaluate('window.__audio.active') == 0, 'stop() で止まり、position() は null')
    # 4c) 聴き比べの音量（アンプの前）：gainDb で下げる／bandGainDb で帯の補う量を決める／bandInfo は play と同じ補う量
    ev = play_at('{ gainDb: -6 }')
    lp = page.evaluate('H.eng._lastPlay')
    check(ev is not None and lp and abs(lp['gain'] - 10 ** (-6 / 20)) < 1e-6 and abs(lp['gainDb'] + 6) < 1e-6, f"gainDb −6 で、全体の音は 0.5 倍で鳴る（gain={lp and round(lp['gain'], 4)}）")
    info = page.evaluate("H.eng.bandInfo(H.take, 'futosa')")
    ev = play_at("{ bandId: 'futosa' }")
    auto = page.evaluate('H.eng._lastPlay')['gain']
    check(info and abs(info['gain'] - auto) < 1e-9 and info['peak'] > 0, f"bandInfo の補う量は、play の補う量と同じ（{info and round(info['gain'], 3)} / {round(auto, 3)}）")
    ev = play_at("{ bandId: 'futosa', bandGainDb: 0, gainDb: -3 }")
    lp = page.evaluate('H.eng._lastPlay')
    want = min(1.0, 0.89 / info['peak']) * 10 ** (-3 / 20)        # 補わない（1倍。ただし割れない所まで）× gainDb −3
    check(ev is not None and abs(lp['gain'] - want) < 1e-3, f"bandGainDb 0・gainDb −3 なら、帯の音は補わず（割れない所まで）に −3dB（gain={round(lp['gain'], 4)} / 期待 {round(want, 4)}）")
    ev = play_at("{ bandId: 'futosa', bandGainDb: 60 }")
    lp = page.evaluate('H.eng._lastPlay')
    check(ev is not None and lp['peak'] <= 0.891 + 1e-6, f"bandGainDb を大きくしすぎても割れない（peak={round(lp['peak'], 3)}）")
    ev = play_at('{ gainDb: 40 }')
    lp = page.evaluate('H.eng._lastPlay')
    check(ev is not None and lp['peak'] <= 0.891 + 1e-6 and lp['gain'] >= 1, f"gainDb で上げるときも割れない所まで（peak={round(lp['peak'], 3)}）")
    page.click('#stop')
    time.sleep(0.1)
    # 準備中（帯の音を作っている間）に play を呼び直すと、前の分は鳴らない
    page.evaluate("H.next = { bandId: 'dou', offset: 0.5 }; document.getElementById('playat').click(); H.next = { bandId: 'shin', offset: 0.5, loop: { start: 0.5, end: 1.5 } }; document.getElementById('playat').click();")
    ok2 = wait_js(page, "H.plays.length && H.plays[H.plays.length-1].playing && H.plays[H.plays.length-1].bandId === 'shin'", 10)
    time.sleep(0.3)
    bands = page.evaluate("H.plays.slice(-3).map(p => p.bandId)")
    check(bool(ok2) and page.evaluate('window.__audio.active') == 1 and 'dou' not in bands, f"準備中に呼び直すと、前の帯（胴）は鳴らず、新しい帯（芯）だけ鳴る（{bands}）")
    page.click('#stop')

    # 5) 最後まで再生すると {playing:false} が流れる（短い録音で）
    page.evaluate("H.eng.startTake('solo')")
    time.sleep(0.6)
    page.evaluate("H.eng.stopTake().then(tk => { H.take = tk; })")
    wait_js(page, "H.take && H.take.kind === 'solo'")
    n_before = page.evaluate('H.plays.length')
    page.click('#play')
    check(bool(wait_js(page, f"H.plays.slice({n_before}).some(p => p.playing) && H.plays[H.plays.length-1].playing === false", 5)),
          "最後まで再生したら 'play' {playing:false}")

    # 6) 自動停止（確認のため MAX_TAKE_SEC を 1.5 秒に縮める。本番は 120）
    check(page.evaluate('H.eng.MAX_TAKE_SEC') == 120, 'MAX_TAKE_SEC は 120')
    page.evaluate("H.eng.MAX_TAKE_SEC = 1.5; H.eng.startTake('solo')")
    auto = wait_js(page, 'H.levels.some(x => x.autoStopped)', 5)
    check(bool(auto), "上限で自動停止し、'level' で {autoStopped:true} が流れる")
    check(page.evaluate('H.levels.filter(x => x.autoStopped).length') == 1, '{autoStopped:true} は一度だけ')
    t2 = page.evaluate('H.eng.stopTake().then(H.summary)')
    # 自動で止めた録音は、止めるボタンを押していないので頭だけ落とす（12/22）
    head = (page.evaluate('H.eng._trim') or {}).get('head', 0)
    check(abs(t2['a']['duration'] - (1.5 - head)) < 0.01, f"自動停止した録音の長さ = 上限 − 頭（{t2['a']['duration']:.3f}秒 / 期待 {1.5 - head:.3f}）")
    page.evaluate('H.eng.MAX_TAKE_SEC = 120')

    # 7) close
    page.evaluate('H.eng.close()')
    n = page.evaluate('H.levels.length')
    time.sleep(0.4)
    check(page.evaluate('H.levels.length') == n, "close() の後は 'level' が止まる")

    ctx.close()
    return errors


def main():
    import make_wav
    make_wav.main(WAV)   # 毎回作り直す（中身と期待値をずらさないため）
    httpd, port = serve()
    all_errors = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=[
                '--use-fake-ui-for-media-stream',
                '--use-fake-device-for-media-stream',
                f'--use-file-for-fake-audio-capture={WAV}',
            ])
            for mode in ('worklet', 'script'):
                errs = run_case(browser, port, mode)
                check(not errs, f'[{mode}] コンソールにエラーなし' + ('' if not errs else '：' + ' / '.join(errs[:5])))
                all_errors += errs
            browser.close()
    except Exception as e:  # noqa: BLE001
        fails.append(f'例外: {e!r}')
        print('  NG   例外: ' + repr(e))
    finally:
        httpd.shutdown()
    for n in notes:
        print('  memo ' + n)
    if fails:
        print(f'ENGINE BROWSER: NG（{len(fails)} 件）')
        sys.exit(1)
    print('ENGINE BROWSER: OK')


if __name__ == '__main__':
    sys.path.insert(0, HERE)
    main()
