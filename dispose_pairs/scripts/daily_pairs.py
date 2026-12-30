"""處置配對儀表板：每日抓資料並產生 data/raw.json（給 build.js 算統計）。
只讀處置雷達的 dispose.db（上櫃行情、處置/注意公告、股票清單），不寫入雷達任何檔案。
來源：期交所 openapi（股票期貨標的、保證金、調整契約、每日行情）、證交所 MI_INDEX（上市每日行情）、
證交所 openapi（除權息預告、停資停券預告）、櫃買 openapi（除權息預告、暫停融券預告）。"""
import os, sys, json, csv, glob, time, sqlite3, datetime as dt, io, re
import requests

B = '/mnt/project-files/dispose_pairs'
D = f'{B}/data'
DB = '/mnt/project-files/dispose/data/dispose.db'
START = '2025-07-15'          # 8/10 新制第一筆事件往前推 240+3 個交易日
S = requests.Session(); S.headers['User-Agent'] = 'Mozilla/5.0'
os.makedirs(f'{D}/twse_daily', exist_ok=True); os.makedirs(f'{D}/taifex', exist_ok=True)

def get(url, **kw):
    for k in range(3):
        try:
            r = S.get(url, timeout=60, **kw); r.raise_for_status(); return r
        except Exception as e:
            print("retry", url, e, flush=True); time.sleep(30 + 60 * k)
    raise RuntimeError(url)

def jget(url, **kw):
    r = get(url, headers={'accept': 'application/json'}, **kw)
    try: return r.json()
    except Exception:
        t = r.text  # 櫃買 openapi 偶爾回傳截斷 JSON：盡量救回完整物件
        t = t[:t.rfind('},') + 1] + ']'
        return json.loads(t)

def roc(s):  # 1151216 -> 2026-12-16 ; 115/12/16 -> 2026-12-16
    s = str(s).strip().replace('/', '')
    if len(s) == 7 and s.isdigit(): return f'{int(s[:3]) + 1911}-{s[3:5]}-{s[5:7]}'
    if len(s) == 8 and s.isdigit(): return f'{s[:4]}-{s[4:6]}-{s[6:]}'
    return None

def num(x):
    try: return float(str(x).replace(',', '').replace('%', ''))
    except Exception: return None

# ---------- 1. 期交所 ----------
tx = 'https://openapi.taifex.com.tw/v1/'
ssf_list = jget(tx + 'SSFLists')
margin = jget(tx + 'SingleStockFuturesMargining')
adj = jget(tx + 'SSFAdjustedInfo')
rep = jget(tx + 'DailyMarketReportFut')
json.dump(dict(SSFLists=ssf_list, Margining=margin, Adjusted=adj), open(f'{D}/taifex/lists_latest.json', 'w'), ensure_ascii=False)

# 每日行情累積成歷史（只留股票期貨契約）
ssf_contracts = {m['Contract'] for m in margin} | {x['Contract'] for x in ssf_list}
hist_f = f'{D}/taifex/ssf_daily.csv'
hist = {}
if os.path.exists(hist_f):
    for r in csv.DictReader(open(hist_f, encoding='utf-8')): hist[(r['date'], r['contract'], r['month'], r['session'])] = r
def add_csv(raw):
    rows = list(csv.reader(io.StringIO(raw.decode('big5', 'ignore'))))
    for r in rows[1:]:
        if len(r) < 18 or r[1].strip() not in ssf_contracts: continue
        k = (r[0].replace('/', '-'), r[1].strip(), r[2].strip(), r[17].strip())
        hist[k] = dict(date=k[0], contract=k[1], month=k[2], session=k[3], volume=r[9].strip(), oi=r[11].strip(), close=r[6].strip())
if not hist:  # 第一次：用期交所「期貨每日交易行情下載」的月檔種子
    for f in glob.glob(f'{D}/taifex/fut_*.csv'): add_csv(open(f, 'rb').read())
