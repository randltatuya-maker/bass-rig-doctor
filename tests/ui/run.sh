#!/usr/bin/env bash
# 画面の確認（UI GATE）と動きの確認（MOTION GATE）。使い方: bash tests/ui/run.sh
set -u
cd "$(dirname "$0")/../.."
python3 tests/ui/ui_test.py || exit 1
python3 tests/ui/motion_test.py
