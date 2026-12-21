#!/bin/bash
# 依序跑處置雷達、配對儀表板的每日更新（程式與原本 Claude 排程用的完全一樣）。
# 休市日（資料日不是今天）視為正常略過，不算失敗、不發布。
set -uo pipefail
out=${GITHUB_OUTPUT:-/dev/null}
holiday(){ grep -q "不是今天" "$1" && ! grep -E "^FAIL" "$1" | grep -vq "不是今天"; }

bash dispose/scripts/run_daily.sh 2>&1 | tee /tmp/radar.log; r1=${PIPESTATUS[0]}
if [ $r1 -ne 0 ] && holiday /tmp/radar.log; then
  echo "今天看起來休市（資料日不是今天），略過。"; echo "publish=no" >> $out; exit 0
fi
[ -f dispose/data/dispose.db ] || python3 dispose/engine/ledger.py db || true

bash dispose_pairs/scripts/run_daily.sh 2>&1 | tee /tmp/pairs.log; r2=${PIPESTATUS[0]}

if [ $r1 -eq 0 ] || [ $r2 -eq 0 ]; then echo "publish=yes" >> $out; else echo "publish=no" >> $out; fi
[ $r1 -eq 0 ] && echo "RADAR=OK" || echo "RADAR=FAIL"
[ $r2 -eq 0 ] && echo "PAIRS=OK" || echo "PAIRS=FAIL"
# 任一個失敗就讓這次執行顯示紅色（GitHub 會寄信通知），但成功的那個照樣發布
[ $r1 -eq 0 ] && [ $r2 -eq 0 ]
