"""回測胖呆看板「處置股盯盤」規則（上櫃資料，新舊制分開）.
規則（取自 pangdai-picks 頁面 2026-12-19）：只看因上漲被處置；公告後最高價回落 3%（收盤跌破門檻）後，
隔天起掛限價買在位階 L6（20MA + 0.6×2σ，用前一日收盤算）；開盤低於買點＝開盤成交。
出場頁面沒寫 → 測三種：持有 5 日收、處置最後一天收、出關第一天收。
"""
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
ma = C.rolling(20, min_periods=20).mean(); sd = C.rolling(20, min_periods=20).std(ddof=0)
L6 = ma + 0.6 * 2 * sd
rows = []
for i, e in ev.iterrows():
    d = e.stock_id
    if d not in C.columns or e.announce not in dates: continue
    a = dates.get_loc(e.announce)
    end = dates.searchsorted(e.end, side='right') - 1 if pd.notna(e.end) else a
    if end <= a or end + 6 >= len(dates) or a < 6: continue
    c, o, h, l, l6 = C[d].values, O[d].values, H[d].values, L[d].values, L6[d].values
    if np.isnan(c[a - 6]) or c[a] / c[a - 6] - 1 <= 0: continue       # 只留因上漲
    peak = h[a]; armed = None; fill = None
    for j in range(a + 1, end + 1):
        if np.isnan(c[j]): continue
        if armed is not None and not np.isnan(l6[j - 1]):
            lim = l6[j - 1]
            if l[j] <= lim: fill = (j, min(o[j], lim)); break
        peak = max(peak, h[j]) if not np.isnan(h[j]) else peak
        if armed is None and c[j] <= peak * 0.97: armed = j
    vol20 = np.nanmean(V[d].values[a - 20:a]) / 1000
    base = dict(ev=i, stock=d, grp=tag(e), regime=e.regime, armed=armed is not None, filled=fill is not None, vol_k=vol20)
    if fill:
        j, px = fill
        base.update(day=j - a, gap_open=o[j] <= px,
                    r5=c[min(j + 5, len(c) - 1)] / px - 1 - COST_LONG,
                    r_end=c[end] / px - 1 - COST_LONG if j <= end else np.nan,
                    r_out1=c[end + 1] / px - 1 - COST_LONG)
    rows.append(base)
df = pd.DataFrame(rows); df.to_csv(os.path.join(OUT, 'pangdai_raw.csv'), index=False)
lines = []
for g, x in df.groupby('grp'):
    f = x[x.filled]
    s = f"{g:8s} 事件{len(x):4d} 觸發回檔{x.armed.sum():4d} 成交{len(f):4d}"
    for k in ['r5', 'r_end', 'r_out1']:
        v = f[k].dropna()
        if len(v) > 2:
            s += f" | {k} 均{v.mean()*100:+.1f}% 中{v.median()*100:+.1f}% 勝{(v>0).mean()*100:.0f}% t{v.mean()/v.std()*np.sqrt(len(v)):.1f}"
    lines.append(s)
f = df[df.filled]
lines.append('流動性（20日均量≥1000張）只看新制:')
for g, x in f[f.regime == 'new'].groupby(f.vol_k >= 1):
    lines.append(f"  liquid={g} n{len(x)} r5均{x.r5.mean()*100:+.1f}% r_out1均{x.r_out1.mean()*100:+.1f}%")
open(os.path.join(OUT, 'pangdai_bt.txt'), 'w').write('\n'.join(lines)); print('\n'.join(lines))