# openapi 的每日行情晚上常還停在前一交易日 → 缺的日期改用期交所官網「期貨每日交易行情下載」補
last_h = max(k[0] for k in hist) if hist else '2026-11-18'
d1 = dt.date.fromisoformat(last_h) + dt.timedelta(days=1)
TODAY = (dt.date.fromisoformat(os.environ['DATA_DATE']) if os.environ.get('DATA_DATE') else dt.date.today())   # 排程拖到隔天才跑時由 ci/run_all.sh 指定
if d1 <= TODAY:
    try:
        r = S.post('https://www.taifex.com.tw/cht/3/futDataDown', timeout=120, data=dict(down_type='1', commodity_id='all',
                   queryStartDate=f'{d1:%Y/%m/%d}', queryEndDate=f'{TODAY:%Y/%m/%d}'))
        if r.ok and len(r.content) > 1000:
            open(f'{D}/taifex/fut_{d1:%Y%m%d}_{TODAY:%Y%m%d}.csv', 'wb').write(r.content); add_csv(r.content)
    except Exception as e: print('futDataDown', e)
for r in rep:
    if r['Contract'] not in ssf_contracts: continue
    k = (roc(r['Date']), r['Contract'], r['ContractMonth(Week)'].strip(), r['TradingSession'])
    hist[k] = dict(date=k[0], contract=k[1], month=k[2], session=k[3], volume=r['Volume'], oi=r['OpenInterest'], close=r['Last'])
with open(hist_f, 'w', encoding='utf-8', newline='') as fo:
    w = csv.DictWriter(fo, fieldnames=['date', 'contract', 'month', 'session', 'volume', 'oi', 'close']); w.writeheader()
    for k in sorted(hist): w.writerow(hist[k])
fut_dates = sorted({k[0] for k in hist})
last20 = set(fut_dates[-20:]); fut_asof = fut_dates[-1]
vol = {}; oi = {}
for (d, c, m, s), r in hist.items():
    if '/' in m: continue                     # 價差單另列，不重複算
    v = num(r['volume']) or 0
    if d in last20: vol[c] = vol.get(c, 0) + v
    if d == fut_asof and s == '一般': oi[c] = oi.get(c, 0) + (num(r['oi']) or 0)
ndays = max(1, len(last20))

# ---------- 2. 上市每日行情（MI_INDEX）----------
have = sorted(os.path.basename(f)[:8] for f in glob.glob(f'{D}/twse_daily/*.json'))
d0 = dt.date.fromisoformat(START) if not have else dt.datetime.strptime(have[-1], '%Y%m%d').date() + dt.timedelta(days=1)
today = TODAY
while d0 <= today and not os.environ.get('SKIP_TWSE'):
    if d0.weekday() < 5:
        f = f'{D}/twse_daily/{d0:%Y%m%d}.json'
        try:
            j = get('https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX', params=dict(date=f'{d0:%Y%m%d}', type='ALLBUT0999', response='json')).json()
            if j.get('stat') == 'OK': json.dump(j, open(f, 'w'), ensure_ascii=False); print('twse', d0, flush=True)
        except Exception as e: print('twse fail', d0, e)
        time.sleep(8)
    d0 += dt.timedelta(days=1)

px = {}   # (date, code) -> (close, ret%)
tw_dates, tp_dates = set(), set()
for f in sorted(glob.glob(f'{D}/twse_daily/*.json')):
    d = os.path.basename(f)[:8]; d = f'{d[:4]}-{d[4:6]}-{d[6:]}'
    if d < START: continue
    j = json.load(open(f)); tw_dates.add(d)
    for t in j.get('tables', []):
        if '證券代號' not in (t.get('fields') or []): continue
        fi = t['fields']; ic, isn, iv, ich = fi.index('收盤價'), fi.index('漲跌(+/-)'), fi.index('成交股數'), fi.index('漲跌價差')
        for r in t['data']:
            c = r[0].strip()
            if not (len(c) == 4 and c.isdigit()): continue
            cl, ch = num(r[ic]), num(r[ich])
            if cl is None or ch is None: continue
            sg = -1 if '-' in r[isn] else (1 if '+' in r[isn] else 0)
            ch *= sg
            ref = cl - ch
            px[(d, c)] = (cl, round(ch / ref * 100, 2) if ref > 0 else None, num(r[iv]))

