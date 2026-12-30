"""處置雷達 data.json 輸出檢查。run_daily.sh 與 CI 自我測試共用（NO_DATE_CHECK=1 時不檢查是不是今天）。"""
import json, datetime, sys, os
d = json.load(open('/mnt/project-files/dispose/data/app/data.json'))
bad = []
for k in ('asof', 'events', 'jail'):
    if k not in d: bad.append(f'缺欄位 {k}')
if bad: print('FAIL', '；'.join(bad)); sys.exit(1)
# 2026-12-29 起預測停用：不再檢查風險股數與規則重播
if d.get('predict', True):
    if not d.get('replay', {}).get('passed'): bad.append('replay 沒通過')
    if len(d.get('risk', [])) < 50: bad.append(f"風險股只有 {len(d.get('risk', []))} 檔（<50）")
if len(d.get('events', [])) < 150: bad.append(f"新制事件只有 {len(d.get('events', []))} 筆（<150）")
old = {k: v for k, v in d.get('src_dates', {}).items() if v != d['asof']}
if old: bad.append(f"資料日期不一致 {old}（asof {d['asof']}）")
today = os.environ.get('DATA_DATE') or (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=8)).date().isoformat()
if not os.environ.get('NO_DATE_CHECK') and d['asof'] != today: bad.append(f"資料日 {d['asof']} 不是 {today}")
print('asof', d['asof'], 'risk', len(d['risk']), 'events', len(d['events']), 'jail', len(d['jail']))
if bad: print('FAIL', '；'.join(bad)); sys.exit(1)
print('OK')
