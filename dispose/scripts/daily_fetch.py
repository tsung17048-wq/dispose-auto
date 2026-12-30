"""Daily data refresh (runs in the cloud). TPEx via www + openapi, TWSE via openapi (www.twse is WAF-blocked from cloud).
Usage: python3 daily_fetch.py"""
import os, sys, json, time, datetime as dt, subprocess, requests
BASE = '/mnt/project-files/dispose'
DATA = f'{BASE}/data'; LIVE = f'{DATA}/live'; os.makedirs(LIVE, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}

def get(url, tries=3):
    for i in range(tries):
        try:
            r = requests.get(url, headers=UA, timeout=40)
            return r.json()
        except Exception as e:
            print('retry', url, e, flush=True); time.sleep(10)
    return None

# 1) TPEx history files (bulletins re-fetched for the current month; quotes for missing days)
env = dict(os.environ, SKIP_BULLETIN='')
subprocess.run([sys.executable, f'{BASE}/scripts/fetch_tpex.py', DATA, '--incremental'], check=False, env=env)

# 2) TWSE + TPEx openapi snapshots (today's lists)
eps = {
    'twse_notice': 'https://openapi.twse.com.tw/v1/announcement/notice',
    'twse_punish': 'https://openapi.twse.com.tw/v1/announcement/punish',
    'twse_notetrans': 'https://openapi.twse.com.tw/v1/announcement/notetrans',
    'twse_quotes': 'https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL',
    'twse_pe': 'https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL',
    'twse_sbl': 'https://openapi.twse.com.tw/v1/SBL/TWT96U',
    'twse_holiday': 'https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule',
    'tpex_note': 'https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_note',
    'tpex_warning': 'https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_information',
    'tpex_disposal_now': 'https://www.tpex.org.tw/openapi/v1/tpex_disposal_information',
    'tpex_pe': 'https://www.tpex.org.tw/openapi/v1/tpex_mainboard_peratio_analysis',
    'tpex_margin_mark': 'https://www.tpex.org.tw/openapi/v1/tpex_margin_trading_margin_mark',
}
for k, u in eps.items():
    j = get(u)
    if j is None: continue
    # date stamp: take from payload when present, else today
    d = None
    try:
        x = j[0]
        d = x.get('Date') or ''
        if len(d) == 7: d = str(int(d[:3]) + 1911) + d[3:]
    except Exception: pass
    if not d or len(d) != 8: d = (dt.date.fromisoformat(os.environ['DATA_DATE']) if os.environ.get('DATA_DATE') else dt.date.today()).strftime('%Y%m%d')
    json.dump(j, open(f'{LIVE}/{k}_{d}.json', 'w'), ensure_ascii=False)
    json.dump(j, open(f'{LIVE}/{k}_latest.json', 'w'), ensure_ascii=False)
    print(k, d, len(j), flush=True)
