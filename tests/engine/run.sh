#!/usr/bin/env bash
# run.sh：音の部品の確認をまとめて走らせる。両方通れば「ENGINE GATE: PASS」。
# 1) node --test tests/engine/（合成した音で計算・持ち帰り・保存）
# 2) tests/engine/browser_test.py（Chromium・にせの音声入力で engine.js を通しで）
set -u
cd "$(dirname "$0")/../.."
ok=1

echo "== 1/2 node --test tests/engine/"
if node --test tests/engine/; then echo "NODE TESTS: OK"; else echo "NODE TESTS: NG"; ok=0; fi

echo "== 2/2 python3 tests/engine/browser_test.py"
if timeout 600 python3 tests/engine/browser_test.py; then :; else ok=0; fi

if [ "$ok" = 1 ]; then echo "ENGINE GATE: PASS"; exit 0; else echo "ENGINE GATE: FAIL"; exit 1; fi
