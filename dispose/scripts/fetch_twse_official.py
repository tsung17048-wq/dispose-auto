"""證交所官方每日收盤行情（MI_INDEX，全部不含權證）存成 data/twse_raw/mi_YYYYMMDD.json。
用法：python3 fetch_twse_official.py [起日 YYYYMMDD]（預設補最近 10 個日曆日）；已存的日期跳過。"""
import os, sys, json, time, datetime as dt, requests
OUT = '/mnt/project-files/dispose/data/twse_raw'; os.makedirs(OUT, exist_ok=True)
UA = {'User-Agent': 'Mozilla/5.0'}
# 資料日：平常是今天；排程拖到半夜或隔天才跑時，由 ci/run_all.sh 指定成最近一個交易日
TODAY = (dt.date.fromisoformat(os.environ['DATA_DATE']) if os.environ.get('DATA_DATE') else dt.date.today())
start = dt.datetime.strptime(sys.argv[1], '%Y%m%d').date() if len(sys.argv) > 1 else TODAY - dt.timedelta(days=10)
d = start; n = 0; miss = 0
while d <= TODAY:
    k = d.strftime('%Y%m%d'); f = f'{OUT}/mi_{k}.json'
    if d.weekday() < 5 and not os.path.exists(f):
        for t in range(5):
            try:
                j = requests.get(f'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={k}&type=ALLBUT0999&response=json', headers=UA, timeout=40).json(); break
            except Exception as e:
                print('retry', k, e, flush=True); time.sleep(30 * (t + 1)); j = None
        if j and j.get('stat') == 'OK':
            tb = [t for t in j.get('tables', []) if '每日收盤行情' in (t.get('title') or '')]
            if tb:
                json.dump(dict(date=k, fields=tb[0]['fields'], data=tb[0]['data']), open(f, 'w'), ensure_ascii=False); n += 1
        else: miss += 1
        time.sleep(3)
    d += dt.timedelta(days=1)
print('twse official saved', n, 'no-data days', miss, flush=True)

# ---- 證交所官方注意公告：逐日抓（證交所 WAF 會擋長區間查詢），只抓最近 7 個平日裡還沒有的日子，併進 notice_official.csv（只加不刪）----
import re, csv
NF = '/mnt/project-files/dispose/data/twse_official/notice_official.csv'
NJ = '/mnt/project-files/dispose/data/twse_official/notice_days'; os.makedirs(NJ, exist_ok=True)
rows = set(map(tuple, list(csv.reader(open(NF)))[1:])) if os.path.exists(NF) else set()
have = {r[2] for r in rows}
today = TODAY; bad = []
days = [today - dt.timedelta(days=k) for k in range(0, 11)]
days = [d for d in days if d.weekday() < 5 and os.path.exists(f'{OUT}/mi_{d:%Y%m%d}.json')][:7]   # 有官方行情＝有開盤
for d in sorted(days):
    roc = f'{d.year - 1911}/{d:%m/%d}'; k = d.strftime('%Y%m%d'); jf = f'{NJ}/n_{k}.json'
    if roc in have and (d != today or os.path.exists(jf)): continue   # 已有的日子不重抓（減少被 WAF 擋）
    j = None
    for t in range(3):
        try:
            j = requests.get(f'https://www.twse.com.tw/rwd/zh/announcement/notice?querytype=1&stockNo=&selectType=&startDate={k}&endDate={k}&sortKind=STKNO&response=json', headers=UA, timeout=60).json(); break
        except Exception as e:
            print('notice retry', k, e, flush=True); time.sleep(20 * (t + 1))
    if not j or j.get('stat') != 'OK':
        bad.append(k); continue
    json.dump(j, open(jf, 'w'), ensure_ascii=False)
    for r in j.get('data', []):
        if re.fullmatch(r'\d{4}', r[1]):
            c = list(dict.fromkeys(re.findall('第[一二三四五六七八九十]+款', r[4])))
            rows.add((r[1], ''.join(f'({x})' for x in c), r[5].replace('.', '/')))
    time.sleep(4)
out = sorted(rows, key=lambda x: (x[2], x[0]))
csv.writer(open(NF, 'w')).writerows([('證券代號', '注意交易資訊', '日期')] + out)
print('twse notice rows', len(out), 'last', out[-1][2], 'failed days', bad, flush=True)
if today.strftime('%Y%m%d') in bad:
    print('twse notice FAILED (today)', flush=True); sys.exit(1)

# ---- 證交所官方處置公告（rwd，逐日）：openapi 晚上常常還停在前一天，改抓官網；存 notice 同層 punish_days/p_YYYYMMDD.json ----
PJ = '/mnt/project-files/dispose/data/twse_official/punish_days'; os.makedirs(PJ, exist_ok=True)
pbad = []
for d in sorted(days):
    k = d.strftime('%Y%m%d'); pf = f'{PJ}/p_{k}.json'
    if d != today: continue   # 只抓資料日（多抓容易被 WAF 擋）
    # 官網是用「處置期間」篩選：當天公告的處置隔一個交易日才開始，只查當天會漏掉 → 迄日往後延 14 天
    late = k < dt.date.today().strftime('%Y%m%d'); e = (d + dt.timedelta(days=14)).strftime('%Y%m%d')
    j = None
    for t in range(3):
        try:
            j = requests.get(f'https://www.twse.com.tw/rwd/zh/announcement/punish?startDate={k}&endDate={e}&response=json', headers=UA, timeout=60).json(); break
        except Exception as ex:
            print('punish retry', k, ex, flush=True); time.sleep(20 * (t + 1))
    if not j or j.get('stat') != 'OK': pbad.append(k); continue
    title = j.get('title', '')
    if not late and '資訊更新日期' not in title:   # 當晚：再查單日，取官網「資訊更新日期」確認今天的公告已更新
        time.sleep(4)
        try: title = requests.get(f'https://www.twse.com.tw/rwd/zh/announcement/punish?startDate={k}&endDate={k}&response=json', headers=UA, timeout=60).json().get('title', '')
        except Exception as ex: print('punish title', k, ex, flush=True)
    ix = j.get('fields', []).index('公布日期') if j.get('data') else 0
    data = [r for r in j.get('data', []) if str(r[ix]).strip() <= f'{d.year - 1911}/{d:%m/%d}']   # 不收資料日之後的公告
    json.dump(dict(date=k, complete=late, title=title, fields=j.get('fields', []), data=data), open(pf, 'w'), ensure_ascii=False)
    time.sleep(4)
print('twse punish days ok; failed', pbad, flush=True)
if today.strftime('%Y%m%d') in pbad and os.path.exists(f'{OUT}/mi_{today:%Y%m%d}.json'):
    print('twse punish FAILED (today)', flush=True); sys.exit(1)
