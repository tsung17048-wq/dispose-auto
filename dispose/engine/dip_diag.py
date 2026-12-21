"""處置後跌10%（公告收盤起算、盤中觸價掛單）賺賠特徵 + 前半找條件/後半驗證。"""
import os, sys, json, numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import load
from pairs import wide
from godtool_bt import OUT
g = pd.read_csv(os.path.join(OUT, 'dip_grid_raw.csv'), parse_dates=['date'])
g = g[(g.X.round(2) == 0.10) & (g.ref == 'base') & (g.slope == 'any') & (g['mode'] == 'limit')].reset_index(drop=True)
ev = load.load_disposals(); ev = ev[ev.market == 'TPEx']; ev = ev[~ev.manual & ~ev.daytrade_rule].reset_index(drop=True)
q = load.load_tpex_quotes().dropna(subset=['close'])
q = q[q.close > 0].sort_values(['stock_id', 'date']).drop_duplicates(['stock_id', 'date'])
C, O, H, L, V = wide(q); dates = C.index
ma20 = C.rolling(20, min_periods=20).mean(); sd = C.rolling(20, min_periods=20).std(ddof=0); ma60 = C.rolling(60, min_periods=40).mean()
ix = pd.DataFrame(json.load(open('/tmp/pd/TPEx.json'))['data']); ix['date'] = pd.to_datetime(ix.date); ix = ix.set_index('date').close
mk60 = ix > ix.rolling(60).mean(); mk240 = ix > ix.rolling(240).mean(); mk5 = ix.pct_change(5)
F = []
for _, r in g.iterrows():
    e = ev.loc[r.ev]; d = e.stock_id; c, o, h, l, v = C[d].values, O[d].values, H[d].values, L[d].values, V[d].values
    j = dates.get_loc(r.date); a = dates.get_loc(e.announce)
    end = dates.searchsorted(e.end, side='right') - 1
    F.append(dict(
        次序='再次' if e.second else '第一次', 事前漲幅10日=c[a] / c[a - 10] - 1 if a >= 10 else np.nan,
        公告日漲跌=c[a] / c[a - 1] - 1, 觸發第幾天=j - a, 剩幾天出關=end - j,
        觸發日開盤跳空=o[j] / c[j - 1] - 1, 觸發日收盤vs觸價=c[j] / (c[a] * 0.9) - 1,
        前一日位階=(c[j - 1] - ma20[d].iloc[j - 1]) / (2 * sd[d].iloc[j - 1]) * 10,
        距季線=c[j - 1] / ma60[d].iloc[j - 1] - 1, 帶寬=4 * sd[d].iloc[j - 1] / ma20[d].iloc[j - 1] * 100,
        量比=v[j - 1] / np.nanmean(v[j - 21:j - 1]), 股價=c[a],
        大盤季線上=bool(mk60.get(r.date, False)), 大盤年線上=bool(mk240.get(r.date, False)), 大盤5日=mk5.get(r.date, np.nan)))
df = pd.concat([g, pd.DataFrame(F)], axis=1)
df['ret'] = np.where(df.regime == 'new', df.h5, df.h7)       # 新制持5日、舊制持7日
df['win'] = df.ret > 0
df.to_csv(os.path.join(OUT, 'dip_features.csv'), index=False)
feats = ['事前漲幅10日', '公告日漲跌', '觸發第幾天', '剩幾天出關', '觸發日開盤跳空', '觸發日收盤vs觸價', '前一日位階', '距季線', '帶寬', '量比', '股價', '大盤5日']
out = []
for reg in ['old', 'new']:
    x = df[df.regime == reg].dropna(subset=['ret'])
    out.append(f'== {reg} n={len(x)} 勝{x.win.mean()*100:.0f}% 均{x.ret.mean()*100:+.1f}%  (五分位平均淨報酬 低→高)')
    for f in feats:
        try:
            gg = x.groupby(pd.qcut(x[f], 5, duplicates='drop'), observed=True).ret.agg(['mean', 'size'])
            edges = pd.qcut(x[f], 5, duplicates='drop', retbins=True)[1]
            out.append(f'{f:10s} ' + ' '.join(f'{m*100:+5.1f}' for m in gg['mean']) + '   切點 ' + ' '.join(f'{e:.3g}' for e in edges[1:-1]))
        except Exception as ex: out.append(f'{f} err {ex}')
    for f in ['次序', '大盤季線上', '大盤年線上']:
        out.append(f + ' ' + ' | '.join(f'{k}: n{len(y)} {y.ret.mean()*100:+.1f}% 勝{y.win.mean()*100:.0f}%' for k, y in x.groupby(f)))
open(os.path.join(OUT, 'dip_diag.txt'), 'w').write('\n'.join(out)); print('\n'.join(out))
