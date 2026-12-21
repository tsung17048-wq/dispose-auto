"""新制(8/10後)處置股日線假說掃描：小哥式衝漲停空(D腿)、各訊號前後期檢查。"""
import sys, os; sys.path.insert(0, '/mnt/project-files/dispose/engine')
import pandas as pd, numpy as np, load, events
from calc import limit_up, limit_dn
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 40)
NEW = pd.Timestamp('2026-08-10'); MID = pd.Timestamp('2026-10-16')
FEE = 0.001425 * 0.6; TAX = 0.003; DT_TAX = 0.0015
COST_DT = 2 * FEE + DT_TAX + 0.002          # 當沖：手續費x2+當沖稅+競價滑價0.2%
COST_SWING_SHORT = 2 * FEE + TAX + 0.0008 + 0.003   # +融券費+滑價
COST_LONG = 2 * FEE + TAX + 0.003
q = pd.read_pickle('/tmp/tpexq.pkl')
fm = load.load_finmind_quotes(); fm['market'] = 'TWSE'
q = pd.concat([q, fm[~fm.stock_id.isin(q.stock_id.unique())]], ignore_index=True)
p = events.build_panel(q.sort_values(['stock_id', 'date']))
ev = load.load_disposals(); ev = ev[ev.start >= NEW].reset_index(drop=True)
ev['off'] = np.where(ev.second, '再犯', '初犯')
t = events.event_table(ev, p, pre=6, post=6)
t['off'] = np.where(t.second, '再犯', '初犯'); t['half'] = np.where(t.announce < MID, 'H1', 'H2')
print('events w/ price', t.ev.nunique(), t.groupby(['market', 'off']).ev.nunique().to_dict())
def st(v, cost):
    v = pd.Series(v).dropna() - cost
    if len(v) < 3: return pd.Series({'n': len(v)})
    s = v.sort_values()
    return pd.Series({'n': len(v), 'net%': v.mean() * 100, 'med%': v.median() * 100, 'win%': (v > 0).mean() * 100,
                      't': v.mean() / v.std() * len(v) ** .5, 'ex_best%': s.iloc[:-1].mean() * 100})
# ---------- A. 小哥式：處置期間(含公告日)盤中衝到 +x% 就空，收盤回補（D腿） ----------
t['prev'] = t.close / (1 + t.ret)
rows = []
for th in ['LU', 0.09, 0.07, 0.05]:
    for _, r in t[t.phase.isin(['announce', 'in'])].iterrows():
        if pd.isna(r.prev) or pd.isna(r.hi): continue
        lvl = limit_up(r.prev) if th == 'LU' else r.prev * (1 + th)
        if r.prev * (1 + r.hi) + 1e-9 >= lvl:
            entry = max(lvl, r.open)       # 開盤就超過 → 開盤價空
            locked = th == 'LU' and abs(r.close - lvl) < 1e-6
            rows.append(dict(th=str(th), ev=r.ev, market=r.market, off=r.off, half=r.half, phase=r.phase, k=r.rel,
                             ret=-(r.close / entry - 1), locked=locked, gap_ge=r.open >= lvl))
A = pd.DataFrame(rows)
print('\n=== A. 衝高空、收盤回補（當沖，成本%.2f%%）' % (COST_DT * 100))
print(A.groupby(['th', 'off', 'phase']).ret.apply(lambda v: st(v, COST_DT)).unstack().round(2).to_string())
print(A.groupby(['th', 'off', 'half']).ret.apply(lambda v: st(v, COST_DT)).unstack().round(2).to_string())
print('LU locked share', A[A.th == 'LU'].groupby('off').locked.mean().round(2).to_dict())
A.to_pickle('/tmp/A_touch.pkl')
# ---------- B. 訊號前後期 ----------
by = {k: v.set_index('rel') for k, v in t.groupby('ev')}
B = []
for evid, x in by.items():
    e = x.iloc[0]; n = int(e.n_days)
    if 0 not in x.index: continue
    c0 = x.loc[0, 'close']; base = dict(ev=evid, market=e.market, off=e.off, half=e.half)
    if n in x.index: B.append(dict(base, sig='hold_long', r=x.loc[n, 'close'] / c0 - 1))
    if 1 in x.index: B.append(dict(base, sig='short_c0_c1', r=-(x.loc[1, 'close'] / c0 - 1)))
    if 2 in x.index: B.append(dict(base, sig='short_c0_c2', r=-(x.loc[2, 'close'] / c0 - 1)))
    if n in x.index: B.append(dict(base, sig='short_c0_cn', r=-(x.loc[n, 'close'] / c0 - 1)))
    P = c0 * 0.9
    for k in range(1, n + 1):
        if k not in x.index: break
        low = x.loc[k, 'close'] / (1 + x.loc[k, 'ret']) * (1 + x.loc[k, 'lo'])
        if low <= P:
            if k + 5 in x.index: B.append(dict(base, sig='dip10_h5', r=x.loc[k + 5, 'close'] / min(P, x.loc[k, 'open']) - 1))
            break
B = pd.DataFrame(B)
cost = {'hold_long': COST_LONG, 'short_c0_c1': COST_SWING_SHORT, 'short_c0_c2': COST_SWING_SHORT, 'short_c0_cn': COST_SWING_SHORT, 'dip10_h5': COST_LONG}
print('\n=== B. 訊號 × 前期(8/10~10/15)/後期(10/16~12/18)')
out = B.groupby(['sig', 'market', 'off', 'half']).apply(lambda d: st(d.r, cost[d.name[0]])).round(2)
print(out.to_string())
B.to_pickle('/tmp/B_sig.pkl'); t.to_pickle('/tmp/t_new.pkl')
