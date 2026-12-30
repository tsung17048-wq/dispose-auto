import requests, json, time, os, sys, datetime as dt, csv
UA={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
OUT=sys.argv[1]; RAW=os.path.join(OUT,'tpex_raw'); os.makedirs(RAW,exist_ok=True)
START=dt.date(2024,11,1); END=(dt.date.fromisoformat(os.environ['DATA_DATE']) if os.environ.get('DATA_DATE') else dt.date.today()) if '--incremental' in sys.argv else dt.date(2026,12,18)
def get(url):
    for i in range(4):
        try:
            r=requests.get(url,headers=UA,timeout=30)
            return r.json()
        except Exception as e:
            print('retry',url,e,flush=True); time.sleep(20)
    return None
BEND=END+dt.timedelta(days=20)
def months():
    d=START.replace(day=1)
    while d<=BEND:
        nd=(d.replace(day=28)+dt.timedelta(days=4)).replace(day=1)
        yield d, min(nd-dt.timedelta(days=1),BEND); d=nd
for kind in ([] if os.environ.get('SKIP_BULLETIN') else ['disposal','attention']):
    rows=[]; fields=None
    for a,b in months():
        f=os.path.join(RAW,f'{kind}_{a:%Y%m}.json')
        if os.path.exists(f) and b<END-dt.timedelta(days=20): j=json.load(open(f))
        else:
            j=get(f'https://www.tpex.org.tw/www/zh-tw/bulletin/{kind}?startDate={a:%Y/%m/%d}&endDate={b:%Y/%m/%d}&response=json')
            json.dump(j,open(f,'w'),ensure_ascii=False); time.sleep(2)
        t=j['tables'][0]; fields=t['fields']
        rows+= [r for r in t['data'] if r[2] or kind=='attention']
    with open(os.path.join(OUT,f'tpex_{kind}.csv'),'w',newline='',encoding='utf-8') as fo:
        w=csv.writer(fo); w.writerow(fields); w.writerows(rows)
    print(kind,len(rows),flush=True)
def _empty(f):
    try: return not json.load(open(f))['tables'][0].get('data')
    except Exception: return True
days=[]; d=START
while d<=END: days.append(d); d+=dt.timedelta(days=1)
n=0
for d in reversed(days):
    if d.weekday()<5:
        f=os.path.join(RAW,f'q_{d:%Y%m%d}.json')
        # 最近 7 天的空檔（例如收盤前就抓、當時還沒資料）要重抓，不能當成已抓過
        if not os.path.exists(f) or (d>=END-dt.timedelta(days=7) and _empty(f)):
            j=get(f'https://www.tpex.org.tw/www/zh-tw/afterTrading/otc?date={d:%Y}%2F{d:%m}%2F{d:%d}&type=EW&response=json')
            if j is not None: json.dump(j,open(f,'w'),ensure_ascii=False)
            time.sleep(2.5); n+=1
            if n%20==0: print('q',d,flush=True)
print('done quotes',flush=True)
