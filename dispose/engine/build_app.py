"""產生處置雷達的 data.json。

所有規則判斷都交給 rule_engine（規則表 rules.json）；這裡只負責：
資料整理 → 每檔明天的價位表（逐檔位掃描）→ 處置中／出關 → 新制逐日漲跌統計 → 輸出。
"""
import sys, os, json, re, datetime as dt
import pandas as pd, numpy as np
sys.path.insert(0, os.path.dirname(__file__))
import load, calc, rule_engine as RE, daytrade as DT

DATA = load.DATA; LIVE = os.path.join(DATA, 'live'); OUT = os.path.join(DATA, 'app')
os.makedirs(OUT, exist_ok=True)
NEW = load.NEW_DISPOSAL_REGIME              # 2026-08-10 處置新制
SSF = set()   # 期交所官方股票期貨標的（處置配對儀表板每日更新的清單；用最新清單，不回溯歷史成分）
try: SSF = {r['StockCode'] for r in json.load(open('/mnt/project-files/dispose_pairs/data/taifex/lists_latest.json'))['SSFLists']}
except Exception: pass
RULE_1218 = pd.Timestamp('2026-12-18')      # 注意第一款新門檻（官方公告實證）


def jload(name, default=None):
    try: return json.load(open(os.path.join(LIVE, f'{name}_latest.json')))
    except Exception: return default


# ---------- reference data ----------
company = {}
for f, k, nm, ind in [('twse_company.json', '公司代號', '公司簡稱', '產業別'),
                      ('tpex_company.json', 'SecuritiesCompanyCode', 'CompanyAbbreviation', 'SecuritiesIndustryCode')]:
    try:
        for d in json.load(open(os.path.join(DATA, f))):
            company[d[k]] = dict(name=d[nm], ind=d[ind], market='TWSE' if f.startswith('twse') else 'TPEx')
    except Exception: pass
cap_shares = {}
try:
    for d in json.load(open(os.path.join(DATA, 'twse_company.json'))):
        cap_shares[d['公司代號']] = float(str(d['實收資本額']).replace(',', '')) / (float((re.sub(r'[^0-9.]', '', str(d.get('普通股每股面額') or '')) or '10') or 10) or 10)
except Exception: pass
PE = {}
for r in (jload('twse_pe', []) or []): PE[r.get('Code')] = (load._num(r.get('PEratio')), load._num(r.get('PBratio')))
for r in (jload('tpex_pe', []) or []): PE[r.get('SecuritiesCompanyCode')] = (load._num(r.get('PriceEarningRatio')), load._num(r.get('PriceBookRatio')))


def holidays():
    """官方假日表；「春節前最後交易日」照常交易，描述裡寫的市場無交易日才是休市。"""
    h = set()
    for x in jload('twse_holiday', []) or []:
        nm, desc = x.get('Name', ''), x.get('Description', '')
        if '開始交易' in nm: continue
        if '最後交易' in nm:
            y = load.roc(x['Date']).year
            for mm, dd in re.findall(r'(\d+)月(\d+)日', desc): h.add(pd.Timestamp(y, int(mm), int(dd)))
            continue
        if '無交易' in nm + desc or '放假' in desc or '補假' in desc: h.add(load.roc(x['Date']))
    h |= {pd.Timestamp('2026-12-25')}   # 行憲紀念日；openapi 只有明年的假日表
    return h


# ---------- load ----------
att = load.load_attention()
disp = load.load_disposals()
C2D = RE.c2_only_disposals(att, disp)   # 第二款除外：60 日內最近一次處置只因第二款
q = load.load_quotes_all()
q = q[q.date >= '2026-03-01']
SEED = dict(a60={}, mkt5=None, ind5={})
_sf = os.path.join(DATA, 'twse_backfill', 'seed_20261218.txt')
if os.path.exists(_sf):   # 上市行情種子（筆電瀏覽器回補）：12/10~12/18 收盤、第二款基期日收盤、60 日均量
    _rows, _hdr = [], {}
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
    q = pd.concat([q, _sd], ignore_index=True)
