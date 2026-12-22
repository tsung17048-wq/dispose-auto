#!/bin/bash
# 改程式後的自我測試（不抓網路、不存回 repo）：用 repo 裡現有資料重跑重建、重播、產出與檢查，
# 確保晚上的正式更新不會因為程式或檢查改壞而失敗。
set -euo pipefail
export NO_DATE_CHECK=1
python3 -m pip install -q pandas numpy requests >/dev/null
echo "[1] 重建 SQLite";        python3 dispose/engine/ledger.py db
echo "[2] 規則重播";           python3 dispose/engine/replay_test.py | tail -3
echo "[3] 產生雷達 data.json"; python3 dispose/engine/build_app.py 2>&1 | grep -vi warn | tail -3
echo "[4] 雷達輸出檢查";       python3 dispose/scripts/check_output.py
echo "[5] 配對統計";           node dispose_pairs/scripts/build.js
echo "[6] 配對輸出檢查";       python3 dispose_pairs/scripts/check_output.py
echo "[7] 組網頁";             bash ci/build_site.sh
for f in _site/radar/index.html _site/radar/data.json _site/pairs/index.html _site/pairs/data.json; do [ -s $f ] || { echo "FAIL 缺 $f"; exit 1; }; done
echo "SELFTEST OK"
