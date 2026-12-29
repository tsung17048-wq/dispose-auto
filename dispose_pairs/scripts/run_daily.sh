#!/bin/bash
# 處置配對儀表板每日更新：抓官方資料 → 算統計 → 檢查。成功印 ALL OK，失敗印 FAIL 並 exit 1（不發布）。
set -euo pipefail
B=/mnt/project-files/dispose_pairs
fail(){ echo "FAIL: $*"; exit 1; }
python3 -m pip install -q requests >/dev/null 2>&1 || true
cp -f $B/data/data.json /tmp/pairs_data.prev 2>/dev/null || true
restore(){ cp -f /tmp/pairs_data.prev $B/data/data.json 2>/dev/null || true; fail "$1（data.json 已還原）"; }
timeout 1500 python3 $B/scripts/daily_pairs.py > /tmp/pairs_fetch.log 2>&1 || { tail -20 /tmp/pairs_fetch.log; fail "daily_pairs.py"; }
tail -1 /tmp/pairs_fetch.log
timeout 600 python3 $B/scripts/fetch_ic.py || echo "WARN: 產業價值鏈沒更新（沿用舊檔）"
timeout 600 node $B/scripts/build.js || restore "build.js"
python3 $B/scripts/check_output.py || restore "輸出檢查"
echo "ALL OK"
