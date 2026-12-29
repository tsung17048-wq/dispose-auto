#!/bin/bash
# 每日更新處置雷達資料：抓資料 → 稽核 → 規則重播 → 產生 data/app/data.json → 檢查
# 任何一步失敗就以非 0 結束；排程任務看到非 0 就不發布（頁面保留前一天的版本）。
set -euo pipefail
cd /tmp
B=/mnt/project-files/dispose
fail(){ echo "FAIL: $*"; exit 1; }
python3 -m pip install -q pandas numpy requests opentimestamps-client >/dev/null 2>&1 || fail "pip"

echo "[1/5] 抓資料"
timeout 1500 python3 $B/scripts/daily_fetch.py > /tmp/daily_fetch.log 2>&1 || { tail -20 /tmp/daily_fetch.log; fail "daily_fetch.py"; }
tail -3 /tmp/daily_fetch.log
# 上市行情補抓（FinMind 免費額度不穩，失敗只警告；上市當日行情另有 openapi 快照）
timeout 1200 python3 $B/scripts/fetch_twse_official.py > /tmp/twse_official.log 2>&1 || { tail -5 /tmp/twse_official.log; fail "fetch_twse_official.py（證交所官方行情/注意）"; }
tail -2 /tmp/twse_official.log
# 當沖統計（第十三款）：官方多半晚一點才公布，沒抓到只警告，由 daytrade.yml 晚上與隔天早上補
timeout 900 python3 $B/scripts/fetch_daytrade.py > /tmp/daytrade.log 2>&1 || echo "WARN: 當沖統計這次沒抓齊（稍後會補）"
tail -2 /tmp/daytrade.log
# FinMind 只拿來比對，不入庫（2026-12-21 用戶規則）
timeout 600 python3 $B/scripts/compare_finmind.py > /tmp/finmind_cmp.log 2>&1 || echo "WARN: FinMind 比對失敗（不擋發布）"

timeout 300 python3 $B/engine/ledger.py archive || fail "原始檔存檔"
# 2026-12-29 起預測停用：不再對帳昨晚的預測（ledger.py reconcile/summary）

echo "[2/5] 原始資料稽核"
timeout 600 python3 $B/engine/audit.py > /tmp/audit.log 2>&1 || { tail -20 /tmp/audit.log; fail "audit.py"; }
tail -3 /tmp/audit.log

# 2026-12-29 起預測停用：規則重播（replay_test.py）、第十三款重播不再跑

echo "[4/5] 產生 data.json"
J=$B/data/app/data.json
cp -f $J /tmp/data.json.prev 2>/dev/null || true
restore(){ cp -f /tmp/data.json.prev $J 2>/dev/null || true; fail "$1（data.json 已還原成上一版）"; }
timeout 900 python3 $B/engine/build_app.py > /tmp/build.log 2>&1 || { tail -20 /tmp/build.log; restore "build_app.py"; }
grep -v -i warn /tmp/build.log | tail -3

echo "[5/5] 檢查輸出"
python3 $B/scripts/check_output.py || restore "輸出檢查"
# 2026-12-29 起預測停用：不再存證今晚的預測（ledger.py snapshot/ots_retry）
timeout 600 python3 $B/engine/ledger.py db || echo "WARN: SQLite 重建檢查沒過"
echo "ALL OK"
