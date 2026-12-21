"""Build the app's data.json: risk list with 進處置價, jail/exit list, new-regime stats, signals."""
import sys, os, json, re, datetime as dt
import pandas as pd, numpy as np
sys.path.insert(0, os.path.dirname(__file__))
import load, events, calc, stats

DATA = load.DATA; LIVE = os.path.join(DATA, 'live'); OUT = os.path.join(DATA, 'app')
os.makedirs(OUT, exist_ok=True)
NEW = load.NEW_DISPOSAL_REGIME

def jload(name, default=None):
    f = os.path.join(LIVE, f'{name}_latest.json')
    try: return json.load(open(f))
    except Exception: return default

# ---------- reference data ----------
company = {}
shares = {}
for f, k, nm, ind, cap in [('twse_company.json', '公司代號', '公司簡稱', '產業別', '實收資本額'),
                           ('tpex_company.json', 'SecuritiesCompanyCode', 'CompanyAbbreviation', 'SecuritiesIndustryCode', 'Paidin.Capital.NTDollars')]:
    try:
        for d in json.load(open(os.path.join(DATA, f))):
            company[d[k]] = dict(name=d[nm], ind=d[ind], market='TWSE' if f.startswith('twse') else 'TPEx')
            try: shares[d[k]] = float(str(d[cap]).replace(',', '')) / 10
            except Exception: pass
    except Exception: pass

def holidays():
    h = set()
    for x in jload('twse_holiday', []) or []:
        if '無交易' in x.get('Name', '') + x.get('Description', '') or '放假' in x.get('Description', '') or '補假' in x.get('Description', ''):
            if '開始交易' in x.get('Name', ''): continue
            if '最後交易' in x.get('Name', ''):   # 春節前最後交易日照常交易；描述裡的「X月X日及X月X日市場無交易」才是休市
                y = load.roc(x['Date']).year
                for mm, dd in re.findall(r'(\d+)月(\d+)日', x.get('Description', '')):
                    h.add(pd.Timestamp(y, int(mm), int(dd)))
                continue
            h.add(load.roc(x['Date']))
    h |= {pd.Timestamp('2026-12-25')}   # 行憲紀念日（2025 起恢復放假）; openapi list only covers next year
    return h

# ---------- load ----------
att = load.load_attention()
disp = load.load_disposals()
q = load.load_quotes_all()
q = q[q.date >= '2026-05-01']
# TWSE seed (browser backfill of 12/10~12/18 closes + 第二款 base dates + 60日均量)
SEED = dict(a60={}, mkt5=None, ind5={})
_sf = os.path.join(DATA, 'twse_backfill', 'seed_20261218.txt')
if os.path.exists(_sf):
    _rows = []; _hdr = {}
    for ln in open(_sf, encoding='utf-8'):
        ln = ln.rstrip('\n')
        if '=' in ln and '|' not in ln: k, v = ln.split('=', 1); _hdr[k] = v; continue
        sid, c7, a60, b = (ln.split('|') + [''] * 4)[:4]
        for dts, vals in ((_hdr['D7'], c7), (_hdr['DB'], b)):
            for d_, v_ in zip(dts.split(','), vals.split(',')):
                if v_: _rows.append(dict(date=pd.Timestamp(d_), stock_id=sid, close=float(v_), market='TWSE'))
        if a60: SEED['a60'][sid] = float(a60) * 1000
    SEED['mkt5'] = float(_hdr.get('MKT5', 'nan')); SEED['ind5'] = json.loads(_hdr.get('IND5', '{}'))
    _sd = pd.DataFrame(_rows)
    _have = set(zip(q.stock_id, q.date))
    _sd = _sd[[(a, b) not in _have for a, b in zip(_sd.stock_id, _sd.date)]]
    q = pd.concat([q, _sd], ignore_index=True).sort_values(['stock_id', 'date']).reset_index(drop=True)
