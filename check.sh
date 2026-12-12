#!/usr/bin/env bash
# check.sh：「完了」の定義はこれだけ
set -euo pipefail   # 途中のどれかが落ちたら、ここで止まる（| tail で見逃さない）
cd "$(dirname "$0")"
python3 tools/subset_fonts.py | tail -1   # 画面の文字が増えたら、書体に入れる字も増やす
python3 tools/make_sw.py
python3 tests/make_e2e_wav.py tests/e2e-input-48k.wav > /dev/null   # 通しの確認に使う、にせのマイク入力
# 落ちたときは中身が見えるように、出力を /tmp に残して終わりの方を出す
run() { local name=$1; shift; if "$@" > "/tmp/brd-check-$name.log" 2>&1; then tail -"${TAILN:-3}" "/tmp/brd-check-$name.log"; else tail -60 "/tmp/brd-check-$name.log"; echo "CHECK FAILED: $name（全文は /tmp/brd-check-$name.log）"; exit 1; fi; }
run engine bash tests/engine/run.sh
run ui bash tests/ui/run.sh
TAILN=60 run e2e python3 tests/e2e_test.py
echo "GATE: PASS"
