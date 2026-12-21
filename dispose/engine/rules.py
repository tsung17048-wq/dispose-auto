"""Disposal trigger rules reproduced from attention (注意) history."""
import pandas as pd, numpy as np

def trigger_on_day(hist):
    """hist: DataFrame of one stock's notices with columns date(sorted), c1, c1to8, dt13 (第十三款),
    aligned on a full trading-day calendar (rows for every trading day, flags False when no notice).
    Returns Series of trigger reason (or '') for each day."""
    c1 = hist.c1.values; c18 = hist.c1to8.values; n = len(hist)
    out = [''] * n
    for i in range(n):
        r = []
        if i >= 2 and c1[i-2:i+1].all(): r.append('連續3次(第一款)')
        if i >= 4 and c18[i-4:i+1].all(): r.append('連續5次')
        if c18[max(0, i-9):i+1].sum() >= 6 and c18[i]: r.append('10日6次')
        if c18[max(0, i-29):i+1].sum() >= 12 and c18[i]: r.append('30日12次')
        out[i] = '/'.join(r)
    return pd.Series(out, index=hist.index)

def calendar_from(q):
    return pd.DatetimeIndex(sorted(q.date.unique()))

def replay(att, cal, market=None):
    rows = []
    a = att if market is None else att[att.market == market]
    for sid, g in a.groupby('stock_id'):
        g = g.set_index('date').reindex(cal)
        g['c1'] = g.c1.fillna(False).astype(bool); g['c1to8'] = g.c1to8.fillna(False).astype(bool)
        tr = trigger_on_day(g)
        for d, v in tr[tr != ''].items(): rows.append((sid, d, v))
    return pd.DataFrame(rows, columns=['stock_id', 'date', 'trigger'])
