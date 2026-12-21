import os, sys, numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import load
from godtool_bt import OUT
df = pd.read_csv(os.path.join(OUT, 'dip_grid_raw.csv'), parse_dates=['date'])
ev = load.load_disposals(); ev = ev[ev.market == 'TPEx']; ev = ev[~ev.manual & ~ev.daytrade_rule].reset_index(drop=True)
df['次序'] = np.where(ev.loc[df.ev, 'second'].values, '再次', '第一次')
H = ['h1', 'h2', 'h3', 'h4', 'h5', 'h7', 'h10', 'hout']
res = []
for key, x in df.groupby(['regime', '次序', 'X', 'ref', 'slope', 'mode']):
    for h in H:
        v = x[h].dropna()
        if len(v) < 8: continue
        mid = x.date.sort_values().iloc[len(x) // 2]
        a1 = x[x.date < mid][h].mean(); a2 = x[x.date >= mid][h].mean()
        res.append(dict(zip(['regime', '次序', 'X', 'ref', 'slope', 'mode'], key), hold=h, n=len(v), mean=v.mean() * 100, med=v.median() * 100,
                        win=(v > 0).mean() * 100, t=v.mean() / v.std() * np.sqrt(len(v)), 前半=a1 * 100, 後半=a2 * 100))
r = pd.DataFrame(res); r.to_csv(os.path.join(OUT, 'dip_grid_summary.csv'), index=False)
pd.set_option('display.width', 250)
for (reg, sq), x in r.groupby(['regime', '次序']):
    print(f'===== {reg} {sq}')
    ok = x[(x.前半 > 0) & (x.後半 > 0)]
    print(ok.sort_values('t', ascending=False).head(8).round(1).to_string(index=False))
    # slope effect: same params any vs up
    p = x.pivot_table(index=['X', 'ref', 'mode', 'hold'], columns='slope', values='mean')
    print('月線往上 vs 不限 平均差:', round((p['up'] - p['any']).mean(), 2))
    # X profile for close/base/up/h5
    for ref in ['base', 'peak']:
        y = x[(x.ref == ref) & (x.slope == 'up') & (x['mode'] == 'limit') & (x.hold == 'h5')]
        print(ref, 'limit,up,h5 by X:', ' '.join(f"{int(a*100)}%:{m:+.1f}(n{n})" for a, m, n in zip(y.X, y['mean'], y.n)))
