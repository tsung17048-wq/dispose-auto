"""Load & normalize TWSE/TPEx disposal, attention and daily price data."""
import os, re, json, glob, csv
import pandas as pd, numpy as np
DATA = os.environ.get('DISPOSE_DATA', '/mnt/project-files/dispose/data')
NEW_DISPOSAL_REGIME = pd.Timestamp('2026-08-10')   # 5-day, ~2-min matching
NEW_NOTICE_RULE = pd.Timestamp('2026-12-18')       # 第一款 35% / 30%

def roc(s):
    s = str(s).strip()
    m = re.match(r'(\d{2,3})/(\d{1,2})/(\d{1,2})', s)
    if not m:
        m = re.match(r'(\d{3})(\d{2})(\d{2})$', s)
    if not m: return pd.NaT
    return pd.Timestamp(int(m[1]) + 1911, int(m[2]), int(m[3]))

def _num(x):
    try: return float(str(x).replace(',', '').strip())
    except: return np.nan

CN = {'一':1,'二':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9,'十':10,'十一':11,'十二':12,'十三':13,'十四':14,'十五':15,'二十':20,'二十五':25,'四十五':45,'六十':60}

def minutes_from_text(t):
    m = re.search(r'約每(\S{1,3}?)分鐘', str(t))
    if not m: return np.nan
    v = m[1]; return CN.get(v, _num(v))

def load_disposals():
    out = []
    f = os.path.join(DATA, 'twse_punish.csv')
    if os.path.exists(f):
        d = pd.read_csv(f, dtype=str)
        for _, r in d.iterrows():
            per = re.split(r'[～~]', str(r['處置起迄時間']))
            out.append(dict(market='TWSE', stock_id=str(r['證券代號']).strip(), name=str(r['證券名稱']).strip(),
                announce=roc(r['公布日期']), start=roc(per[0]), end=roc(per[1]) if len(per) > 1 else pd.NaT,
                reason=r['處置條件'], measure=r['處置措施'], count=_num(r['累計']),
                minutes=minutes_from_text(r.get('處置內容', '')), text=r.get('處置內容', '')))
    f = os.path.join(DATA, 'tpex_disposal.csv')
    if os.path.exists(f):
        d = pd.read_csv(f, dtype=str)
        for _, r in d.iterrows():
            per = re.split(r'[～~]', str(r['處置起訖時間']))
            out.append(dict(market='TPEx', stock_id=str(r['證券代號']).strip(), name=re.sub(r'\(.*', '', str(r['證券名稱'])).strip(),
                announce=roc(r['公布日期']), start=roc(per[0]), end=roc(per[1]) if len(per) > 1 else pd.NaT,
                reason=r['處置原因'], measure=r['處置措施'], count=_num(r['累計']),
                minutes=minutes_from_text(r.get('處置內容', '')), text=r.get('處置內容', '')))
    df = pd.DataFrame(out)
    lv = live_twse_disposals()
    if len(lv): df = pd.concat([df, lv], ignore_index=True)
    ow, _ = official_twse_punish()
    if len(ow): df = pd.concat([df, ow], ignore_index=True)
    df = df[df.stock_id.str.fullmatch(r'\d{4}')]                      # common stocks only
    df = df[~df.reason.astype(str).str.contains(r'轉\(交\)換公司債|轉換公司債')]  # CB-driven sympathy disposals
    df = df.drop_duplicates(['market', 'stock_id', 'announce', 'start']).sort_values(['stock_id', 'start'])
    df['second'] = df.measure.astype(str).str.contains('第二次|再次')
    df['manual'] = df.measure.astype(str).str.contains('人工管制') | df.text.astype(str).str.contains('全額交割')
    df['daytrade_rule'] = df.reason.astype(str).str.contains('沖銷')
    df['regime'] = np.where(df.start >= NEW_DISPOSAL_REGIME, 'new', 'old')
    return df.reset_index(drop=True)