mk = {k: v['market'] for k, v in company.items()}
q['market'] = q.stock_id.map(mk).fillna(q.get('market'))
p = events.build_panel(q)
p['ro'] = np.where(p.chg.notna() & (p.close - p.chg > 0), p.chg / (p.close - p.chg), p.ret)
p['ind'] = p.stock_id.map(lambda s: company.get(s, {}).get('ind'))
g = p.groupby('stock_id')
p['s5'] = g.ro.transform(lambda s: s.rolling(5, min_periods=5).sum())
p['avgv60'] = g.volume.transform(lambda s: s.shift(1).rolling(60, min_periods=20).mean())
asof = p.date.max()
today = p[p.date == asof].copy()
mkt5 = today.groupby('market').s5.mean().to_dict()
ind5 = today.groupby(['market', 'ind']).s5.mean().to_dict()
if today[today.market == 'TWSE'].s5.notna().sum() < 500 and SEED['mkt5'] == SEED['mkt5'] and SEED['mkt5'] is not None:
    mkt5['TWSE'] = SEED['mkt5']
    for k_, v_ in SEED['ind5'].items(): ind5[('TWSE', k_)] = v_
today['avgv60'] = [a if a == a else SEED['a60'].get(sid_, np.nan) for a, sid_ in zip(today.avgv60, today.stock_id)]

hol = holidays()
def next_tdays(d, n):
    out = []; x = pd.Timestamp(d)
    while len(out) < n:
        x += pd.Timedelta(days=1)
        if x.weekday() < 5 and x not in hol: out.append(x)
    return out
NEXT = next_tdays(asof, 12)
nxt = NEXT[0]
cal_hist = sorted(p[p.market == 'TPEx'].date.unique())
cal_hist = [pd.Timestamp(x) for x in cal_hist]
cal_all = cal_hist + NEXT

# ---------- notice state per stock ----------
def state_for(sid, market):
    a = att[att.stock_id == sid].set_index('date')
    ann = disp[disp.stock_id == sid].announce.dropna()
    last_ann = ann.max() if len(ann) else pd.Timestamp('1900-01-01')
    days = [d for d in cal_hist if d > last_ann][-30:]
    c1 = [bool(d in a.index and a.loc[[d]].c1.any()) for d in days]
    c18 = [bool(d in a.index and a.loc[[d]].c1to8.any()) for d in days]
    st = calc.notice_state(c1, c18)
    st['recent'] = [d.strftime('%m/%d') for d, x in zip(days, c18) if x][-12:]
    st['recent_c1'] = [d.strftime('%m/%d') for d, x in zip(days, c1) if x][-12:]
    return st

# TWSE fallback: official near-disposal list (notetrans) when local TWSE notice history is thin
twse_hist_days = att[att.market == 'TWSE'].date.nunique()
notetrans = {}
for r in (jload('twse_notetrans', []) or []) + (jload('tpex_note', []) or []):
    code = r.get('Code') or r.get('SecuritiesCompanyCode'); txt = r.get('RecentlyMetAttentionSecuritiesCriteria') or r.get('AccumulationSituation')
    if code: notetrans[code] = txt

# active / recent disposals
def offense(sid, ann):
    prev = disp[(disp.stock_id == sid) & (disp.announce < ann) & (disp.announce >= ann - pd.Timedelta(days=45))]
    return '再犯' if len(prev) else '初犯'

