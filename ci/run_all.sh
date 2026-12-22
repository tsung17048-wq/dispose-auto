#!/bin/bash
# 依序跑處置雷達、配對儀表板的每日更新。
# - 休市日略過，不算失敗。
# - 今天兩個都已成功過（例如 20:13 那次成功，21:43 補跑那次）就直接略過。
# - 結果寫進 status/last_run.json，網頁會讀它：失敗時頁面頂端顯示紅條，不會默默顯示舊資料。
set -uo pipefail
mkdir -p status
out=${GITHUB_OUTPUT:-/dev/null}
TODAY=$(date +%F); D=$(date +%Y%m%d); NOW=$(date '+%F %H:%M')
asof(){ python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('asof',''))" "$1" 2>/dev/null; }
status(){  # status radar pairs note
  python3 - "$@" <<'PY'
import json, sys, os
r, p, note = sys.argv[1:4]
f = 'status/last_run.json'
try: s = json.load(open(f))
except Exception: s = {}
s.update(run_at=os.environ['NOW'], radar=r, pairs=p, note=note,
         radar_asof=os.popen("python3 -c \"import json;print(json.load(open('dispose/data/app/data.json'))['asof'])\"").read().strip(),
         pairs_asof=os.popen("python3 -c \"import json;print(json.load(open('dispose_pairs/data/data.json'))['asof'])\"").read().strip())
if r == 'ok': s['radar_ok_at'] = os.environ['NOW']
if p == 'ok': s['pairs_ok_at'] = os.environ['NOW']
json.dump(s, open(f, 'w'), ensure_ascii=False, indent=1)
PY
}
export NOW

if [ "$(asof dispose/data/app/data.json)" = "$TODAY" ] && [ "$(asof dispose_pairs/data/data.json)" = "$TODAY" ] \
   && grep -q '"radar": "ok"' status/last_run.json 2>/dev/null && grep -q '"pairs": "ok"' status/last_run.json; then
  echo "今天兩個都已更新成功，略過。"; echo "publish=no" >> $out; echo "result=done" >> $out; exit 0
fi

# 休市判斷：晚上 8 點證交所當天行情早就出了；明確回「沒有資料」＝今天沒開盤。
for i in 1 2 3 4; do
  r=$(curl -sS -A "Mozilla/5.0" --max-time 40 "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date=$D&type=IND&response=json" || true)
  case "$r" in
    *'"stat":"OK"'*) break ;;
    *'沒有符合條件'*) echo "今天 $D 證交所沒有行情（休市），略過。"; echo "publish=no" >> $out; echo "result=holiday" >> $out; exit 0 ;;
  esac
  echo "證交所回應異常，60 秒後重試（$i）"; sleep 60
done

bash dispose/scripts/run_daily.sh 2>&1 | tee /tmp/radar.log; r1=${PIPESTATUS[0]}
[ -f dispose/data/dispose.db ] || python3 dispose/engine/ledger.py db || true
bash dispose_pairs/scripts/run_daily.sh 2>&1 | tee /tmp/pairs.log; r2=${PIPESTATUS[0]}

R=$([ $r1 -eq 0 ] && echo ok || echo fail); P=$([ $r2 -eq 0 ] && echo ok || echo fail)
note=""
[ $R = fail ] && note="處置雷達：$(grep -E '^FAIL' /tmp/radar.log | tail -1)"
[ $P = fail ] && note="$note 配對儀表板：$(grep -E '^FAIL|檢查:' /tmp/pairs.log | tail -1)"
status $R $P "$note"
{ echo "== 處置雷達 $R"; tail -25 /tmp/radar.log; echo; echo "== 配對儀表板 $P"; tail -25 /tmp/pairs.log; } > /tmp/fail_summary.txt
echo "RADAR=$R PAIRS=$P"
# 不管成功失敗都發布：成功的換新資料，失敗的保留上一版資料＋頁面顯示紅條
echo "publish=yes" >> $out; echo "result=$R/$P" >> $out
[ $R = ok ] && [ $P = ok ]
