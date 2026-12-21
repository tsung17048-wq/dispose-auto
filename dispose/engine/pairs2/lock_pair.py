"""處置股對鎖：做多新制初犯（兩市）＋放空上櫃新制再犯（公告日有券），公告日收→處置末日收，前後期檢查。"""
import sys, json, glob, os; sys.path.insert(0, '/mnt/project-files/dispose/engine')
import pandas as pd, numpy as np
from calc import limit_up
t = pd.read_pickle('/tmp/t_new.pkl')
FEE = 0.001425 * 0.6
CL = 2 * FEE + 0.003 + 0.003; CS = 2 * FEE + 0.003 + 0.0008 + 0.003 + 0.08 * 7 / 365
M = {}
for f in glob.glob('/mnt/project-files/dispose/data/tpex_margin/m_*.json'):
    try: rows = json.load(open(f))['tables'][0]['data']
    except Exception: continue
    M[pd.Timestamp(os.path.basename(f)[2:10])] = {r[0]: r[-1] for r in rows}
legs = []
for ev, x in t.groupby('ev'):
    x = x.set_index('rel'); e = x.iloc[0]; n = int(e.n_days)
    if 0 not in x.index or n not in x.index: continue
    c0 = x.loc[0, 'close']; prev0 = round(x.loc[0, 'close'] / (1 + x.loc[0, 'ret']), 2)
    if e.off == '初犯':
        # 公告日鎖漲停買不到 → 改第1天開盤
        lock = c0 >= limit_up(prev0) - 1e-6
        ent = x.loc[1, 'open'] if lock and 1 in x.index else c0
        legs.append(dict(side='L', ann=e.announce, mk=e.market, r=x.loc[n, 'close'] / ent - 1 - CL, lock=lock))
    elif e.market == 'TPEx':
        rem = M.get(e.announce, {}).get(e.stock_id)
        ok = rem is not None and 'X' not in rem
        legs.append(dict(side='S', ann=e.announce, mk=e.market, r=-(x.loc[n, 'close'] / c0 - 1) - CS, ok=ok))
L = pd.DataFrame(legs)
S = L[(L.side == 'S') & (L.ok == True)]; Lg = L[L.side == 'L']
print('long legs', len(Lg), 'lock share %.2f' % Lg.lock.astype(float).mean(), 'net %.2f%%' % (Lg.r.mean() * 100), '| short legs ok', len(S), 'net %.2f%%' % (S.r.mean() * 100))
dates = sorted(t.date.unique()); pos = {d: i for i, d in enumerate(dates)}
pairs = []
for _, a in Lg.iterrows():
    for _, b in S.iterrows():
        if abs(pos[a.ann] - pos[b.ann]) <= 2: pairs.append(dict(ann=a.ann, pnl=(a.r + b.r) / 2, L=a.r, S=b.r, mk=a.mk))
P = pd.DataFrame(pairs); P['half'] = np.where(P.ann < pd.Timestamp('2026-10-16'), 'H1', 'H2'); P['wk'] = P.ann.dt.to_period('W')
def st(d):
    w = d.groupby('wk').pnl.mean(); s = d.pnl.sort_values()
    return pd.Series({'pairs': len(d), 'net%/資金': d.pnl.mean() * 100, 'win%': (d.pnl > 0).mean() * 100, 'weeks': len(w), 'wk_win%': (w > 0).mean() * 100,
                      't_wk': w.mean() / w.std() * len(w) ** .5, 'ex_best_wk%': w.sort_values().iloc[:-1].mean() * 100, 'worst_wk%': w.min() * 100, 'L%': d.L.mean() * 100, 'S%': d.S.mean() * 100})
print(pd.concat({'all': st(P), 'H1': st(P[P.half == 'H1']), 'H2': st(P[P.half == 'H2'])}, axis=1).round(2).to_string())
# 等權組合：每週 = 當週新進的多頭腿平均 + 空頭腿平均
L2 = Lg.copy(); L2['wk'] = L2.ann.dt.to_period('W'); S2 = S.copy(); S2['wk'] = S2.ann.dt.to_period('W')
W = pd.concat([L2.groupby('wk').r.mean().rename('L'), S2.groupby('wk').r.mean().rename('S')], axis=1).dropna()
W['pnl'] = (W.L + W.S) / 2
print('週籃子(兩邊都有的週)', len(W), 'mean %.2f%% win %.0f%% t %.2f, 拿掉最好一週 %.2f%%, 最差 %.2f%%' % (W.pnl.mean() * 100, (W.pnl > 0).mean() * 100, W.pnl.mean() / W.pnl.std() * len(W) ** .5, W.pnl.sort_values().iloc[:-1].mean() * 100, W.pnl.min() * 100))
print((W * 100).round(2).to_string())
