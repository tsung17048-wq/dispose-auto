"""Event study of disposal (處置) episodes."""
import pandas as pd, numpy as np

def build_panel(q):
    q = q.sort_values(['stock_id', 'date']).copy()
    g = q.groupby('stock_id')
    q['prev_close'] = g.close.shift(1)
    q['ret'] = q.close / q.prev_close - 1
    q['gap'] = q.open / q.prev_close - 1
    q['intra'] = q.close / q.open - 1
    q['red'] = (q.close > q.open).astype(float)
    q['hi_ret'] = q.high / q.prev_close - 1
    q['lo_ret'] = q.low / q.prev_close - 1
    q['idx'] = g.cumcount()
    return q

def event_table(ev, panel, pre=6, post=5):
    """One row per (event, rel_day). rel_day: 0 = announce day, 1..n = disposal days, 'P1..' after exit."""
    by = {k: v.set_index('date') for k, v in panel.groupby('stock_id')}
    rows = []
    for i, e in ev.iterrows():
        p = by.get(e.stock_id)
        if p is None or pd.isna(e.announce) or e.announce not in p.index: continue
        a = p.index.get_loc(e.announce)
        end = p.index.searchsorted(e.end, side='right') - 1 if pd.notna(e.end) else a
        n = end - a
        base = p.close.iloc[a]
        for k in range(-pre, n + post + 1):
            j = a + k
            if j < 0 or j >= len(p): continue
            r = p.iloc[j]
            phase = 'pre' if k < 0 else 'announce' if k == 0 else 'in' if k <= n else 'post'
            rows.append(dict(ev=i, rel=k, phase=phase, day_in=k if phase == 'in' else None,
                             post_day=k - n if phase == 'post' else None, n_days=n, date=p.index[j],
                             ret=r.ret, gap=r.gap, intra=r.intra, red=r.red, hi=r.hi_ret, lo=r.lo_ret,
                             cum=r.close / base - 1, close=r.close, open=r.open, volume=r.volume))
    t = pd.DataFrame(rows)
    return t.merge(ev, left_on='ev', right_index=True, how='left')
