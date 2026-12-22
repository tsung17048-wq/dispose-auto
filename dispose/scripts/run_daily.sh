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
echo "[對帳] 用今天的官方公告對帳昨晚的預測"
timeout 600 python3 $B/engine/ledger.py reconcile || echo "WARN: 對帳失敗（不擋發布）"
timeout 120 python3 $B/engine/ledger.py summary || echo "WARN: 對帳摘要失敗"

echo "[2/5] 原始資料稽核"
timeout 600 python3 $B/engine/audit.py > /tmp/audit.log 2>&1 || { tail -20 /tmp/audit.log; fail "audit.py"; }
tail -3 /tmp/audit.log

echo "[3/5] 規則重播（8/10 起每天的官方注意與處置）"
timeout 900 python3 $B/engine/replay_test.py > /tmp/replay.log 2>&1 || { tail -30 /tmp/replay.log; fail "replay_test.py 沒通過"; }
tail -5 /tmp/replay.log

timeout 300 python3 $B/engine/daytrade.py replay > /tmp/daytrade_replay.log 2>&1 || echo "WARN: 第十三款重播失敗（不擋發布）"

echo "[4/5] 產生 data.json"
J=$B/data/app/data.json
cp -f $J /tmp/data.json.prev 2>/dev/null || true
restore(){ cp -f /tmp/data.json.prev $J 2>/dev/null || true; fail "$1（data.json 已還原成上一版）"; }
timeout 900 python3 $B/engine/build_app.py > /tmp/build.log 2>&1 || { tail -20 /tmp/build.log; restore "build_app.py"; }
grep -v -i warn /tmp/build.log | tail -3

echo "[5/5] 檢查輸出"
python3 - <<'PY' || restore "輸出檢查"
import json, datetime, sys
d = json.load(open('/mnt/project-files/dispose/data/app/data.json'))
bad = []
if not d.get('replay', {}).get('passed'): bad.append('replay 沒通過')
if len(d.get('risk', [])) < 50: bad.append(f"風險股只有 {len(d.get('risk', []))} 檔（<50）")
if len(d.get('events', [])) < 150: bad.append(f"新制事件只有 {len(d.get('events', []))} 筆（<150）")
old = {k: v for k, v in d.get('src_dates', {}).items() if v != d['asof']}
if old: bad.append(f"資料日期不一致 {old}（asof {d['asof']}）")
today = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=8)).date().isoformat()
if d['asof'] != today: bad.append(f"資料日 {d['asof']} 不是今天 {today}（休市日可忽略）")
print('asof', d['asof'], 'risk', len(d['risk']), 'events', len(d['events']), 'jail', len(d['jail']))
if bad:
    print('FAIL', '；'.join(bad)); sys.exit(1)
print('OK')
PY
echo "[存證] 今晚的預測"
timeout 300 python3 $B/engine/ledger.py snapshot || restore "預測存證"
timeout 300 python3 $B/engine/ledger.py ots_retry || echo "WARN: 時間戳記補打失敗（不擋發布）"
timeout 600 python3 $B/engine/ledger.py db || echo "WARN: SQLite 重建檢查沒過"
echo "ALL OK"