def load_attention():
    out = []
    f = os.path.join(DATA, 'twse_official', 'notice_official.csv')   # 證交所官方注意公告（8/3 起，雲端直接抓）
    if not os.path.exists(f): f = os.path.join(DATA, 'twse_notice.csv')
    if os.path.exists(f):
        d = pd.read_csv(f, dtype=str)
        info = [c for c in d.columns if '注意交易資訊' in c][0]
        date = [c for c in d.columns if '日期' in c][0]
        for _, r in d.iterrows():
            out.append(dict(market='TWSE', stock_id=str(r['證券代號']).strip(), date=roc(r[date]), info=r[info]))
    f = os.path.join(DATA, 'tpex_attention.csv')
    if os.path.exists(f):
        d = pd.read_csv(f, dtype=str)
        for _, r in d.iterrows():
            out.append(dict(market='TPEx', stock_id=str(r['證券代號']).strip(), date=roc(r['公告日期']), info=r['注意交易資訊']))
    df = pd.DataFrame(out)
    lv = live_twse_attention()
    if len(lv): df = pd.concat([df, lv], ignore_index=True)
    df = df[df.stock_id.str.fullmatch(r'\d{4}')].copy()
    CL = {v: k for k, v in CN.items()}
    def clauses(t):
        return sorted({CN.get(x, 0) for x in re.findall(r'第([一二三四五六七八九十]{1,3})款', str(t))})
    df['clauses'] = df['info'].map(clauses)
    df['c1'] = df.clauses.map(lambda c: 1 in c)
    df['c1to8'] = df.clauses.map(lambda c: any(1 <= x <= 8 for x in c))
    # 同一天多筆注意（例如第一款一筆、第十三款一筆）先合併條款再去重
    g = df.groupby(['market', 'stock_id', 'date'], as_index=False).agg(info=('info', lambda x: '<br>'.join(map(str, x))), clauses=('clauses', lambda x: sorted(set(sum(map(list, x), [])))))
    g['c1'] = g.clauses.map(lambda c: 1 in c)
    g['c1to8'] = g.clauses.map(lambda c: any(1 <= x <= 8 for x in c))
    return g.sort_values(['stock_id', 'date']).reset_index(drop=True)

def load_tpex_quotes():
    rows = []
    for f in sorted(glob.glob(os.path.join(DATA, 'tpex_raw', 'q_*.json'))):
        try: j = json.load(open(f))
        except Exception: continue
        if not j or not j.get('tables'): continue
        t = j['tables'][0]
        if not t.get('data'): continue
        dt = roc(t.get('date', '')) if t.get('date') else pd.Timestamp(os.path.basename(f)[2:10])
        for r in t['data']:
            if not re.fullmatch(r'\d{4}', r[0]): continue
            rows.append((dt, r[0], _num(r[4]), _num(r[5]), _num(r[6]), _num(r[2]), _num(r[7]), _num(r[8]), _num(r[14]), _num(r[3])))
    df = pd.DataFrame(rows, columns=['date', 'stock_id', 'open', 'high', 'low', 'close', 'volume', 'value', 'shares', 'chg'])
    df['market'] = 'TPEx'
    return df

def load_twse_quotes():
    f = os.path.join(DATA, 'twse_daily.csv')
    if not os.path.exists(f): return pd.DataFrame()
    d = pd.read_csv(f, dtype=str)
    col = lambda k: [c for c in d.columns if k in c][0]
    df = pd.DataFrame({'date': pd.to_datetime(d['date'].str.replace('-', ''), format='%Y%m%d', errors='coerce'),
        'stock_id': d[col('證券代號')].str.strip(), 'open': d[col('開盤')].map(_num), 'high': d[col('最高')].map(_num),
        'low': d[col('最低')].map(_num), 'close': d[col('收盤')].map(_num), 'volume': d[col('成交股數')].map(_num),
        'value': d[col('成交金額')].map(_num)})
    df = df[df.stock_id.str.fullmatch(r'\d{4}', na=False)]
    df['market'] = 'TWSE'
    return df