jail = []
for _, e in disp[(disp.end >= asof) | (disp.announce == asof)].sort_values('start').iterrows():
    sid = e.stock_id
    stack = disp[(disp.stock_id == sid) & (disp.end >= asof)]
    end = stack.end.max()
    exit_day = next(d for d in cal_all if d > end) if any(d > end for d in cal_all) else None
    tdays = [d for d in cal_all if e.start <= d <= e.end]
    k = sum(1 for d in tdays if d <= asof)
    px = p[(p.stock_id == sid)].set_index('date')
    c_ann = px.close.get(e.announce, np.nan); c_now = px.close.get(asof, np.nan)
    sec = '再犯' if e.second else '初犯'
    jail.append(dict(id=sid, name=company.get(sid, {}).get('name', e['name']), market=e.market, announce=e.announce.strftime('%Y-%m-%d'),
        start=e.start.strftime('%Y-%m-%d'), end=end.strftime('%Y-%m-%d'), exit=exit_day.strftime('%Y-%m-%d') if exit_day is not None else None,
        n=len(tdays), day=k, measure=e.measure, offense=sec, minutes=None if pd.isna(e.minutes) else float(e.minutes),
        reason=e.reason, ret=None if pd.isna(c_ann) or pd.isna(c_now) else round(c_now / c_ann - 1, 4),
        close=None if pd.isna(c_now) else float(c_now), ann_close=None if pd.isna(c_ann) else float(c_ann),
        dip_buy=None if pd.isna(c_ann) else calc.round_dn_tick(c_ann * 0.9)))
jail = list({(j['id'], j['start']): j for j in jail}.values())
jail_ids = {j['id'] for j in jail}

# ---------- risk list ----------

# ---------- every path to 注意 / 處置 tomorrow (證交所 115/12/17 版異常標準) ----------
PE = {}
for r in (jload('twse_pe', []) or []):
    PE[r.get('Code')] = (load._num(r.get('PEratio')), load._num(r.get('PBratio')))
for r in (jload('tpex_pe', []) or []):
    PE[r.get('SecuritiesCompanyCode')] = (load._num(r.get('PriceEarningRatio')), load._num(r.get('PriceBookRatio')))
close_by = {k: v.set_index('date').close for k, v in p[['stock_id', 'date', 'close']].groupby('stock_id')}
C2 = [(30, 1.00, 0.85), (60, 1.30, 1.10), (90, 1.60, 1.35)]

def all_paths(sid, y, st, need, market, vol_need, turn_need):
    close = float(y.close); lim_u = calc.limit_up(close); lim_d = calc.limit_dn(close)
    def px(ret): return calc.round_up_tick(close * (1 + ret))
    def item(code, title, price, cond, ret=None, side='up'):
        price = None if price is None else round(float(price), 2)
        reach = None if price is None else bool(price <= lim_u if side == 'up' else price >= lim_d)
        return dict(code=code, title=title, price=price, ret=None if price is None else round(price / close - 1, 4), cond=cond, reach=reach, side=side)
    out = []
    if close >= 5:
        out.append(item('c1', '第一款：6 日漲幅過大', px(need['c1_up_ret']), '收盤價達到即可（6 日漲幅加總 35%，且比大盤、同業多 30%）'))
        out.append(item('c1d', '第一款：6 日跌幅過大', calc.round_dn_tick(close * (1 + need['c1_dn_ret'])), '收盤價跌到即可', side='dn'))
    # 第二款 30/60/90 日起迄漲幅
    cs = close_by.get(sid)
    best = None
    if cs is not None:
        for n, th, df in C2:
            if len(cal_hist) < n - 1: continue
            d0 = cal_hist[-(n - 1)]
            b = cs.get(d0)
            if b is None or b != b: continue
            price = calc.round_up_tick(max(b * (1 + th), b * (1 + df)) + 1e-9)
            price = max(price, calc.round_up_tick(close + calc.tick(close)))   # 當天要收紅
            if best is None or price < best[0]: best = (price, n, b)
    if best:
        recent_c1_30 = any(pd.Timestamp(f"{asof.year}/{d}") >= cal_hist[-30] for d in st['recent_c1']) if st['recent_c1'] else False
        th6 = 0.27 if market == 'TPEx' else 0.25
        price2 = best[0]; extra = ''
        if recent_c1_30:   # 30 日內已列第一款：6 日累積漲幅也要超過門檻才算
            p6 = calc.round_up_tick(close * (1 + th6 - (y.s5 or 0)) + 1e-9)
            if p6 > price2: price2 = p6; extra = f'；30 日內已列過第一款，6 日漲幅也要超過 {int(th6*100)}%'
        out.append(item('c2', f'第二款：{best[1]} 日起迄漲幅過大', price2, f'對比 {best[1]} 個交易日前收盤 {best[2]:g}，漲幅超過門檻且當天收紅{extra}'))
    p34 = px(need['c34_up_ret'] + (0.02 if market == 'TPEx' else 0))   # 上櫃第三~五款 6 日漲幅門檻 27%（由歷史公告反推）
    if close >= 5:
        out.append(item('c3', '第三款：漲幅＋爆量', p34, f'收盤價達到，且成交量 ≥ {vol_need:,} 張（60 日均量 5 倍）' if vol_need else '收盤價達到，且成交量為 60 日均量 5 倍以上'))
        out.append(item('c4', '第四款：漲幅＋週轉率', p34, f'收盤價達到，且成交量 ≥ {turn_need:,} 張（週轉率 10%）' if turn_need else '收盤價達到，且週轉率 10% 以上'))
        out.append(item('c5', '第五款：漲幅＋單一券商集中', p34, '收盤價達到，且單一券商買進或賣出占當日成交量 25% 以上（盤後才知道）'))
        out.append(item('c7', '第七款：漲幅＋券資比放大', p34, '收盤價達到，且前一天券資比 20%、融資使用率 25%、融券使用率 15% 以上'))
    pe, pb = PE.get(sid, (np.nan, np.nan))
    if pb == pb and pb >= 6 and (pe != pe or pe <= 0 or pe >= 60):
        out.append(dict(code='c6', title='第六款：本益比／淨值比過高＋週轉率', price=None, ret=None, reach=True, side='any',
                        cond=f'沒有價位門檻：本益比 {pe if pe == pe else "負"}、淨值比 {pb:g}，當天週轉率 5% 且 3,000 張以上就可能列注意'))
    return out