mkmap = {k: v['market'] for k, v in company.items()}
q['market'] = q.stock_id.map(mkmap).fillna(q.get('market'))
if 'shares' not in q: q['shares'] = np.nan
q['shares'] = q.shares.fillna(q.stock_id.map(cap_shares))
q = q.sort_values(['stock_id', 'date']).reset_index(drop=True)
# 兩市場行情對齊到同一天（例如上市先出、上櫃還沒出時，不能混用）
q = q[q.date <= q.groupby('market').date.max().min()].reset_index(drop=True)
ind_map = {k: v['ind'] for k, v in company.items()}
p, MK, IK = RE.features(q, ind_map, PE)
asof = p.date.max()
cal_hist = [pd.Timestamp(x) for x in sorted(p[p.market == 'TPEx'].date.unique())]
pos = {d: i for i, d in enumerate(cal_hist)}
hol = holidays()


def next_tdays(d, n):
    out, x = [], pd.Timestamp(d)
    while len(out) < n:
        x += pd.Timedelta(days=1)
        if x.weekday() < 5 and x not in hol: out.append(x)
    return out


NEXT = next_tdays(asof, 12); nxt = NEXT[0]
cal_all = cal_hist + NEXT
today = p[p.date == asof].set_index('stock_id')
by_stock = {k: v.set_index('date') for k, v in p.groupby('stock_id')}


# 明天的大盤、同業（假設明天持平：明天的 6 日加總平均＝今天的 5 日加總平均）
def mkt_today(market):
    t = p[(p.date == asof) & (p.market == market)]
    m6 = t.s5.mean()
    if market == 'TWSE' and t.s5.notna().sum() < 500 and SEED['mkt5'] is not None: m6 = SEED['mkt5']
    k = (market, asof)
    return dict(m6=m6, mult=MK.loc[k].m_mult if k in MK.index else 1.0, turn=MK.loc[k].m_turn if k in MK.index else 0.0, n=int(t.s5.notna().sum()))


MT = {m: mkt_today(m) for m in ('TWSE', 'TPEx')}
_t = p[p.date == asof]
IND6 = _t.groupby(['market', 'ind']).s5.mean().to_dict(); INDN = _t.groupby(['market', 'ind']).s5.count().to_dict()
if MT['TWSE']['n'] < 500:
    for k_, v_ in SEED['ind5'].items(): IND6[('TWSE', k_)] = v_; INDN[('TWSE', k_)] = max(INDN.get(('TWSE', k_), 0), 5)


def base_returns(sid):
    """第二款：明天的 n 日起迄報酬 = (1+base)×(明天價/今天價)−1；base 用漲跌價差串（排除除權息），上市種子用收盤比。"""
    s = by_stock.get(sid); out = {}
    if s is None: return out
    for n, _, _ in RE.COM['c2']:
        i0 = len(cal_hist) - 1 - (n - 2)
        if i0 < 0: continue
        d0 = cal_hist[i0]
        if d0 not in s.index: continue
        seg = s.loc[d0:asof]
        if len(seg) == len(cal_hist) - i0: out[n] = float(np.expm1(s.cl.loc[asof] - s.cl.loc[d0]))
        else: out[n] = float(s.close.loc[asof] / s.close.loc[d0] - 1)
    return out


def window_means():
    res = {}
    for n, _, _ in RE.COM['c2']:
        i0 = len(cal_hist) - 1 - (n - 2)
        if i0 < 0: continue
        a = p[p.date == cal_hist[i0]].set_index('stock_id').cl
        b = p[p.date == asof].set_index('stock_id')
        b = b.assign(r=np.expm1(b.cl - a.reindex(b.index)))
        res[n] = dict(m=b.groupby('market').r.mean().to_dict(), i=b.groupby(['market', 'ind']).r.mean().to_dict())
    return res


WM = window_means()


# ---------- notice state ----------
def notice_flags(sid, since=None, last=30):
    a = att[att.stock_id == sid].set_index('date')
    days = [d for d in cal_hist if (since is None or d > since)][-last:]
    c1 = [bool(d in a.index and a.loc[d].c1) for d in days]
    c18 = [bool(d in a.index and a.loc[d].c1to8) for d in days]
    c13 = [bool(d in a.index and 13 in a.loc[d].clauses) for d in days]
    return days, c1, c18, c13


