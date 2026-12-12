# 客席チェック（BASS RIG DOCTOR）

ライブのリハで客席にスマホを置き、**ベース単体**と**バンド全体**を1回ずつ録って、帯ごとにベースが埋もれているかを比べる道具です。数値で「正解」は出しません。帯ごとに「前に出ている／混ざっている／埋もれている」を示し、その帯だけを聴いて、耳で決めます。

- 開く：https://randltatuya-maker.github.io/bass-rig-doctor/ （スマホの Chrome で。まず Android 向け）
- 録音と記録は、使った端末の中だけに残ります。外へは送りません。
- 一度開いたあとは、通信なしでも動きます。

## 使い方
1. 客席にスマホを置く（画面はつけたまま、マイクをステージに向ける）
2. 「ベース単体を録る」→ 10秒くらい、いつもの音量で弾く →「止める」
3. 「バンド全体を録る」→ 1コーラスくらい合わせる →「止める」
4. 結果を見て、気になる帯を選び「◯◯だけ聴く」で確かめる
5. 設定を変えたら、もう一度バンドで録って比べる

帯の区切りと判定の境目は仮の値です（`js/analysis.js` にまとめてあります）。

## 中身
ビルドのいらない静的ファイルです（HTML・CSS・JavaScript の ES modules）。

| 場所 | 役割 |
|---|---|
| `index.html`、`css/`、`js/` | アプリ本体 |
| `js/analysis.js` | 計算（帯ごとの比べ方、しきい値） |
| `js/engine.js` | マイクの取り込みと再生 |
| `js/ui.js`、`js/motion.js` | 画面と動き |
| `sw.js` | 通信なしで動かすための控え（`tools/make_sw.py` が作る） |
| `fonts/` | 使う字だけに絞った書体（元は `fonts/src/`） |
| `tests/`、`check.sh` | 確認用の試験 |
| `docs/` | 部品どうしの約束（API.md）と見た目の決まり（DESIGN.md） |

## 確認のしかた
Node.js 22 以上、Python 3、Playwright（Chromium）、fontTools、brotli が要ります。

```
./check.sh
```

最後に `GATE: PASS` が出れば合格です。

## ライセンス
- 書体：Zen Kaku Gothic New、Big Shoulders（どちらも SIL Open Font License。`fonts/LICENSE-*.txt`）
- QR コード：qrcode-generator（MIT License。`js/vendor/qrcode.mjs` の先頭に表示）
