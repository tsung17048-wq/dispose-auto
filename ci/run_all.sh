#!/bin/bash
# 依序跑處置雷達、配對儀表板的每日更新（程式與原本 Claude 排程用的完全一樣）。
# 休市日略過，不算失敗、不發布。
set -uo pipefail
out=${GITHUB_OUTPUT:-/dev/null}

# 休市判斷：晚上 8 點證交所當天全市場行情（MI_INDEX）早就出了；查不到＝今天沒開盤，整個略過。
D=$(date +%Y%m%d)
for i in 1 2 3 4; do
  r=$(curl -sS -A "Mozilla/5.0" --max-time 40 "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date=$D&type=IND&response=json" || true)
  case "$r" in
    *'"stat":"OK"'*) break ;;
    *'沒有符合條件'*) echo "今天 $D 證交所沒有行情（休市），略過。"; echo "publish=no" >> $out; exit 0 ;;
  esac
  echo "證交所回應異常，60 秒後重試（$i）"; sleep 60
done

bash dispose/scripts/run_daily.sh 2>&1 | tee /tmp/radar.log; r1=${PIPESTATUS[0]}
[ -f dispose/data/dispose.db ] || python3 dispose/engine/ledger.py db || true

bash dispose_pairs/scripts/run_daily.sh 2>&1 | tee /tmp/pairs.log; r2=${PIPESTATUS[0]}

if [ $r1 -eq 0 ] || [ $r2 -eq 0 ]; then echo "publish=yes" >> $out; else echo "publish=no" >> $out; fi
[ $r1 -eq 0 ] && echo "RADAR=OK" || echo "RADAR=FAIL"
[ $r2 -eq 0 ] && echo "PAIRS=OK" || echo "PAIRS=FAIL"
# 任一個失敗就讓這次執行顯示紅色（GitHub 會寄信通知），但成功的那個照樣發布
[ $r1 -eq 0 ] && [ $r2 -eq 0 ]