def state_for(sid):
    ann = disp[disp.stock_id == sid].announce.dropna()
    days, c1, c18, _ = notice_flags(sid, since=ann.max() if len(ann) else None)
    st = calc.notice_state(c1, c18)
    st['recent'] = [d.strftime('%m/%d') for d, x in zip(days, c18) if x][-12:]
    st['recent_c1'] = [d.strftime('%m/%d') for d, x in zip(days, c1) if x][-12:]
    _, c1_30, _, c13_all = notice_flags(sid, since=None, last=30)   # 第二款除外看完整 30 個營業日
    st['had_c1_30'] = any(c1_30); st['dt13_recent'] = any(c13_all[-6:])
    return st


def next_after(d):
    return next((x for x in cal_all if x > d), d + pd.Timedelta(days=1))


# ---------- 處置中 / 出關 ----------
jail = {}
for _, e in disp[(disp.end >= asof) | (disp.announce == asof)].sort_values('start').iterrows():
    sid = e.stock_id
    end = disp[(disp.stock_id == sid) & (disp.end >= asof)].end.max()
    first = jail.get(sid)
    start = min(e.start, pd.Timestamp(first['start'])) if first else e.start
    exit_day = next_after(end)
    tdays = [d for d in cal_all if start <= d <= end]
    s = by_stock.get(sid)
    c_ann = s.close.get(e.announce, np.nan) if s is not None else np.nan
    c_now = s.close.get(asof, np.nan) if s is not None else np.nan
    jail[sid] = dict(id=sid, name=company.get(sid, {}).get('name', e['name']), market=e.market, announce=e.announce.strftime('%Y-%m-%d'),
        start=start.strftime('%Y-%m-%d'), end=end.strftime('%Y-%m-%d'), exit=exit_day.strftime('%Y-%m-%d'),
        n=len(tdays), day=sum(1 for d in tdays if d <= asof), measure=e.measure,
        offense='再犯' if (e.second or first) else '初犯', manual=bool(e.manual),
        minutes=None if pd.isna(e.minutes) else float(e.minutes), reason=e.reason,
        ret=None if pd.isna(c_ann) or pd.isna(c_now) else round(c_now / c_ann - 1, 4),
        close=None if pd.isna(c_now) else float(c_now), maybe_extend=bool(e.announce >= RULE_1218))
jail = list(jail.values())
jail_ids = {j['id'] for j in jail}


# ---------- 明天的價位表（逐檔位掃描） ----------
def segments(rows):
    """把逐檔位結果壓成區段 [起價, 迄價, 款別, 三四款價格條件]。"""
    seg = []
    for px, r, cl, ok in rows:
        if seg and seg[-1][2] == cl and seg[-1][3] == ok: seg[-1][1] = px
        else: seg.append([px, px, cl, ok])
    return seg


