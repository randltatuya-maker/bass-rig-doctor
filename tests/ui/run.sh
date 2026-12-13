#!/usr/bin/env bash
# 画面の確認（UI GATE）と動きの確認（MOTION GATE）。使い方: bash tests/ui/run.sh
# アンプの前の画面の確認（AMP UI GATE）は、ui_test.py が撮り直したスクリーンショットを消したあとに走らせる
set -u
cd "$(dirname "$0")/../.."
python3 tests/ui/ui_test.py || exit 1
python3 tests/ui/amp_test.py || exit 1
python3 tests/ui/motion_test.py
