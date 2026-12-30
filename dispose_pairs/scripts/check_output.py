"""配對儀表板輸出檢查。run_daily.sh 與 CI 自我測試共用（NO_DATE_CHECK=1 時不檢查是不是今天）。"""
import json, datetime, sys, os
B = '/mnt/project-files/dispose_pairs/data'
bad = []
try:
    d = json.load(open(f'{B}/data.json'))
    ev = json.load(open(f'{B}/evrows.json'))['evrows']
    R, ssf = d['R'], d['ssf']; asof = {k: d[k] for k in ('asof', 'fut_asof')}
except Exception as e:
    print('FAIL 輸出格式不對：', repr(e)); sys.exit(1)
today = os.environ.get('DATA_DATE') or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()
if len(R) < 1500: bad.append(f"股票數 {len(R)} < 1500")
if len(ssf) < 200: bad.append(f"股期標的 {len(ssf)} < 200")
if len(ev) < 100: bad.append(f"可配對事件 {len(ev)} < 100")
if not os.environ.get('NO_DATE_CHECK'):
    for k, v in asof.items():
        if v != today: bad.append(f"{k}={v} 不是 {today}")
print('檢查:', 'OK' if not bad else bad, asof)
sys.exit(1 if bad else 0)