def plan_for(sid):
    if sid not in today.index: return None
    y = today.loc[sid]; market = y.market if isinstance(y.market, str) else mkmap.get(sid, 'TPEx')
    if y.s5 != y.s5 or y.close != y.close: return None
    st = state_for(sid)
    ind = ind_map.get(sid); m = MT[market]
    i6 = IND6.get((market, ind), np.nan); i_n = INDN.get((market, ind), 0)
    pe, pb = PE.get(sid, (np.nan, np.nan))
    s = by_stock[sid]; i_now = s.index.get_loc(asof)
    close6_next = s.close.iloc[i_now - 4] if i_now >= 4 else np.nan
    mw = {n: WM[n]['m'].get(market, 0) for n in WM}; iw = {n: WM[n]['i'].get((market, ind), np.nan) for n in WM}
    avg60 = y.avg60 if y.avg60 == y.avg60 else SEED['a60'].get(sid, np.nan)
    shares = y.shares if y.shares == y.shares else cap_shares.get(sid)
    sc = RE.scan(market, nxt, close=float(y.close), s5=float(y.s5), close6_next=close6_next, m6=m['m6'], i6=i6, ind_n=i_n, pe=pe,
                 base_w=base_returns(sid), mw=mw, iw=iw, avg60=avg60, shares=shares, m_mult=m['mult'], m_turn=m['turn'], had_c1_30=st['had_c1_30'],
                 c2_disp_60=RE.c2_disp_flag(C2D.get((market, sid)), nxt, {**pos, nxt: len(pos)}))
    trig1, trig18 = st['trig_if_c1'], st['trig_if_c18']
    lim_u, lim_d = calc.limit_up(y.close), calc.limit_dn(y.close)
    ret = lambda px: None if px is None else round(px / y.close - 1, 4)
    disp_up = sc['c1_up'] if trig1 else None
    if trig18: disp_up = min([x for x in (sc['c1_up'], sc['c2_up']) if x is not None], default=None)
    disp_dn = sc['c1_dn'] if (trig1 or trig18) else None
    notice_up = min([x for x in (sc['c1_up'], sc['c2_up']) if x is not None], default=None)
    plan2 = None   # 兩天路線（第一款）：明天收在列注意價，後天要收多少
    if not (trig1 or trig18) and st['min_days'] == 2 and sc['c1_up'] is not None:
        ros = list(s.ro.loc[:asof].tail(5))
        if len(ros) == 5:
            x1 = sc['c1_up']
            sc2 = RE.scan(market, NEXT[1], close=x1, s5=sum(ros[1:]) + x1 / y.close - 1, close6_next=s.close.iloc[i_now - 3] if i_now >= 3 else np.nan,
                          m6=m['m6'], i6=i6, ind_n=i_n, pe=pe, had_c1_30=True)
            if sc2['c1_up'] is not None: plan2 = dict(d1=NEXT[0].strftime('%m/%d'), p1=x1, d2=NEXT[1].strftime('%m/%d'), p2=sc2['c1_up'])
    c6_risk = bool(pb == pb and pb >= RE.COM['c6_pb'] and (pe != pe or pe <= 0 or pe >= RE.COM['c6_pe']))
    D1 = nxt.strftime('%m/%d')
    if sc['always'] and (trig1 or trig18): verdict = f'{D1} 不論漲跌都會列注意 → 進處置'
    elif disp_up is not None: verdict = f'{D1} 收盤 ≥ {disp_up:g}（{ret(disp_up)*100:+.1f}%）就進處置'
    elif trig18: verdict = f'{D1} 再列任一款注意就進處置（價格路徑漲停也到不了，看量）'
    elif trig1: verdict = f'{D1} 再列第一款就進處置，但漲停也到不了'
    elif plan2 and sc['always']: verdict = f"{plan2['d1']} 不論漲跌都會再列注意；{plan2['d2']} 收盤 ≥ {plan2['p2']:g} 就進處置（以 {plan2['d1']} 跌停 {plan2['p1']:g} 估）"
    elif plan2: verdict = f"{plan2['d1']} 收盤 ≥ {plan2['p1']:g} 先列注意，{plan2['d2']} 再 ≥ {plan2['p2']:g} 就進處置"
    else: verdict = f"最快 {st['min_days']} 個交易日後處置"
    if (trig1 or trig18) and disp_dn is not None and not sc['always']: verdict += f'；跌到 ≤ {disp_dn:g} 也會'
    if trig18 and sc['c34_up'] is not None and (disp_up is None or sc['c34_up'] < disp_up): verdict += f"；或收盤 ≥ {sc['c34_up']:g} 且爆量"
    if c6_risk and trig18: verdict += '；第六款沒有價位，爆量也可能進處置'
    offense_if = '再犯' if sid in jail_ids or len(disp[(disp.stock_id == sid) & (disp.end >= cal_hist[-30])]) else '初犯'
    return dict(id=sid, name=company.get(sid, {}).get('name', sid), market=market, close=float(y.close), chg=None if y.ro != y.ro else round(float(y.ro), 4),
        s5=round(float(y.s5), 4), limit_up=float(lim_u), limit_dn=float(lim_d), vol=None if y.volume != y.volume else int(y.volume / 1000),
        c1_up=sc['c1_up'], c1_dn=sc['c1_dn'], c2_up=sc['c2_up'], c34_up=sc['c34_up'], c34_dn=sc['c34_dn'], vol3=sc['vol3'], vol4=sc['vol4'],
        dispose_price=disp_up, dispose_ret=ret(disp_up), dispose_dn=disp_dn, notice_price=notice_up, notice_ret=ret(notice_up),
        always=bool(sc['always']), table=segments(sc['rows']), plan2=plan2, c6_risk=c6_risk,
        c1_streak=st['c1_streak'], c18_streak=st['c18_streak'], in10=st['c18_in9'], in30=st['c18_in29'],
        trig1=bool(trig1), trig18=bool(trig18), min_days=int(st['min_days']), recent=st['recent'], recent_c1=st['recent_c1'],
        days_if=7 if st['dt13_recent'] else 5, in_jail=sid in jail_ids, offense_if=offense_if, verdict=verdict,
        score=st['min_days'] - (0.5 if trig18 else 0) - (0.3 if disp_up is not None else 0))


