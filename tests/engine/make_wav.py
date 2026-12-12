"""browser_test.py が使う、にせのマイク入力の wav を作る（48kHz・16bit・モノラル）。
中身：110Hz の正弦波（振幅 0.3）＋ 1000Hz の正弦波（振幅 0.03、20dB 小さい）。
20秒ちょうど（どちらも整数周期）。"""
import math
import struct
import sys
import wave

SR = 48000
SEC = 20   # Chrome のにせの入力は、繰り返しのつなぎ目で数ミリ秒ぶん音が乱れる。測る間につなぎ目をまたがない長さにする
A1, F1 = 0.3, 110.0
A2, F2 = 0.03, 1000.0


def main(path):
    n = SR * SEC
    frames = bytearray()
    for i in range(n):
        t = i / SR
        v = A1 * math.sin(2 * math.pi * F1 * t) + A2 * math.sin(2 * math.pi * F2 * t)
        frames += struct.pack('<h', int(round(max(-1.0, min(1.0, v)) * 32767)))
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(bytes(frames))


if __name__ == '__main__':
    main(sys.argv[1])
