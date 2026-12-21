import sys, pandas as pd, numpy as np
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 30)
t = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else '/mnt/project-files/dispose/data/bt_threshold_trades.csv', parse_dates=['date'])
t['regime'] = np.where(t.date >= '2026-08-10', 'new', 'old')
t['gap_up'] = t.open >= t.P
t['at_limit'] = t.entry >= t.limit_up - 1e-9
t['dist'] = (t.P / (t.limit_up / 1.1) - 1)  # threshold as % above prev close
t['dist_b'] = pd.cut(t.dist, [-1, 0.03, 0.06, 0.08, 0.2])
def agg(g):
    return pd.concat({'n': g.size(), 'c0%': g.r_close0.mean() * 100, 'o1%': g.r_open1.mean() * 100, 'c1%': g.r_close1.mean() * 100,
        'c2%': g.r_close2.mean() * 100, 'c1_med': g.r_close1.median() * 100, 'c1_win': g.r_close1.apply(lambda v: (v > 0.006).mean() * 100),
        'c1_p10': g.r_close1.quantile(.1) * 100, 'disposed%': g.disposed.mean() * 100}, axis=1).round(2)
for by in [['market', 'regime'], ['regime', 'gap_up'], ['regime', 'at_limit'], ['regime', 'disposed'], ['regime', 'dist_b']]:
    print(agg(t.groupby(by, observed=True))); print()