cand = set(att[att.date >= cal_hist[-30]].stock_id) | set(today[today.s5.abs() >= 0.15].index) | jail_ids
# 2026-12-29 用戶決定：「可能進處置」預測與試算停用（名單和預測改看注意王）。只保留處置紀錄與每日漲跌統計。
# 要恢復就把 PREDICT 改回 True。
PREDICT = False
if not PREDICT: cand = set()
risk = [r for r in (plan_for(s) for s in sorted(cand)) if r]
risk = [r for r in risk if r['trig1'] or r['trig18'] or r['min_days'] <= 3 or r['notice_price'] is not None or r['in_jail'] or abs(r['s5']) >= 0.15]
risk.sort(key=lambda r: (r['score'], -(r['s5'] or 0)))

# ---------- 第十三款（當沖占比）：看資料日的當沖量，所以今晚就能列出下個交易日的名單 ----------
D13 = DT.next_list(DT.features(p), att, asof, nxt, cal_hist)
for r in D13['hit'] + D13['near']:
    r['name'] = company.get(r['id'], {}).get('name', r['id'])
_h13 = {r['id'] for r in D13['hit']}
for r in risk:
    r['d13_next'] = r['id'] in _h13
    if r['d13_next']: r['days_if'] = 7


# ---------- 新制處置逐日漲跌（每檔一列） ----------
def event_rows():
    ev = disp[(disp.start >= NEW) & ~disp.manual].sort_values(['stock_id', 'start'])
    merged = []
    for sid, g in ev.groupby('stock_id'):
        cur = None
        for e in g.itertuples():
            if cur and e.start <= next_after(cur['end']):   # 處置中又被關：合成一列，延長到最後的迄日
                cur['end'] = max(cur['end'], e.end); cur['second'] = True
            else:
                if cur: merged.append(cur)
                cur = dict(stock_id=sid, market=e.market, name=company.get(sid, {}).get('name', e.name), announce=e.announce,
                           start=e.start, end=e.end, second=bool(e.second), reason=str(e.reason))
        if cur: merged.append(cur)
    rows, dirs = [], []
    CNUM = '零一二三四五六七八九十'
    cn = lambda k: CNUM[k] if k <= 10 else '十' + CNUM[k - 10]
    def why(e):
        # 處置原因：官方「處置條件」決定看幾天；這幾天內的注意款別合起來；漲跌看注意原文「漲幅／跌幅」，沒有就看這段期間股價方向
        r = e['reason']
        N = 30 if '30' in r else 10 if ('10' in r or '十個' in r) else 5 if ('5' in r or '五' in r) else 3
        dts = [d for d in cal_all if d <= e['announce']][-N:]
        a = att[(att.stock_id == e['stock_id']) & (att.date >= dts[0]) & (att.date <= e['announce'])] if dts else att.iloc[:0]
        cnt = {}
        for cl in a.clauses:
            for k in cl: cnt[k] = cnt.get(k, 0) + 1
        txt = ' '.join(a['info'].astype(str))
        up, dn = '漲幅' in txt, '跌幅' in txt
        if up != dn: direction = '漲' if up else '跌'
        else:
            s0 = by_stock.get(e['stock_id']); direction = None
            if s0 is not None and dts:
                c1 = s0.close.get(e['announce']); c0 = s0.close[s0.index <= dts[0]]
                if c1 == c1 and len(c0): direction = '漲' if c1 >= c0.iloc[-1] else '跌'
        rule = ('連3日' if N == 3 else '連5日' if N == 5 else '10日6次' if N == 10 else '30日12次') + ('＋當沖' if '沖' in r else '')
        cls = '、'.join(cn(k) for k in sorted(cnt) if k > 0)
        return dict(rule=rule, clauses=(cls + '款') if cls else '', cl_count={str(k): v for k, v in sorted(cnt.items())}, dir=direction)
    for e in merged:
        s = by_stock.get(e['stock_id'])
        dd = [d for d in cal_all if e['start'] <= d <= e['end']]
        ex = [d for d in cal_all if d > e['end']][:3]
        def cell(d):
            if d > asof: return None
            if s is None or d not in s.index: return '—'
            r = s.ro.get(d)
            if r != r: return '—'
            c = s.close.loc[d]; ch = s.chg.loc[d]
            prev = c - ch if ch == ch else c / (1 + r)
            lim = 'U' if c >= calc.limit_up(prev) - 1e-9 else ('D' if c <= calc.limit_dn(prev) + 1e-9 else '')
            return [int(round(r * 100)), lim, float(r)]
        a = cell(e['announce'])
        if not isinstance(a, list): continue
        days = [cell(d) for d in dd]; exits = [cell(d) for d in ex]
        seq = [c for c in days + exits if isinstance(c, list)]
        cum = float(np.prod([1 + c[2] for c in seq]) - 1) if seq else None   # 公告日收盤 → 最後一格收盤
        sl = lambda c: c[:2] + [1 if c[2] > 0 else -1 if c[2] < 0 else 0] if isinstance(c, list) else c   # [四捨五入%, 漲跌停, 真正方向]
        off = '再犯' if e['second'] else '初犯'
        rows.append(dict(id=e['stock_id'], name=e['name'], market=e['market'], offense=off,
            announce=e['announce'].strftime('%Y-%m-%d'), start=e['start'].strftime('%Y-%m-%d'), end=e['end'].strftime('%Y-%m-%d'),
            n_days=len(dd), post1218=bool(e['announce'] >= RULE_1218), ssf=e['stock_id'] in SSF, why=why(e), a=sl(a), d=[sl(c) for c in days], x=[sl(c) for c in exits],
            cum=None if cum is None else int(round(cum * 100))))
        sg = lambda c: (1 if c[2] > 0 else -1 if c[2] < 0 else 0) if isinstance(c, list) else None   # 上漲機率用真正的方向
        dirs.append(dict(offense=off, cells=[sg(a)] + [sg(c) for c in days[:7]] + [None] * (7 - min(7, len(days))) + [sg(c) for c in exits] + [None] * (3 - len(exits))))
    order = sorted(range(len(rows)), key=lambda i: rows[i]['announce'], reverse=True)
    return [rows[i] for i in order], dirs, len(merged)


