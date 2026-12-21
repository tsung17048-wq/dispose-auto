"""Distribution stats + simple strategy backtests on disposal events."""
import sys, os, pandas as pd, numpy as np
sys.path.insert(0, os.path.dirname(__file__))
import load, events
COST_SHORT = 0.001425 * 0.6 * 2 + 0.003 + 0.0005   # fee(6折)x2 + tax + borrow/slippage allowance
COST_DT = 0.001425 * 0.6 * 2 + 0.0015

def summarize(t, by):
    g = t.groupby(by)
    return pd.DataFrame({'n': g.ret.count(), 'avg_ret%': g.ret.mean() * 100, 'med_ret%': g.ret.median() * 100,
                         'red%': g.red.mean() * 100, 'avg_gap%': g.gap.mean() * 100, 'avg_intra%': g.intra.mean() * 100,
                         'avg_cum%': g.cum.mean() * 100}).round(2)

def strategies(t):
    """Per-event trade returns (short side positive = profit for short)."""
    out = []
    for ev, x in t.groupby('ev'):
        x = x.set_index('rel'); e = x.iloc[0]; n = int(e.n_days)
        if 0 not in x.index or 1 not in x.index: continue
        c0 = x.loc[0, 'close']; o1 = x.loc[1, 'open']
        r = dict(ev=ev, stock_id=e.stock_id, market=e.market, regime=e.regime, second=e.second,
                 minutes=e.minutes, daytrade_rule=e.daytrade_rule, n=n, announce=e.announce,
                 pre5=(c0 / x.loc[-5, 'close'] - 1) if -5 in x.index else np.nan)
        if n in x.index:
            cn = x.loc[n, 'close']
            r['S1_short_close0_to_end'] = -(cn / c0 - 1)          # short at announce close, cover last disposal day close
            r['S2_short_open1_to_end'] = -(cn / o1 - 1)           # short first disposal open
            r['S3_day1_intraday_short'] = -(x.loc[1, 'close'] / o1 - 1)
        if n + 1 in x.index:
            ox = x.loc[n + 1, 'open']; cx = x.loc[n + 1, 'close']
            r['S4_exitday_intraday_short'] = -(cx / ox - 1)        # 出關日 開空收平
            r['S5_exitday_gap'] = ox / x.loc[n, 'close'] - 1
            if n + 5 in x.index: r['S6_short_exit_open_hold5'] = -(x.loc[n + 5, 'close'] / ox - 1)
        out.append(r)
    return pd.DataFrame(out)

def strat_summary(s, by=None):
    cols = [c for c in s.columns if c.startswith('S')]
    def f(d):
        rec = {}
        for c in cols:
            v = d[c].dropna()
            if len(v) == 0: continue
            cost = COST_DT if 'intraday' in c else (0 if 'gap' in c else COST_SHORT)
            rec[(c, 'n')] = len(v); rec[(c, 'avg%')] = v.mean() * 100; rec[(c, 'net%')] = (v.mean() - cost) * 100
            rec[(c, 'win%')] = (v > cost).mean() * 100
        return pd.Series(rec)
    if by is None: return f(s).unstack().round(2)
    return s.groupby(by).apply(f).round(2)

if __name__ == '__main__':
    pd.set_option('display.width', 250); pd.set_option('display.max_columns', 40)
    ev = load.load_disposals(); q = load.load_quotes_all(); p = events.build_panel(q)
    t = events.event_table(ev, p)
    print('events with prices:', t.ev.nunique())
    print(summarize(t[t.phase.isin(['pre', 'announce', 'in'])], ['regime', 'rel']))
    print(summarize(t[t.phase == 'post'], ['regime', 'post_day']))
    s = strategies(t)
    print(strat_summary(s))
    print(strat_summary(s, ['regime', 'second']))