def load_twse_official():
    """證交所官方每日收盤行情（MI_INDEX ALLBUT0999）：data/twse_raw/mi_YYYYMMDD.json（雲端 scripts/fetch_twse_official.py 抓）。
    另讀 data/twse_official/stock_day.csv（STOCK_DAY 個股月表，若有）。"""
    rows = []
    for f in sorted(glob.glob(os.path.join(DATA, 'twse_raw', 'mi_2*.json'))):
        try: j = json.load(open(f))
        except Exception: continue
        fl = j['fields']; ix = {k: fl.index(k) for k in fl}
        dt = pd.Timestamp(j['date'])
        for r in j['data']:
            sid = str(r[ix['證券代號']]).strip()
            if not re.fullmatch(r'\d{4}', sid): continue
            sign = -1 if '-' in re.sub('<[^>]+>', '', str(r[ix['漲跌(+/-)']])) else 1
            ch = _num(r[ix['漲跌價差']])
            rows.append((dt, sid, _num(r[ix['開盤價']]), _num(r[ix['最高價']]), _num(r[ix['最低價']]), _num(r[ix['收盤價']]),
                         _num(r[ix['成交股數']]), _num(r[ix['成交金額']]), None if ch is None or ch != ch else sign * ch))
    df = pd.DataFrame(rows, columns=['date', 'stock_id', 'open', 'high', 'low', 'close', 'volume', 'value', 'chg'])
    f = os.path.join(DATA, 'twse_official', 'stock_day.csv')
    if os.path.exists(f):
        d = pd.read_csv(f, dtype={'id': str, 'date': str})
        for c in ('open', 'high', 'low', 'close', 'chg', 'vol'): d[c] = pd.to_numeric(d[c], errors='coerce')
        d2 = pd.DataFrame({'date': pd.to_datetime(d.date, format='%Y%m%d'), 'stock_id': d.id, 'open': d.open, 'high': d.high,
                           'low': d.low, 'close': d.close, 'volume': d.vol, 'chg': d.chg})
        df = pd.concat([df, d2], ignore_index=True)
    df['market'] = 'TWSE'
    return df

def load_quotes():
    q = pd.concat([load_twse_quotes(), load_tpex_quotes()], ignore_index=True)
    q = q.dropna(subset=['close']).sort_values(['stock_id', 'date']).drop_duplicates(['stock_id', 'date'])
    return q.reset_index(drop=True)

def load_finmind_quotes():
    rows = []
    for f in glob.glob(os.path.join(DATA, 'finmind', '*.json')):
        try: d = json.load(open(f))
        except Exception: continue
        rows += d
    if not rows: return pd.DataFrame()
    df = pd.DataFrame(rows)
    df = df.rename(columns={'max': 'high', 'min': 'low', 'Trading_Volume': 'volume', 'Trading_money': 'value', 'spread': 'chg'})
    df['date'] = pd.to_datetime(df.date)
    df = df[df.close > 0]
    return df[['date', 'stock_id', 'open', 'high', 'low', 'close', 'volume', 'value', 'chg']]

def load_quotes_all():
    """只用官方資料（證交所、櫃買中心）。FinMind 只拿來比對，不進統計與資料庫（2026-12-21 用戶規則）。"""
    q = pd.concat([load_twse_quotes(), live_twse_quotes(), load_twse_official(), load_tpex_quotes()], ignore_index=True)
    q = q.dropna(subset=['close'])
    q = q[q.close > 0].sort_values(['stock_id', 'date']).drop_duplicates(['stock_id', 'date'])
    return q.reset_index(drop=True)


def _live(prefix):
    out = []
    for f in sorted(glob.glob(os.path.join(DATA, 'live', f'{prefix}_2*.json'))):
        try: out.append((os.path.basename(f)[len(prefix)+1:len(prefix)+9], json.load(open(f))))
        except Exception: pass
    return out

def live_twse_attention():
    rows = []
    for d, j in _live('twse_notice'):
        for r in j or []:
            if not r.get('Code'): continue
            rows.append(dict(market='TWSE', stock_id=r['Code'].strip(), date=roc(r.get('Date') or '') if r.get('Date') else pd.Timestamp(d), info=r.get('TradingInfoForAttention', '')))
    return pd.DataFrame(rows)