# ---------- 3. 處置雷達 DB（唯讀）----------
con = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
for d, c, cl, ch, v in con.execute("select date,stock_id,close,chg,volume from quotes where market='TPEx' and date>=?", (START,)):
    if not (len(c) == 4 and c.isdigit()) or cl is None or ch is None: continue
    ref = cl - ch; tp_dates.add(d)
    if (d, c) in px: continue   # 上市行情優先（轉市場的股票）
    px[(d, c)] = (cl, round(ch / ref * 100, 2) if ref > 0 else None, v)
tp_db_last = max(tp_dates)
# 雷達資料庫還沒更新到的日子：自己從櫃買中心官網抓每日收盤行情（存 data/tpex_daily/）
os.makedirs(f'{D}/tpex_daily', exist_ok=True)
d0 = dt.date.fromisoformat(tp_db_last) + dt.timedelta(days=1)
while d0 <= today:
    f = f'{D}/tpex_daily/{d0:%Y%m%d}.json'
    if d0.weekday() < 5 and not os.path.exists(f):
        try:
            j = get('https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes', params=dict(date=f'{d0:%Y/%m/%d}', id='', response='json')).json()
            t = (j.get('tables') or [{}])[0]
            if j.get('stat') == 'ok' and t.get('data') and roc(t.get('date', '')) == d0.isoformat():
                json.dump(j, open(f, 'w'), ensure_ascii=False); print('tpex', d0, flush=True)
        except Exception as e: print('tpex fail', d0, e)
        time.sleep(3)
    d0 += dt.timedelta(days=1)
for f in sorted(glob.glob(f'{D}/tpex_daily/*.json')):
    d = os.path.basename(f)[:8]; d = f'{d[:4]}-{d[4:6]}-{d[6:]}'
    if d <= tp_db_last: continue
    t = json.load(open(f))['tables'][0]; fi = t['fields']
    ic, ich, iv = fi.index('收盤'), fi.index('漲跌'), fi.index('成交股數')
    for r in t['data']:
        c = r[0].strip()
        if not (len(c) == 4 and c.isdigit()) or (d, c) in px: continue
        cl, ch = num(r[ic]), num(r[ich])
        if cl is None or ch is None: continue
        ref = cl - ch; tp_dates.add(d)
        px[(d, c)] = (cl, round(ch / ref * 100, 2) if ref > 0 else None, num(r[iv]))
stocks = {c: dict(n=n, m='上市' if m == 'TWSE' else '上櫃', ind=i) for c, n, m, i in con.execute('select stock_id,name,market,industry from stocks')}
# 只留兩個市場都有資料的交易日（避免單邊缺檔）
dates = sorted(tw_dates & tp_dates)
asof = dates[-1]
ev = []
for m, c, n, a, s, e, meas, sec in con.execute("select market,stock_id,name,announce,start,end,measure,second from disposal where regime='new' and measure!='人工管制撮合' order by announce"):
    if len(c) == 4 and c.isdigit():
        ev.append(dict(code=c, name=n, mkt='上市' if m == 'TWSE' else '上櫃', ann=a, start=s, end=e, off='再犯' if sec else '初犯'))
att_last = con.execute('select max(date) from attention').fetchone()[0]
att = {}
for m, c, d, cl in con.execute('select market,stock_id,date,clauses from attention where date>=?', ((dt.date.fromisoformat(att_last) - dt.timedelta(days=14)).isoformat(),)):
    att.setdefault(c, []).append(d)

# ---------- 4. 事件日：除權息、停券 ----------
evday = {}
def add(c, txt):
    if c: evday.setdefault(c, []).append(txt)
for r in jget('https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL'):
    d = roc(r.get('Date')); add(r.get('Code', '').strip(), f"{d} 除{r.get('Exdividend','')}")
