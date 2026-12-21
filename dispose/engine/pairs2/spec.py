"""產生盤中配對回測用的事件日規格（給 TradingView 頁內程式用）。"""
import sys, json; sys.path.insert(0, '/mnt/project-files/dispose/engine')
import pandas as pd, numpy as np
from calc import limit_up
t = pd.read_pickle('/tmp/t_new.pkl')          # new-regime event table (TPEx + some TWSE)
pr = pd.read_pickle('/tmp/pairs.pkl'); pr = pr[pr.regime == 'new']
peers = {(r.stock_id, r.announce): r.peers.split(',') for _, r in pr.iterrows()}
qq = pd.read_pickle('/tmp/tpexq.pkl').sort_values(['stock_id','date']); qq['pc'] = qq.groupby('stock_id').close.shift(1)
PC = {(a, b): c for a, b, c in zip(qq.stock_id, qq.date, qq.pc)}
days = []
for (ev, sid, ann, mk, off), x in t[t.phase.isin(['announce', 'in'])].groupby(['ev', 'stock_id', 'announce', 'market', 'off']):
    P = peers.get((sid, ann), [])
    for _, r in x.iterrows():
        prev = r.close / (1 + r.ret)
        if not np.isfinite(prev): continue
        d = r.date
        pp = {}
        for p in P:
            v = PC.get((p, d))
            if v is not None and np.isfinite(v): pp[p] = float(v)
        days.append(dict(ev=int(ev), sid=sid, mk=mk, off=off, k=int(r.rel), date=d.strftime('%Y-%m-%d'), prev=round(float(prev), 2),
                         lu=float(limit_up(round(float(prev), 2))), half='H1' if ann < pd.Timestamp('2026-10-16') else 'H2', peers=pp))
syms = sorted({('TPEX:' if d['mk'] == 'TPEx' else 'TWSE:') + d['sid'] for d in days} | {'TPEX:' + p for d in days for p in d['peers']})
json.dump(dict(days=days, syms=syms), open('/mnt/project-files/dispose/engine/pairs2/spec.json', 'w'))
print(len(days), len(syms), sum(1 for d in days if d['peers']))
