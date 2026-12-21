"""浪子回頭（位階≤5）持有 1~5 天比較，全部 vs 篩選（處置中+距季線<60%+量比<1）"""
import os, sys, numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import load
from pairs import wide
from godtool_bt import COST_LONG, OUT
s = pd.read_csv(os.path.join(OUT, 'signals_raw.csv'), parse_dates=['date'])
s = s[s.sig == '浪子回頭_位階≤5'].reset_index(drop=True)
f = pd.read_csv(os.path.join(OUT, 'langzi_features.csv'))
assert len(f) == len(s)
q = load.load_tpex_quotes().dropna(subset=['close'])
q = q[q.close > 0].sort_values(['stock_id', 'date']).drop_duplicates(['stock_id', 'date'])
C, O, H, L, V = wide(q); dates = C.index
cols = {str(c): c for c in C.columns}
for k in range(1, 6):
    s[f'c{k}'] = np.nan; s[f'o{k}'] = np.nan
for i, r in s.iterrows():
    c = C[cols[str(r.stock_id)]].values; o = O[cols[str(r.stock_id)]].values; j = dates.get_loc(r.date)
    for k in range(1, 6):
        if j + k < len(c):
            s.at[i, f'c{k}'] = c[j + k] / c[j] - 1 - COST_LONG          # 訊號日收盤買
            s.at[i, f'o{k}'] = c[j + k] / o[j + 1] - 1 - COST_LONG      # 隔天開盤買
s['filt'] = f.處置中 & (f.距季線 < 0.6) & (f.量比 < 1); s['初犯'] = s.grp != 'new_累犯'
out = []
for reg in ['old', 'new']:
    for lab, m in [('全部', s.regime == reg), ('篩選後', (s.regime == reg) & s.filt)] + ([('篩選+初犯', (s.regime == reg) & s.filt & s.初犯)] if reg == 'new' else []):
        x = s[m]; out.append(f'== {reg} {lab} n={len(x)}')
        for pre, nm in [('c', '收盤買'), ('o', '隔日開盤買')]:
            row = []
            for k in range(1, 6):
                v = x[f'{pre}{k}'].dropna()
                row.append(f'{k}天 {v.mean()*100:+.1f}%/勝{(v>0).mean()*100:.0f}%/t{v.mean()/v.std()*np.sqrt(len(v)):.1f}')
            out.append(f'  {nm}: ' + ' | '.join(row))
open(os.path.join(OUT, 'langzi_hold.txt'), 'w').write('\n'.join(out)); print('\n'.join(out))
