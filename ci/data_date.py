"""印出這次更新的資料日（最近一個交易日，YYYY-MM-DD）。台北 18:00 前跑＝補前一天的，從昨天往回找。
休市判斷：證交所 MI_INDEX 回「沒有符合條件」，或 stat OK 但指數表是空的（12/25 就是這樣）。"""
import sys, time, json, datetime as dt, urllib.request

def ask(d, tries=4):
    u = f'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={d:%Y%m%d}&type=IND&response=json'
    for t in range(tries):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=40))
        except Exception as e:
            print('證交所回應異常，60 秒後重試', d, e, file=sys.stderr)
            if t < tries - 1: time.sleep(60)
    raise SystemExit(1)

def is_open(j): return j.get('stat') == 'OK' and any(t.get('data') for t in j.get('tables') or [])

def find(now, ask=ask):
    d = now.date() - dt.timedelta(days=now.hour < 18)
    for _ in range(20):
        if d.weekday() < 5:
            if is_open(ask(d)): return d
            time.sleep(3)
        d -= dt.timedelta(days=1)
    raise SystemExit(1)

if __name__ == '__main__':
    print(find(dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))))
