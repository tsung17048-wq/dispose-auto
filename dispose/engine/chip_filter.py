"""浪子回頭 / 處置後跌10% + 投信、三大法人買超篩選（上櫃）. 前半期 vs 後半期驗證."""
import os, sys, numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import load
from pairs import wide
from insti import load_insti
from godtool_bt import OUT
I = load_insti()
q = load.load_tpex_quotes().dropna(subset=['close'])
q = q[q.close > 0].sort_values(['stock_id', 'date']).drop_duplicates(['stock_id', 'date'])
C, O, H, L, V = wide(q); dates = C.index
vol20 = V.rolling(20, min_periods=10).mean()
def chip(stock, j_last, k):
    """j_last 為含當天的最後一日 index；回傳近 k 日 投信/外資/合計 買超 佔20日均量 %"""
    d0, d1 = dates[j_last - k + 1], dates[j_last]
    out = {}
    for nm in ['trust', 'foreign', 'total']:
        m = I[nm]
        if stock not in m.columns: out[nm] = np.nan; continue
        seg = m.loc[(m.index >= d0) & (m.index <= d1), stock]
        cov = len(seg)
        out[nm] = seg.fillna(0).sum() / vol20[stock].iloc[j_last] * 100 if cov >= k - 1 else np.nan
    return out
def build(df, last_offset):
    R = []
    for _, r in df.iterrows():
        st = str(r.stock_id); 
        if st not in C.columns: R.append({}); continue
        j = dates.get_loc(r.date) + last_offset
        rec = {}
        for k in [1, 3, 5]:
            c = chip(st, j, k)
            for nm, v in c.items(): rec[f'{nm}{k}'] = v
        R.append(rec)
    return pd.concat([df.reset_index(drop=True), pd.DataFrame(R)], axis=1)
def rep(x, lab, col):
    v = x[col].dropna()
    if len(v) < 3: return f'{lab:28s} n{len(v)}'
    mid = x.date.sort_values().iloc[len(x) // 2]
    a1 = x[x.date < mid][col].mean() * 100; a2 = x[x.date >= mid][col].mean() * 100
    return f'{lab:28s} n{len(v):4d} 均{v.mean()*100:+5.1f}% 中{v.median()*100:+5.1f}% 勝{(v>0).mean()*100:3.0f}% t{v.mean()/v.std()*np.sqrt(len(v)):4.1f}  前半{a1:+.1f} 後半{a2:+.1f}'
out = []
# ---- 浪子回頭 (收盤進場 → 籌碼含當天)
s = pd.read_csv(os.path.join(OUT, 'signals_raw.csv'), parse_dates=['date']); s = s[s.sig == '浪子回頭_位階≤5'].reset_index(drop=True)
f = pd.read_csv(os.path.join(OUT, 'langzi_features.csv'))
s['filt'] = (f.處置中 & (f.距季線 < 0.6) & (f.量比 < 1)).values
from godtool_bt import COST_LONG
s['ret'] = s.f5 - COST_LONG
s = build(s, 0)
out.append('######## 浪子回頭（位階≤5，訊號日收盤買，持有5日，扣成本）')
for reg in ['old', 'new']:
    x = s[s.regime == reg]; out.append(f'== {reg}')
    out.append(rep(x, '全部', 'ret'))
    out.append(rep(x[x.trust5.notna()], '有法人資料', 'ret'))
    for k in [1, 3, 5]:
        out.append(rep(x[x[f'trust{k}'] > 0], f'投信近{k}日買超', 'ret'))
        out.append(rep(x[x[f'trust{k}'] < 0], f'投信近{k}日賣超', 'ret'))
    out.append(rep(x[(x.trust5.fillna(0) == 0) & x.trust5.notna()], '投信近5日沒進出', 'ret'))
    out.append(rep(x[x.total5 > 0], '三大法人近5日買超', 'ret'))
    out.append(rep(x[x.total5 < 0], '三大法人近5日賣超', 'ret'))
    out.append(rep(x[x.foreign5 > 0], '外資近5日買超', 'ret'))
    out.append(rep(x[x.filt], '先前篩選(處置中+季線+量比)', 'ret'))
    out.append(rep(x[x.filt & (x.trust5 > 0)], '先前篩選+投信近5日買超', 'ret'))
    out.append(rep(x[x.filt & (x.trust5 >= 0)], '先前篩選+投信沒賣', 'ret'))
# ---- 處置後跌10% (盤中掛單 → 籌碼到前一天)
g = pd.read_csv(os.path.join(OUT, 'dip_features.csv'), parse_dates=['date'])
g['stock_id'] = load.load_disposals().query("market=='TPEx'").pipe(lambda e: e[~e.manual & ~e.daytrade_rule].reset_index(drop=True)).loc[g.ev, 'stock_id'].values
g = build(g, -1)
out.append('######## 處置後跌10%（公告收盤起算、盤中掛單；新制持5日、舊制持7日，扣成本）')
for reg in ['old', 'new']:
    x = g[g.regime == reg]; out.append(f'== {reg}')
    out.append(rep(x, '全部', 'ret'))
    for k in [1, 3, 5]:
        out.append(rep(x[x[f'trust{k}'] > 0], f'投信近{k}日買超', 'ret'))
        out.append(rep(x[x[f'trust{k}'] < 0], f'投信近{k}日賣超', 'ret'))
    out.append(rep(x[x.total5 > 0], '三大法人近5日買超', 'ret'))
    out.append(rep(x[x.total5 < 0], '三大法人近5日賣超', 'ret'))
    out.append(rep(x[x.foreign5 > 0], '外資近5日買超', 'ret'))
    out.append(rep(x[x.foreign5 < 0], '外資近5日賣超', 'ret'))
s.to_csv(os.path.join(OUT, 'langzi_chip.csv'), index=False); g.to_csv(os.path.join(OUT, 'dip_chip.csv'), index=False)
open(os.path.join(OUT, 'chip_filter.txt'), 'w').write('\n'.join(out)); print('\n'.join(out))