EV, DIRS, n_merged = event_rows()
labels = ['公告日'] + [f'處置第 {i} 天' for i in range(1, 8)] + ['出關當天', '出關第 2 天', '出關第 3 天']
UPT = []
for li, lab in enumerate(labels):
    rec = dict(label=lab)
    for off in ('初犯', '再犯'):
        v = [d['cells'][li] for d in DIRS if d['offense'] == off and d['cells'][li] is not None]
        rec[off] = dict(up=sum(x > 0 for x in v), down=sum(x < 0 for x in v), flat=sum(x == 0 for x in v), n=len(v))
    UPT.append(rec)


# ---------- 稽核、重播結果 ----------
REP = os.path.join(DATA, '..', 'reports')
def rload(n):
    try: return json.load(open(os.path.join(REP, n), encoding='utf-8'))
    except Exception: return None
replay = rload('replay_latest.json'); audit = rload('audit_latest.json')
if replay: replay.pop('dispose_detail', None)


def _brokers():
    f = os.path.join(DATA, 'brokers', 'brokers_app.json')
    if not os.path.exists(f): return dict(status='pending', note='分點資料回補中。')
    b = json.load(open(f, encoding='utf-8')); b['status'] = 'ready'; return b


src_dates = {}
for m in ('TWSE', 'TPEx'):
    src_dates[f'{m}_quotes'] = str(p[p.market == m].date.max().date())
    src_dates[f'{m}_attention'] = str(att[att.market == m].date.max().date())
    _dd = disp[disp.market == m].announce.max()
    # 今天沒有新處置、但官網已更新到今天（上市看「資訊更新日期」、上櫃看「本日無處置資料」）→ 也算今天的資料
    _ck = load.official_twse_punish()[1] if m == 'TWSE' else load.official_tpex_disposal_checked()
    if _ck is not None: _dd = max(_dd, min(_ck, asof))
    src_dates[f'{m}_disposal'] = str(_dd.date())

