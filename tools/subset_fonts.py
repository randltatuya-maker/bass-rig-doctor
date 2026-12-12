"""書体を、アプリの中で実際に使う字だけに絞る（仕上げのときに指示役が走らせる）。
元の全部入りは fonts/src/ に退避し、同じファイル名で絞ったものを fonts/ に置く。"""
import os, re, shutil, subprocess, sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = os.path.join(ROOT, "fonts", "src")
os.makedirs(SRC, exist_ok=True)
JP = ["zen-kaku-gothic-new-japanese-500-normal.woff2", "zen-kaku-gothic-new-japanese-900-normal.woff2"]
chars = set(chr(c) for c in range(0x20, 0x7F))
chars |= set("、。・「」（）＝：／〜→←↑↓…ー−–—％＋×°　！？＃＆")
chars |= set("０１２３４５６７８９")
# ひらがな・カタカナは全部入れる（利用者が打つ会場名にもある程度効くように）
chars |= set(chr(c) for c in range(0x3041, 0x3097)) | set(chr(c) for c in range(0x30A1, 0x30FD))
for base, _, files in os.walk(ROOT):
    if any(x in base for x in ("node_modules", "/ref", "/tests", "/fonts", "/tools", "/.git")):
        continue
    for f in files:
        if f.endswith((".html", ".js", ".mjs", ".css", ".webmanifest")) and "vendor" not in base:
            chars |= set(open(os.path.join(base, f), encoding="utf-8").read())
chars = "".join(sorted(c for c in chars if c >= " "))
open(os.path.join(ROOT, "fonts", "chars.txt"), "w", encoding="utf-8").write(chars)
for f in JP:
    src = os.path.join(SRC, f)
    if not os.path.exists(src):
        shutil.copy(os.path.join(ROOT, "fonts", f), src)
    out = os.path.join(ROOT, "fonts", f)
    subprocess.run([sys.executable, "-m", "fontTools.subset", src, "--text-file=" + os.path.join(ROOT, "fonts", "chars.txt"),
                    "--flavor=woff2", "--layout-features=*", "--output-file=" + out], check=True)
    print(f, os.path.getsize(src), "->", os.path.getsize(out))
print("字の数", len(chars))
