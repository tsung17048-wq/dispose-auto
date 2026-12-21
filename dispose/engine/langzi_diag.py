"""浪子回頭 賺錢 vs 賠錢 特徵比較（上櫃）. 輸出 reports/godtool/langzi_diag.txt / langzi_features.csv"""
import os, sys, json, numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import load
from pairs import wide
from godtool_bt import COST_LONG, OUT
s = pd.read_csv(os.path.join(OUT, 'signals_raw.csv'), parse_dates=['date'])
s = s[s.sig == '浪子回頭_位階≤5'].copy()
ev = load.load_disposals(); ev = ev[ev.market == 'TPEx']
ev = ev[~ev.manual & ~ev.daytrade_rule].reset_index(drop=True)
q = load.load_tpex_quotes().dropna(subset=['close'])
q = q[q.close > 0].sort_values(['stock_id', 'date']).drop_duplicates(['stock_id', 'date'])
C, O, H, L, V = wide(q); dates = C.index
ma20 = C.rolling(20, min_periods=20).mean(); sd = C.rolling(20, min_periods=20).std(ddof=0)
ma60 = C.rolling(60, min_periods=40).mean(); ma240 = C.rolling(240, min_periods=120).mean()
idx = pd.DataFrame(json.load(open('/tmp/pd/TPEx.json'))['data']); idx['date'] = pd.to_datetime(idx.date); ix = idx.set_index('date').close
mk60 = (ix > ix.rolling(60).mean()); mk240 = (ix > ix.rolling(240).mean())
rows = []
for _, r in s.iterrows():
    e = ev.loc[r.ev]; d = str(r.stock_id)
    if d not in C.columns: d = r.stock_id
    c = C[d].values; v = V[d].values
    j = dates.get_loc(r.date); a = dates.get_loc(e.announce)
    seg = c[a:j + 1]
    rows.append(dict(
        regime=r.regime, grp=r.grp, net5=r.f5 - COST_LONG, net10=r.f10 - COST_LONG, max10=r.max10,
        事前漲幅10日=c[a] / c[a - 10] - 1 if a >= 10 else np.nan,
        公告後最高回落=c[j] / np.nanmax(seg) - 1,
        公告到訊號天數=j - a, 處置中=r.phase == 'in', 距出關天數=r.days_to_exit,
        當天漲跌=c[j] / c[j - 1] - 1,
        月線5日斜率=ma20[d].iloc[j] / ma20[d].iloc[j - 5] - 1,
        帶寬=4 * sd[d].iloc[j] / ma20[d].iloc[j] * 100,
        距季線=c[j] / ma60[d].iloc[j] - 1, 距年線=c[j] / ma240[d].iloc[j] - 1,
        量比=v[j] / np.nanmean(v[j - 20:j]), 股價=c[j],
        大盤季線上=bool(mk60.get(r.date, np.nan)), 大盤年線上=bool(mk240.get(r.date, np.nan)),
        位階=r.pos))
df = pd.DataFrame(rows); df['win'] = df.net5 > 0
df.to_csv(os.path.join(OUT, 'langzi_features.csv'), index=False)
feats = ['事前漲幅10日', '公告後最高回落', '公告到訊號天數', '距出關天數', '當天漲跌', '月線5日斜率', '帶寬', '距季線', '距年線', '量比', '股價', '位階']
out = []
for reg in ['old', 'new']:
    x = df[df.regime == reg]
    out.append(f'== {reg} n={len(x)} 賺{x.win.sum()} 賠{(~x.win).sum()}  平均淨{ x.net5.mean()*100:+.1f}%')
    out.append(f"{'特徵':10s} {'賺錢中位':>9s} {'賠錢中位':>9s}  分五組淨報酬(低→高)")
    for f in feats:
        w, l = x[x.win][f].median(), x[~x.win][f].median()
        try:
            qb = pd.qcut(x[f], 5, duplicates='drop'); g = x.groupby(qb, observed=True).net5.mean() * 100
            qs = ' '.join(f'{v:+.1f}' for v in g.values)
        except Exception: qs = ''
        out.append(f'{f:10s} {w:9.3f} {l:9.3f}  {qs}')
    for f in ['處置中', '大盤季線上', '大盤年線上']:
        g = x.groupby(f).agg(n=('net5', 'size'), m=('net5', 'mean'), w=('win', 'mean'))
        out.append(f + ' ' + ' | '.join(f'{k}: n{int(r.n)} {r.m*100:+.1f}% 勝{r.w*100:.0f}%' for k, r in g.iterrows()))
    out.append('grp ' + ' | '.join(f'{k}: n{len(g)} {g.net5.mean()*100:+.1f}%' for k, g in x.groupby('grp')))
open(os.path.join(OUT, 'langzi_diag.txt'), 'w').write('\n'.join(out)); print('\n'.join(out))