kpi = dict(next_dispose=sum(1 for r in risk if (r['dispose_price'] is not None and r['dispose_price'] <= r['limit_up']) or (r['always'] and (r['trig1'] or r['trig18']))),
           in_jail=sum(1 for j in jail if pd.Timestamp(j['end']) >= nxt), exit_next=sum(1 for j in jail if j['exit'] == nxt.strftime('%Y-%m-%d')),
           new_today=sum(1 for j in jail if j['announce'] == asof.strftime('%Y-%m-%d')))

rp13 = rload('daytrade_replay.json')
out = dict(predict=PREDICT, d13=D13, d13_replay=rp13.get('summary') if rp13 else None, asof=asof.strftime('%Y-%m-%d'), next_day=nxt.strftime('%Y-%m-%d'), next_days=[d.strftime('%Y-%m-%d') for d in NEXT[:8]],
           built=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
           rule='注意第一款：2026-12-18 起 6 日漲跌幅加總超過 35%、比大盤及同業多 30%（之前上市 32%、上櫃 30%，差 20%，另有價差條款）',
           recon=(json.load(open(os.path.join(DATA, '..', 'reconcile', 'summary.json'))) if os.path.exists(os.path.join(DATA, '..', 'reconcile', 'summary.json')) else None),
           rules_catalog=dict(note_twse=RE.RJ.get('_note_twse', ''), clauses=RE.RJ.get('clauses', []), versions=[dict(market=v['market'], **{'from': v['from'], 'to': v['to']}, source=v.get('source'), params={k: v2 for k, v2 in v['params'].items() if not k.startswith('_')}) for v in RE.RJ.get('versions', [])], dispose=RE.RJ.get('dispose_versions', []), c1=[dict(market=r['market'], **{'from': r['from'], 'to': r['to']}, **r['c1']) for r in RE.RJ['rules']]),
           src_dates=src_dates, kpi=kpi, risk=risk[:90], jail=jail, events=EV, up_table=UPT,
           sample=dict(events=len(EV), merged=n_merged, first=sum(r['offense'] == '初犯' for r in EV), second=sum(r['offense'] == '再犯' for r in EV),
                       markets={m: sum(r['market'] == m for r in EV) for m in ('TWSE', 'TPEx')}, since=NEW.strftime('%Y-%m-%d')),
           replay=replay, audit=dict(calendar=audit.get('calendar'), rule_effective=audit.get('rule_effective', {}).get('conclusion'),
                                     twse_quotes=audit.get('twse_quotes', {}).get('note')) if audit else None,
           brokers=_brokers())


def clean(o):
    if isinstance(o, dict): return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [clean(v) for v in o]
    if isinstance(o, np.bool_): return bool(o)
    if isinstance(o, np.integer): return int(o)
    if isinstance(o, (float, np.floating)): return None if np.isnan(o) else round(float(o), 4)
    return o


tmp = os.path.join(OUT, 'data.json.tmp')
json.dump(clean(out), open(tmp, 'w'), ensure_ascii=False)
os.replace(tmp, os.path.join(OUT, 'data.json'))
print('asof', out['asof'], 'next', out['next_day'], 'risk', len(risk), 'jail', len(jail), 'events', len(EV), 'kpi', kpi)

# ---------- 盤中預警用（watch/ 讀這個檔）：全部候選股的逐檔位表，不截斷 ----------
watch = dict(asof=out['asof'], next_day=out['next_day'], built=out['built'], d13=D13, stocks=risk, retired=not PREDICT,
             params=dict(c1=RE.rule('TWSE', nxt)['c1']))
tmp = os.path.join(OUT, 'watch.json.tmp')
json.dump(clean(watch), open(tmp, 'w'), ensure_ascii=False, separators=(',', ':'))
os.replace(tmp, os.path.join(OUT, 'watch.json'))
print('watch', len(risk), '檔；第十三款', D13['notice_date'], len(D13['hit']), '檔，尚未公布', D13['pending'])