def live_twse_disposals():
    rows = []
    for d, j in _live('twse_punish'):
        for r in j or []:
            if not r.get('Code'): continue
            per = re.split(r'[～~]', r.get('DispositionPeriod', ''))
            rows.append(dict(market='TWSE', stock_id=r['Code'].strip(), name=r.get('Name', '').strip(), announce=roc(r['Date']),
                start=roc(per[0]), end=roc(per[1]) if len(per) > 1 else pd.NaT, reason=r.get('ReasonsOfDisposition', ''),
                measure=r.get('DispositionMeasures', ''), count=_num(r.get('NumberOfAnnouncement')), minutes=minutes_from_text(r.get('Detail', '')), text=r.get('Detail', '')))
    return pd.DataFrame(rows)

def official_twse_punish():
    """證交所官網處置公告（scripts/fetch_twse_official.py 逐日抓）：回傳 (處置列, 官方資料更新日)。"""
    rows = []; checked = None
    for f in sorted(glob.glob(os.path.join(DATA, 'twse_official', 'punish_days', 'p_2*.json'))):
        try: j = json.load(open(f))
        except Exception: continue
        m = re.search(r'資訊更新日期：\s*(\d+/\d+/\d+)', j.get('title', ''))
        if m:
            t = min(roc(m.group(1)), pd.Timestamp(j['date'])) if j.get('date') else roc(m.group(1))
            checked = t if checked is None or t > checked else checked
        elif j.get('complete') and (checked is None or pd.Timestamp(j['date']) > checked): checked = pd.Timestamp(j['date'])   # 隔天才補抓：那天的公告已完整
        fl = j.get('fields', []); ix = {k: i for i, k in enumerate(fl)}
        for r in j.get('data', []):
            try:
                sid = str(r[ix['證券代號']]).strip(); per = re.split(r'[～~]', str(r[ix['處置起迄時間']]))
                rows.append(dict(market='TWSE', stock_id=sid, name=str(r[ix['證券名稱']]).strip(), announce=roc(r[ix['公布日期']]),
                    start=roc(per[0]), end=roc(per[1]) if len(per) > 1 else pd.NaT, reason=r[ix['處置條件']], measure=r[ix['處置措施']],
                    count=_num(r[ix['累計']]), minutes=minutes_from_text(r[ix['處置內容']]), text=r[ix['處置內容']]))
            except Exception: continue
    return pd.DataFrame(rows), checked

def official_tpex_disposal_checked():
    """櫃買官網處置公告（scripts/fetch_tpex.py 抓的 disposal_YYYYMM.json）的資料日：
    當天沒有新處置時，官網會放一列「本日無處置資料」，那天也算已有官方資料。沒有這一列、也沒有公告的日子不算。"""
    checked = None
    for f in sorted(glob.glob(os.path.join(DATA, 'tpex_raw', 'disposal_2*.json'))):
        try: t = json.load(open(f))['tables'][0]; ix = {k: i for i, k in enumerate(t['fields'])}
        except Exception: continue
        for r in t.get('data') or []:
            if not (str(r[ix['證券代號']]).strip() or '本日無處置資料' in str(r[ix['處置內容']])): continue
            d = roc(r[ix['公布日期']])
            if pd.notna(d) and (checked is None or d > checked): checked = d
    return checked

def live_twse_quotes():
    rows = []
    for d, j in _live('twse_quotes'):
        for r in j or []:
            c = r.get('Code', '')
            if not re.fullmatch(r'\d{4}', c): continue
            rows.append(dict(date=roc(r['Date']), stock_id=c, open=_num(r['OpeningPrice']), high=_num(r['HighestPrice']), low=_num(r['LowestPrice']),
                close=_num(r['ClosingPrice']), volume=_num(r['TradeVolume']), value=_num(r['TradeValue']), chg=_num(r['Change']), market='TWSE'))
    return pd.DataFrame(rows)
