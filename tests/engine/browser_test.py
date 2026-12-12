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
    check(2.6 <= a['duration'] <= 3.4 and t['n'] == round(a['duration'] * sr), f"pcm の長さ（{t['n']} サンプル = {a['duration']:.2f}秒）")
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
    check(abs(t2['a']['duration'] - 1.5) < 0.01, f"自動停止した録音の長さ = 上限（{t2['a']['duration']:.3f}秒）")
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
