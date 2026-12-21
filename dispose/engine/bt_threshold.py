"""Backtest: 試空 at the predicted 進處置價 on the day a c1 notice would complete a disposal trigger.
No look-ahead: state uses notices up to T-1 and prices up to T-1; entry if day-T high touches threshold."""
import sys, os, json, pandas as pd, numpy as np
sys.path.insert(0, os.path.dirname(__file__)); import load, events, calc

def industry_map():
    m = {}
    for f, k, v in [('twse_company.json', '公司代號', '產業別'), ('tpex_company.json', 'SecuritiesCompanyCode', 'SecuritiesIndustryCode')]:
        fp = os.path.join(load.DATA, f)
        if os.path.exists(fp):
            for d in json.load(open(fp)): m[d[k]] = d[v]
    return m

def prepare(q, market_of):
    p = events.build_panel(q)
    p['market'] = p.stock_id.map(market_of).fillna(p.get('market'))
    p['ro'] = np.where(p.get('chg').notna() if 'chg' in p else False, p.get('chg') / (p.close - p.get('chg')), p.ret) if 'chg' in p else p.ret
    p['ind'] = p.stock_id.map(industry_map())
    g = p.groupby('stock_id').ro
    p['s5'] = g.transform(lambda s: s.rolling(5).sum())            # last 5 days incl today
    p['mkt5'] = p.groupby(['date', 'market']).s5.transform('mean')
    p['ind5'] = p.groupby(['date', 'market', 'ind']).s5.transform('mean')
    p['close6'] = p.groupby('stock_id').close.shift(5)               # close 5 days before today → base for spread tomorrow
    return p

def run(att, disp, p, markets=('TPEx', 'TWSE')):
    cal = pd.DatetimeIndex(sorted(p.date.unique()))
    trades = []
    by = {k: v.set_index('date') for k, v in p.groupby('stock_id')}
    for sid, g in att.groupby('stock_id'):
        if sid not in by: continue
        px = by[sid]; mk = g.market.iloc[0]
        if mk not in markets: continue
        g = g.set_index('date').reindex(cal)
        c1 = g.c1.fillna(False).values.astype(bool); c18 = g.c1to8.fillna(False).values.astype(bool)
        ann = set(disp[disp.stock_id == sid].announce)
        reset = -1
        for i in range(1, len(cal)):
            prev = cal[i - 1]; day = cal[i]
            if cal[i - 1] in ann: reset = i - 1
            if prev not in px.index or day not in px.index: continue
            st = calc.notice_state(c1[reset + 1:i], c18[reset + 1:i])
            if not st['trig_if_c1']: continue
            y = px.loc[prev]
            if pd.isna(y.s5) or pd.isna(y.close): continue
            # tomorrow's 6-day sum = s5(prev, which covers prev-4..prev) + r_today ; need s5 over prev-4..prev
            need = calc.needed_prices(y.close, y.s5, 0 if pd.isna(y.mkt5) else y.mkt5, 0 if pd.isna(y.ind5) else y.ind5, market=mk, date=day)
            P = need['c1_up']
            if P is None: continue
            t = px.loc[day]
            if t.high < P: continue
            entry = max(P, t.open)
            j = px.index.get_loc(day)
            nxt = px.iloc[j + 1] if j + 1 < len(px) else None
            nx2 = px.iloc[j + 2] if j + 2 < len(px) else None
            trades.append(dict(stock_id=sid, market=mk, date=day, P=P, entry=entry, open=t.open, close=t.close, high=t.high,
                limit_up=calc.limit_up(y.close), closed_above=t.close >= P, disposed=day in ann,
                r_close0=-(t.close / entry - 1),
                r_open1=-(nxt.open / entry - 1) if nxt is not None else np.nan,
                r_close1=-(nxt.close / entry - 1) if nxt is not None else np.nan,
                r_close2=-(nx2.close / entry - 1) if nx2 is not None else np.nan,
                second=st['c1_streak'] < 2 and False, streak=st['c1_streak']))
    return pd.DataFrame(trades)

if __name__ == '__main__':
    pd.set_option('display.width', 220)
    att = load.load_attention(); disp = load.load_disposals(); q = load.load_quotes_all()
    mo = dict(zip(att.stock_id, att.market)); mo.update(dict(zip(disp.stock_id, disp.market)))
    q = q[q.date <= q[q.stock_id.isin(['6488', '5347', '2330'])].date.max()]
    p = prepare(q, mo)
    tr = run(att, disp, p)
    tr.to_csv(os.path.join(load.DATA, 'bt_threshold_trades.csv'), index=False)
    tr['regime'] = np.where(tr.date >= load.NEW_DISPOSAL_REGIME, 'new', 'old')
    tr['at_limit'] = tr.entry >= tr.limit_up - 1e-9
    cols = ['r_close0', 'r_open1', 'r_close1', 'r_close2']
    print('trades', len(tr), 'disposed share', tr.disposed.mean().round(3))
    for by in [['regime'], ['regime', 'disposed'], ['regime', 'at_limit']]:
        g = tr.groupby(by)
        print(pd.concat({'n': g.size(), **{c: g[c].mean() * 100 for c in cols}, **{c + '_win': g[c].apply(lambda v: (v > 0.006).mean() * 100) for c in cols}}, axis=1).round(2))
