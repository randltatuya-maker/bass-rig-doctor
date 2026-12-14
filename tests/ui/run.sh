#!/usr/bin/env bash
# 画面の確認（UI GATE）と動きの確認（MOTION GATE）と置き方の絵の確認（ILLUST GATE）。使い方: bash tests/ui/run.sh
# アンプの前の画面の確認（AMP UI GATE）は、ui_test.py が撮り直したスクリーンショットを消したあとに走らせる
set -u
cd "$(dirname "$0")/../.."
python3 tests/ui/ui_test.py || exit 1
python3 tests/ui/amp_test.py || exit 1
python3 tests/ui/motion_test.py || exit 1
# 置き方の絵・録音の始まりと終わりの幕・目的の一言・置く前の画面の収まり（ILLUST GATE。12/14 の追加）
python3 tests/ui/illust_test.py || exit 1
# 結果の画面の帯の左の「戻る」ボタン（BACK GATE。12/15 の追加）
python3 tests/ui/back_test.py
