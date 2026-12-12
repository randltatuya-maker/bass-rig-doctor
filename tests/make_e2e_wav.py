"""通しの確認用の、にせのマイク入力（48kHz・30秒）。前半14秒＝ベース単体、後半16秒＝バンド全体（同じベース＋ほかの楽器）。
判定がしきい値から十分離れるように作る（胴は大きく埋もれ、芯とアタックは混ざる、土台と太さは前）。"""
import math, struct, sys, wave, random
sr, total, split = 48000, 30, 14
rnd = random.Random(7)
notes = [41.2, 55.0, 61.74, 73.42, 55.0, 49.0, 41.2, 82.41]
def bass(t):
    i = int(t / 0.5) % len(notes); f = notes[i]; tt = t - int(t / 0.5) * 0.5
    env = min(1.0, tt / 0.01) * math.exp(-tt * 2.2)
    v = 0.0
    for h, a in ((1, 1.0), (2, 0.6), (3, 0.28), (4, 0.16), (6, 0.08), (8, 0.05), (12, 0.03), (20, 0.02)):
        v += a * math.sin(2 * math.pi * f * h * t)
    return 0.16 * env * v
others = [(180, 0.30), (205, 0.28), (233, 0.30), (262, 0.26), (294, 0.24), (415, 0.034), (523, 0.031), (660, 0.028), (1100, 0.0085), (1650, 0.007), (2100, 0.0056)]
ph = [rnd.random() * 6.28 for _ in others]
def band_extra(t):
    trem = 0.75 + 0.25 * math.sin(2 * math.pi * 3.1 * t)
    return trem * sum(a * math.sin(2 * math.pi * f * t + p) for (f, a), p in zip(others, ph)) * 0.5
out = sys.argv[1]
with wave.open(out, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
    buf = bytearray()
    for n in range(sr * total):
        t = n / sr
        v = bass(t) + (band_extra(t) if t >= split else 0.0)
        buf += struct.pack("<h", int(max(-0.98, min(0.98, v)) * 32767))
    w.writeframes(bytes(buf))
print("wrote", out)