cand = set(att[att.date >= cal_hist[-30]].stock_id) | set(today[today.s5.abs() >= 0.18].stock_id) | set(notetrans)
risk = []
for sid in sorted(cand):
    row = today[today.stock_id == sid]
    if row.empty: continue
    y = row.iloc[0]; market = y.market if isinstance(y.market, str) else mk.get(sid, 'TPEx')
    st = state_for(sid, market)
    if pd.isna(y.s5): continue
    ind = company.get(sid, {}).get('ind')
    need = calc.needed_prices(y.close, y.s5, mkt5.get(market, 0) or 0, ind5.get((market, ind), 0) or 0, market=market, date=nxt)
    exempt = y.close < 5
    vol_need = None if pd.isna(y.avgv60) else int(np.ceil(5 * y.avgv60 / 1000))
    turn_need = int(np.ceil(0.10 * shares[sid] / 1000)) if sid in shares else None
    trig1 = st['trig_if_c1']; trig18 = st['trig_if_c18']
    # official list overrides when our TWSE history is thin
    official = notetrans.get(sid)
    if market == 'TWSE' and twse_hist_days < 25 and official:
        m = re.search(r'(連續)?([一二三四五六七八九十]+)次', official); trig18 = True; trig1 = True
    score = st['min_days'] - (0.5 if trig18 else 0)
    if not (trig1 or trig18 or st['min_days'] <= 3 or need['c1_up'] or need['c34_up'] or official or abs(y.s5) >= 0.15): continue
    lim = calc.limit_up(y.close)
    paths = all_paths(sid, y, st, need, market, vol_need, turn_need)
    # which paths complete a disposal tomorrow
    for x in paths:
        x['dispose'] = bool(trig18 and x['code'] in ('c1', 'c1d', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7')) or bool(trig1 and x['code'] in ('c1', 'c1d'))
    pure = [x for x in paths if x['dispose'] and x['code'] in ('c1', 'c2') and x['price'] is not None and x['side'] == 'up']
    dp = min(pure, key=lambda x: x['price']) if pure else None          # 只靠價格就會進處置
    cond = [x for x in paths if x['dispose'] and x['code'] in ('c3', 'c4') and x['price'] is not None]
    dpc = min(cond, key=lambda x: x['price']) if cond else None         # 價格＋量
    notice = [x for x in paths if x['code'] in ('c1', 'c2') and x['price'] is not None and x['side'] == 'up']
    np_ = min(notice, key=lambda x: x['price']) if notice else None
    dispose_price = dp['price'] if dp else None
    # two-day plan (第一款 path): tomorrow at notice price, then price needed the day after
    plan2 = None
    if not (trig1 or trig18) and st['min_days'] == 2 and np_ and np_['code'] == 'c1':
        ros = list(p[(p.stock_id == sid)].sort_values('date').ro.tail(5))
        if len(ros) == 5:
            x1 = np_['price']; r1 = x1 / y.close - 1
            s5_2 = sum(ros[1:]) + r1
            n2 = calc.needed_prices(x1, s5_2, mkt5.get(market, 0) or 0, ind5.get((market, ind), 0) or 0, market=market, date=nxt)
            x2 = calc.round_up_tick(x1 * (1 + n2['c1_up_ret']))
            plan2 = dict(d1=NEXT[0].strftime('%m/%d'), p1=x1, d2=NEXT[1].strftime('%m/%d'), p2=round(float(x2), 2),
                         ok=bool(x2 <= calc.limit_up(x1)))
            plan2['text'] = f"{plan2['d1']} 收盤 ≥ {x1:g} 先列注意，{plan2['d2']} 收盤再 ≥ {x2:g} 就進處置" + ('' if plan2['ok'] else '（第二天要超過漲停，較難）')
    dispose_ret = dp['ret'] if dp else None
    if dp and dp['reach']: verdict = f"明天收盤 ≥ {dp['price']:g}（{dp['ret']*100:+.1f}%）就進處置"
    elif dp: verdict = f"價格路徑要漲 {dp['ret']*100:+.1f}% 才進處置，明天漲停到不了"
    elif trig1 or trig18: verdict = '差一次注意就處置'
    else: verdict = f"最快 {st['min_days']} 個交易日後處置"
    if dpc and dpc['reach'] and (not dp or dpc['price'] < dp['price']):
        verdict += f"；或收盤 ≥ {dpc['price']:g} 且爆量／高週轉"
    if plan2: verdict = plan2['text']
    if any(x['code'] == 'c6' and x['dispose'] for x in paths): verdict += '；第六款沒有價位，爆量也可能進處置'
    risk.append(dict(id=sid, name=company.get(sid, {}).get('name', sid), market=market, close=float(y.close), chg=round(float(y.ro), 4) if not pd.isna(y.ro) else None,
        s5=round(float(y.s5), 4), limit_up=float(lim), p1=need['c1_up'], p34=need['c34_up'], p1_dn=need['c1_dn'],
        vol_need=vol_need, turn_need=turn_need, vol=int(y.volume / 1000) if not pd.isna(y.volume) else None,
        c1_streak=st['c1_streak'], c18_streak=st['c18_streak'], in10=st['c18_in9'], in30=st['c18_in29'],
        trig1=bool(trig1), trig18=bool(trig18), min_days=int(st['min_days']), recent=st['recent'], recent_c1=st['recent_c1'],
        official=official, exempt=bool(exempt), in_jail=sid in jail_ids,
        offense_if='再犯' if (disp[(disp.stock_id == sid) & (disp.end >= cal_hist[-30])].shape[0]) else '初犯',
        verdict=verdict, score=score, paths=paths, dispose_price=dispose_price, dispose_ret=dispose_ret,
        plan2=plan2, notice_price=np_['price'] if np_ else None, notice_ret=np_['ret'] if np_ else None))
risk.sort(key=lambda r: (r['score'], -(r['s5'] or 0)))

# ---------- new-regime stats (TPEx full history + whatever TWSE is local) ----------
ev = disp[disp.start >= NEW].copy()
ev['offense'] = np.where(ev.second, '再犯', '初犯')
qa = load.load_quotes_all(); qa = qa[qa.date >= '2026-06-01']
pa = events.build_panel(qa)
t = events.event_table(ev, pa, pre=6, post=5)
daily = []
for off in ['初犯', '再犯']:
    x = t[t.offense == off]
    for k in range(-5, 6):
        y = x[(x.rel == k) & x.phase.isin(['pre', 'announce', 'in'])]
        if len(y) < 5: continue
        daily.append(dict(offense=off, rel=k, n=int(y.ret.count()), avg=round(float(y.ret.mean()), 4), red=round(float(y.red.mean()), 3),
                          gap=round(float(y.gap.mean()), 4), intra=round(float(y.intra.mean()), 4)))
    for k in range(1, 6):
        y = x[(x.post_day == k)]
        if len(y) < 5: continue
        daily.append(dict(offense=off, rel=f'出關+{k-1}', n=int(y.ret.count()), avg=round(float(y.ret.mean()), 4), red=round(float(y.red.mean()), 3),
                          gap=round(float(y.gap.mean()), 4), intra=round(float(y.intra.mean()), 4)))

def _brokers():
    f = os.path.join(DATA, 'brokers', 'brokers_app.json')
    if not os.path.exists(f):
        return dict(status='pending', note='分點資料回補中。')
    b = json.load(open(f, encoding='utf-8')); b['status'] = 'ready'; return b

def trade_stats(v, cost):
    v = pd.Series(v).dropna()
    if len(v) == 0: return None
    net = v - cost
    srt = net.sort_values()
    return dict(n=int(len(v)), avg=round(float(net.mean()), 4), med=round(float(net.median()), 4), win=round(float((net > 0).mean()), 3),
                p10=round(float(net.quantile(.1)), 4), avg_ex_best=round(float(srt.iloc[:-1].mean()), 4) if len(srt) > 1 else None,
                t=round(float(net.mean() / (net.std(ddof=1) / np.sqrt(len(net)))), 2) if len(net) > 2 and net.std() > 0 else None)

COST_LONG = 0.001425 * 0.6 * 2 + 0.003
COST_SHORT = stats.COST_SHORT
strat = {}
by = {k: v.set_index('rel') for k, v in t.groupby('ev')}
hold_long, hold_short_tpex2, dip = {'初犯': [], '再犯': []}, [], []
pair_long, pair_short = [], []
_MARG = {}
def _short_ok(sid, d):
    # 上櫃融資融券餘額：公告日有資料、備註沒有 X(停券) 才算借得到；沒抓到那天的檔 → 視為可（不排除）
    fn = os.path.join(DATA, 'tpex_margin', 'm_' + d.strftime('%Y%m%d') + '.json')
    if fn not in _MARG:
        try: _MARG[fn] = {r[0]: r[-1] for r in json.load(open(fn))['tables'][0]['data']}
        except Exception: _MARG[fn] = None
    m = _MARG[fn]
    if m is None: return True
    return sid in m and 'X' not in m[sid]
for evid, x in by.items():
    e = x.iloc[0]; n = int(e.n_days)
    if 0 not in x.index or n not in x.index: continue
    # 公告日收盤鎖漲停 → 買不到，改處置第 1 天開盤進場（做多才受影響）
    _prev0 = round(x.loc[0, 'close'] / (1 + x.loc[0, 'ret']), 2) if not pd.isna(x.loc[0, 'ret']) else np.nan
    _lock0 = (not pd.isna(_prev0)) and x.loc[0, 'close'] >= calc.limit_up(_prev0) - 1e-6
    _ent = x.loc[1, 'open'] if _lock0 and 1 in x.index else x.loc[0, 'close']
    r = x.loc[n, 'close'] / _ent - 1
    hold_long[e.offense].append(r)
    if e.offense == '初犯': pair_long.append((e.announce, r - COST_LONG))
    if e.offense == '再犯' and e.market == 'TPEx' and _short_ok(e.stock_id, e.announce):
        pair_short.append((e.announce, -(x.loc[n, 'close'] / x.loc[0, 'close'] - 1) - COST_SHORT))
    if e.offense == '再犯' and e.market == 'TPEx': hold_short_tpex2.append(-r)
    # dip: from announce close, first day (1..n) with low <= 0.9*c0 → buy at that price, hold 5 trading days close
    c0 = x.loc[0, 'close']; P = calc.round_dn_tick(c0 * 0.9)
    for k in range(1, n + 1):
        if k in x.index and x.loc[k, 'lo'] is not None and x.loc[k, 'close'] is not None:
            low = c0 * 0 + (1 + x.loc[k, 'lo']) * (x.loc[k, 'close'] / (1 + x.loc[k, 'ret'])) if not pd.isna(x.loc[k, 'lo']) else np.nan
            if not pd.isna(low) and low <= P:
                entry = min(P, x.loc[k, 'open'])
                if k + 5 in x.index: dip.append(x.loc[k + 5, 'close'] / entry - 1)
                break
strat['hold_long_first'] = trade_stats(hold_long['初犯'], COST_LONG)
strat['hold_long_second'] = trade_stats(hold_long['再犯'], COST_LONG)
strat['short_second_tpex'] = trade_stats(hold_short_tpex2, COST_SHORT)
strat['dip10_hold5'] = trade_stats(dip, COST_LONG)
# 處置股對鎖：同期（公告日相差 ≤2 個交易日）做多新制初犯 + 放空上櫃新制再犯（有券），等金額，報酬以總資金計
_pos = {d: i for i, d in enumerate(cal_hist)}
_pairs = [(a[0], (a[1] + b[1]) / 2) for a in pair_long for b in pair_short if a[0] in _pos and b[0] in _pos and abs(_pos[a[0]] - _pos[b[0]]) <= 2]
# 同一週的配對彼此重疊、不是獨立樣本 → 以「週平均」當一個樣本算勝率與 t
_wk = pd.Series([v for _, v in _pairs], index=pd.DatetimeIndex([d for d, _ in _pairs]).to_period('W')).groupby(level=0).mean() if _pairs else pd.Series(dtype=float)
strat['lock_pair'] = trade_stats(_wk.values, 0.0)
if strat['lock_pair']: strat['lock_pair']['pairs'] = len(_pairs)
thr = pd.read_csv(os.path.join(DATA, 'bt_threshold_trades.csv'), parse_dates=['date']) if os.path.exists(os.path.join(DATA, 'bt_threshold_trades.csv')) else pd.DataFrame()
if len(thr):
    thr = thr[thr.date >= NEW]
    strat['threshold_dt_short'] = trade_stats(thr.r_close0, 0.001425 * 0.6 * 2 + 0.0015)

# ---------- today's signal matches ----------
sig = {k: [] for k in ['hold_long_first', 'short_second_tpex', 'dip10_hold5', 'threshold_dt_short', 'avoid_short_first', 'lock_pair']}
# 對鎖配對：近 3 個交易日公告、明天還沒開始處置第 2 天的初犯(多) × 上櫃再犯(空)，至少一邊是今天公告
_recent = set(d.strftime('%Y-%m-%d') for d in cal_hist[-3:])
_ban = {r['SecuritiesCompanyCode'] for r in (jload('tpex_margin_mark', []) or []) if r.get('BannedFromMarginShortSelling') or r.get('BannedFromSBLShortSelling')}
_L = [j for j in jail if j['offense'] == '初犯' and j['announce'] in _recent and j['day'] <= 1]
_S = [j for j in jail if j['offense'] == '再犯' and j['market'] == 'TPEx' and j['announce'] in _recent and j['day'] <= 1 and j['id'] not in _ban]
for a in _L:
    for b in _S:
        if asof.strftime('%Y-%m-%d') in (a['announce'], b['announce']):
            sig['lock_pair'].append(dict(id=f"{a['id']}/{b['id']}", name=f"多{a['name']} 空{b['name']}",
                note=f"等金額：買 {a['id']}、空 {b['id']}，各自處置最後一天收盤平倉（{a['end']} / {b['end']}）；公告日收盤鎖漲停買不到就隔天開盤補"))
for j in jail:
    if j['announce'] == asof.strftime('%Y-%m-%d'):
        if j['offense'] == '初犯': sig['hold_long_first'].append(dict(id=j['id'], name=j['name'], note=f"公告收盤 {j['ann_close']:g} 買，抱到 {j['end']} 收盤"))
        if j['offense'] == '再犯' and j['market'] == 'TPEx': sig['short_second_tpex'].append(dict(id=j['id'], name=j['name'], note=f"公告收盤 {j['ann_close']:g} 空，{j['end']} 收盤回補（先確認券源）"))
    if j['dip_buy'] and j['close'] and j['day'] < j['n']:
        dist = j['close'] / j['dip_buy'] - 1
        sig['dip10_hold5'].append(dict(id=j['id'], name=j['name'], note=f"限價 {j['dip_buy']:g} 掛買（現價 {j['close']:g}，還差 {dist*100:.1f}%），成交後抱 5 天", dist=round(dist, 4)))
    if j['offense'] == '初犯' and j['day'] < j['n']:
        sig['avoid_short_first'].append(dict(id=j['id'], name=j['name'], note=f"處置第 {j['day']}/{j['n']} 天，新制初犯平均續漲，避免追空"))
for r in risk:
    if r['trig1'] and r['p1'] and not r['in_jail']:
        sig['threshold_dt_short'].append(dict(id=r['id'], name=r['name'], note=f"盤中觸及 {r['p1']:g} 可試當沖空，收盤前回補"))
sig['dip10_hold5'].sort(key=lambda x: x.get('dist', 9))

kpi = dict(next_dispose=sum(1 for r in risk if r['trig18'] or (r['trig1'] and r['p1'])), in_jail=sum(1 for j in jail if j['day'] >= 1 or j['announce'] == asof.strftime('%Y-%m-%d')),
           exit_next=sum(1 for j in jail if j['exit'] == nxt.strftime('%Y-%m-%d')), new_today=sum(1 for j in jail if j['announce'] == asof.strftime('%Y-%m-%d')))

out = dict(asof=asof.strftime('%Y-%m-%d'), next_day=nxt.strftime('%Y-%m-%d'), next_days=[d.strftime('%Y-%m-%d') for d in NEXT[:6]],
           built=dt.datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC'), rule='12/18 新制：第一款 6 日漲跌幅加總 35%、與大盤及同業差 30%',
           twse_history_days=int(twse_hist_days), kpi=kpi, risk=risk[:80], jail=jail, daily=daily, strat=strat, signals=sig,
           sample=dict(events=int(t.ev.nunique()), first=int((ev.offense == '初犯').sum()), second=int((ev.offense == '再犯').sum()),
                       markets=ev.market.value_counts().to_dict(), since=NEW.strftime('%Y-%m-%d')),
           brokers=_brokers(), touch=json.load(open(os.path.join(DATA, 'touch_study.json'), encoding='utf-8')) if os.path.exists(os.path.join(DATA, 'touch_study.json')) else None)
def clean(o):
    if isinstance(o, dict): return {k: clean(v) for k, v in o.items()}
    if isinstance(o, list): return [clean(v) for v in o]
    if isinstance(o, (np.floating,)): return None if np.isnan(o) else float(o)
    if isinstance(o, (np.integer,)): return int(o)
    if isinstance(o, float) and np.isnan(o): return None
    return o
json.dump(clean(out), open(os.path.join(OUT, 'data.json'), 'w'), ensure_ascii=False)
print('asof', out['asof'], 'risk', len(risk), 'jail', len(jail), 'kpi', kpi)
print(json.dumps(clean(strat), ensure_ascii=False))
