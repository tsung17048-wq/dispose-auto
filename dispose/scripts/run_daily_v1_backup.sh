#!/bin/bash
# 每日更新處置雷達資料：抓資料 → 算預測與統計 → 產生 data/app/data.json
set -u
cd /tmp
B=/mnt/project-files/dispose
python3 -m pip install -q pandas numpy requests >/dev/null 2>&1
timeout 1500 python3 $B/scripts/daily_fetch.py > /tmp/daily_fetch.log 2>&1; echo "fetch exit $?"
timeout 900 python3 $B/scripts/fetch_finmind_twse.py > /tmp/finmind.log 2>&1; tail -1 /tmp/finmind.log
timeout 900 python3 $B/engine/bt_threshold.py > /tmp/bt.log 2>&1 || true
timeout 900 python3 $B/engine/build_app.py 2>&1 | grep -v -i warn | head -3
tail -5 /tmp/daily_fetch.log
