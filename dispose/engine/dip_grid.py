"""處置後下跌做多 參數網格（上櫃，新舊制分開）.
參數：跌幅 X；起算點 base=公告日收盤 / peak=公告後最高價；進場 close=觸發日收盤買 / limit=盤中觸價掛單(min(開盤,觸價))；
月線條件 slope=觸發日 20MA > 前一日 / any；持有 1~10 天（收盤出）。每個事件只取第一次觸發，觸發窗=處置第1天~處置最後一天。"""
import os, sys, numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import load
from pairs import wide
from godtool_bt import tag, COST_LONG, OUT
ev = load.load_disposals(); ev = ev[ev.market == 'TPEx']
ev = ev[~ev.manual & ~ev.daytrade_rule].reset_index(drop=True)
q = load.load_tpex_quotes().dropna(subset=['close'])
q = q[q.close > 0].sort_values(['stock_id', 'date']).drop_duplicates(['stock_id', 'date'])
C, O, H, L, V = wide(q); dates = C.index
ma = C.rolling(20, min_periods=20).mean(); up = (ma.diff() > 0)
HOLD = [1, 2, 3, 4, 5, 7, 10]
rows = []
for i, e in ev.iterrows():
    d = e.stock_id
    if d not in C.columns or e.announce not in dates: continue
    a = dates.get_loc(e.announce)
    end = dates.searchsorted(e.end, side='right') - 1 if pd.notna(e.end) else a
    if end <= a or end + 11 >= len(dates): continue
    c, o, h, l = C[d].values, O[d].values, H[d].values, L[d].values; u = up[d].values
    if np.isnan(c[a]): continue
    for X in [0.05, 0.08, 0.10, 0.12, 0.15, 0.20, 0.25]:
        for ref in ['base', 'peak']:
            for slope in ['any', 'up']:
                for mode in ['close', 'limit']:
                    pk = c[a] if ref == 'base' else np.nanmax([h[a], c[a]])
                    hit = None
                    for j in range(a + 1, end + 1):
                        if np.isnan(c[j]): continue
                        lvl = pk * (1 - X)
                        if mode == 'close':
                            if c[j] <= lvl and (slope == 'any' or u[j]): hit = (j, c[j]); break
                        else:
                            if l[j] <= lvl and (slope == 'any' or u[j - 1]): hit = (j, min(o[j], lvl)); break
                        if ref == 'peak' and not np.isnan(h[j]): pk = max(pk, h[j])
                    if not hit: continue
                    j, px = hit
                    r = dict(ev=i, grp=tag(e), regime=e.regime, date=dates[j], X=X, ref=ref, slope=slope, mode=mode, day=j - a)
                    for k in HOLD:
                        r[f'h{k}'] = c[j + k] / px - 1 - COST_LONG if not np.isnan(c[j + k]) else np.nan
                    r['hout'] = c[end + 1] / px - 1 - COST_LONG
                    rows.append(r)
df = pd.DataFrame(rows); df.to_csv(os.path.join(OUT, 'dip_grid_raw.csv'), index=False)
print(len(df))
