"""官方當沖成交統計（第十三款用），上市＋上櫃逐日存檔。
- 上市：證交所 rwd/zh/dayTrading/TWTB4U → data/daytrade/twse_YYYYMMDD.json
- 上櫃：櫃買中心 www/zh-tw/intraday/stat → data/daytrade/tpex_YYYYMMDD.json
數字由券商申報，T+2 才是最終值，所以最近 3 個交易日每次都重抓；更舊的已存日期跳過。
用法：python3 fetch_daytrade.py [起日 YYYYMMDD] [--market twse|tpex]（預設補最近 14 個日曆日）"""
import os, sys, json, time, datetime as dt, requests
DATA = os.environ.get('DISPOSE_DATA', '/mnt/project-files/dispose/data')
OUT = os.path.join(DATA, 'daytrade'); os.makedirs(OUT, exist_ok=True)
BUDGET = 1500   # 秒；最多抓 25 分鐘，先把抓到的存好
UA = {'User-Agent': 'Mozilla/5.0'}
URL = {'twse': lambda d: f'https://www.twse.com.tw/rwd/zh/dayTrading/TWTB4U?date={d:%Y%m%d}&selectType=All&response=json',
       'tpex': lambda d: f'https://www.tpex.org.tw/www/zh-tw/intraday/stat?date={d:%Y/%m/%d}&type=Daily&response=json'}


def is_open(mkt, d):
    """有官方行情檔＝有開盤。"""
    f = f'twse_raw/mi_{d:%Y%m%d}.json' if mkt == 'twse' else f'tpex_raw/q_{d:%Y%m%d}.json'
    f = os.path.join(DATA, f)
    return os.path.exists(f) and os.path.getsize(f) > 2000


def fetch(mkt, d):
    """回傳整理後的資料；官方還沒公布回傳 None；連不上（含被 WAF 擋）丟例外。"""
    for t in range(3):
        try:
            j = requests.get(URL[mkt](d), headers=UA, timeout=40).json(); break
        except Exception as e:
            print('retry', mkt, d, type(e).__name__, flush=True); time.sleep(20 * (t + 1))
    else: raise RuntimeError(f'{mkt} {d} 抓不到')
    if j.get('date') and j['date'] != d.strftime('%Y%m%d'): return None   # 回的不是要的那天，不收
    for tb in j.get('tables', []):
        if '證券代號' in tb.get('fields', []) and tb.get('data'):
            rows = [[str(c).strip() for c in r] for r in tb['data']]
            if sum(float(r[3].replace(',', '') or 0) for r in rows) <= 0: return None   # 名單出了、成交量還沒彙整
            return dict(date=d.strftime('%Y%m%d'), fields=tb['fields'], data=rows)
    return None


def main():
    a = sys.argv[1:]; only = None
    if '--market' in a: i = a.index('--market'); only = a[i + 1]; del a[i:i + 2]
    today = (dt.date.fromisoformat(os.environ['DATA_DATE']) if os.environ.get('DATA_DATE') else dt.date.today()); t0 = time.time()
    start = dt.datetime.strptime(a[0], '%Y%m%d').date() if a else today - dt.timedelta(days=14)
    failed = []
    for mkt in ([only] if only else ['twse', 'tpex']):
        days = [start + dt.timedelta(days=i) for i in range((today - start).days + 1)]
        days = [d for d in days if is_open(mkt, d)]
        n = 0; pend = []
        miss = 0
        for d in reversed(days):   # 新的先抓：就算後面被擋，明天的名單也算得出來
            f = os.path.join(OUT, f'{mkt}_{d:%Y%m%d}.json')
            if os.path.exists(f) and d not in days[-3:]: continue
            if time.time() - t0 > BUDGET: print(mkt, '時間到，剩下的舊資料下次再補', flush=True); break
            try: r = fetch(mkt, d)
            except RuntimeError as e: 
                print(e, flush=True); failed.append((mkt, str(d))); miss += 1
                if miss >= 2: print(mkt, '連續被擋，這次先停，下次再補', flush=True); break
                continue
            miss = 0
            if r is None: pend.append(str(d))
            else:
                json.dump(r, open(f + '.tmp', 'w'), ensure_ascii=False); os.replace(f + '.tmp', f); n += 1
            time.sleep(5 if mkt == 'twse' else 2)   # 太快會被 WAF 擋
        print(mkt, '當沖存檔', n, '天；尚未公布', pend, flush=True)
    if failed: print('daytrade FAILED', failed, flush=True); sys.exit(1)


if __name__ == '__main__': main()
