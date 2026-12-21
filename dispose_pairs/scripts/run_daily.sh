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
timeout 600 node $B/scripts/build.js || restore "build.js"
python3 - <<'PY' || restore "輸出檢查"
import json, datetime, sys
d = json.load(open('/mnt/project-files/dispose_pairs/data/data.json'))
today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
bad = []
if len(d['R']) < 1500: bad.append(f"股票數 {len(d['R'])} < 1500")
if len(d['ssf']) < 200: bad.append(f"股期標的 {len(d['ssf'])} < 200")
ev = json.load(open('/mnt/project-files/dispose_pairs/data/evrows.json'))['evrows']
if len(ev) < 100: bad.append(f"可配對事件 {len(ev)} < 100")
for k in ('asof', 'fut_asof'):
    if d[k] != today: bad.append(f"{k}={d[k]} 不是今天 {today}")
print('檢查:', 'OK' if not bad else bad)
sys.exit(1 if bad else 0)
PY
echo "ALL OK"