try:
    for r in jget('https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost'):
        d = roc(r.get('ExRrightsExDividendDate') or r.get('Date'))
        add(str(r.get('SecuritiesCompanyCode', '')).strip(), f"{d} 除{r.get('ExRrightsExDividend','權息')}")
except Exception as e: print('tpex exright', e)
stop = {}
for r in jget('https://openapi.twse.com.tw/v1/exchangeReport/BFI84U'):
    stop[r['Code'].strip()] = f"{roc(r['StartDate'])}~{roc(r['EndDate'])} {r.get('Reason','')}".strip()
try:
    for r in jget('https://www.tpex.org.tw/openapi/v1/tpex_margin_trading_term'):
        stop[r['SecuritiesCompanyCode'].strip()] = f"{roc(r['ShortSaleSuspensionStartDate'])}~{roc(r['ShortSaleSuspensionEndDate'])} {r.get('Reason','')}".strip()
except Exception as e: print('tpex stop', e)

# ---------- 5. 股票期貨表 ----------
mg = {m['Contract']: m for m in margin}
adjc = {a['Contract']: a for a in adj if a.get('Futures/Options') == '股票期貨'}
ssf = {}
for x in ssf_list:
    c = x['StockCode'].strip()
    if not (len(c) == 4 and c.isdigit()): continue
    k = x['Contract']; m = mg.get(k, {})
    small = '小型' in m.get('ContractName', '')
    sh = int(num(adjc[k]['UnderlyingSecurityShares'])) if k in adjc else (100 if small else 2000)
    e = ssf.setdefault(c, dict(std=None, small=None))
    e['small' if small else 'std'] = dict(k=k, sh=sh, im=num(m.get('InitialMarginRate')), mm=num(m.get('MaintenanceMarginRate')), lv=m.get('GroupLevel', ''),
                                         v=round(vol.get(k, 0) / ndays), oi=int(oi.get(k, 0)))
# 小型契約不一定在 SSFLists 獨立列出：從保證金表補
for k, m in mg.items():
    c = m['UnderlyingSecurityCode'].strip()
    if '小型' in m['ContractName'] and c in ssf and not ssf[c]['small']:
        ssf[c]['small'] = dict(k=k, sh=100, im=num(m['InitialMarginRate']), mm=num(m['MaintenanceMarginRate']), lv=m['GroupLevel'], v=round(vol.get(k, 0) / ndays), oi=int(oi.get(k, 0)))

# ---------- 6. 輸出 ----------
codes = sorted({c for d, c in px if c in stocks and stocks[c]['ind'] not in ('80',)})
di = {d: i for i, d in enumerate(dates)}
R = {}
for c in codes:
    arr = [None] * len(dates)
    for d in dates:
        p = px.get((d, c))
        if p and p[1] is not None: arr[di[d]] = int(round(p[1] * 100))   # 單位 0.01%
    if sum(a is not None for a in arr) >= 20: R[c] = arr
last = {c: px.get((asof, c)) for c in R}
nxt_disp = {}
for e in ev:
    if e['end'] and e['end'] > asof: nxt_disp[e['code']] = f"{e['start']}~{e['end']} {e['off']}"
out = dict(asof=asof, fut_asof=fut_asof, att_asof=att_last, built=dt.datetime.now().isoformat(timespec='minutes'),
           dates=dates, R=R, stocks={c: stocks[c] for c in R}, ssf=ssf, events=ev,
           close={c: (v[0] if v else None) for c, v in last.items()},
           att={c: sorted(v)[-3:] for c, v in att.items()}, disp=nxt_disp, stop=stop,
           evday={c: sorted(set(v))[:3] for c, v in evday.items()}, fut_days=ndays)
json.dump(out, open(f'{D}/raw.json', 'w'), ensure_ascii=False, separators=(',', ':'))
print('OK raw.json', asof, 'stocks', len(R), 'ssf', len(ssf), 'events', len(ev), 'fut_asof', fut_asof)
