"""重現並回測「權證小哥-處置神器」公開的規則（上櫃資料，新舊制分開）.

規則來源：處置神器網頁版前端說明文字（2026-12-19 解析）
- 處置統計：處前2/處前1/處置1~3/出前4~1/出關1~2 的 平均漲跌幅、紅黑平機率、開收差幅
- 位階 = 收盤在布林通道(20MA±2σ)內的位置，上軌 10、月線 0、下軌 -10；月斜 = 20MA 斜率
- 浪子回頭：處置股回到月線附近，位階 ≤5（強版 ≤3）；東山再起：浪子回頭後再漲 10%
- 處置後跌 10% / 20%（深蹲蓄力）；處置回檔後漲 10%
- 雙刀：比值 = 主股價/副股價，偏差率 = (當前比值/近60日平均比值 - 1)；偏高做空、偏低做多
"""
import os, sys, numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import load, events
from pairs import wide, busy_mask, pick_peers, industry_map, pair_cost, FEE, TAX, SLIP_D_AUCTION, SLIP_D_NORMAL

OUT = os.path.join(load.DATA, '..', 'reports', 'godtool')
os.makedirs(OUT, exist_ok=True)
COST_LONG = 2 * FEE + TAX + 2 * SLIP_D_AUCTION        # long D, in/out of call-auction book

def tag(e):
    if e.regime == 'new':
        return 'new_' + ('累犯' if e.second else '初犯')
    m = e.minutes
    return 'old_' + ('20分' if m >= 20 else '5分' if m >= 5 else 'other')

def main():
    ev = load.load_disposals(); ev = ev[ev.market == 'TPEx']
    ev = ev[~ev.manual & ~ev.daytrade_rule].reset_index(drop=True)
    att = load.load_attention()
    q = load.load_tpex_quotes()
    q = q.dropna(subset=['close'])
    q = q[q.close > 0].sort_values(['stock_id', 'date']).drop_duplicates(['stock_id', 'date'])
    C, O, H, L, V = wide(q)
    dates = C.index
    R = C.pct_change(fill_method=None)
    ma = C.rolling(20, min_periods=20).mean(); sd = C.rolling(20, min_periods=20).std(ddof=0)
    pos = (C - ma) / (2 * sd) * 10                       # 位階
    slope = ma.diff()                                    # 月斜
    ind = industry_map(); groups = {}
    for s in C.columns: groups.setdefault(ind.get(s, '?'), []).append(s)
    busy = busy_mask(ev, att, dates)

    stat_rows, sig_rows, dk_rows = [], [], []
    for i, e in ev.iterrows():
        d = e.stock_id
        if d not in C.columns or e.announce not in dates: continue
        a = dates.get_loc(e.announce)
        end = dates.searchsorted(e.end, side='right') - 1 if pd.notna(e.end) else a
        n = end - a
        if n < 1 or a + n + 11 >= len(dates) or a < 2: continue
        grp = tag(e)
        c, o = C[d].values, O[d].values
        # ---------- 處置統計 windows ----------
        W = {'處前2': a - 1, '處前1': a, '處置1': a + 1, '處置2': a + 2, '處置3': a + 3,
             '出前4': a + n - 3, '出前3': a + n - 2, '出前2': a + n - 1, '出前1': a + n,
             '出關1': a + n + 1, '出關2': a + n + 2}
        for lab, j in W.items():
            if j <= a and lab.startswith('出前'): continue
            if np.isnan(c[j]) or np.isnan(c[j - 1]) or np.isnan(o[j]): continue
            stat_rows.append(dict(ev=i, grp=grp, regime=e.regime, w=lab, ret=c[j] / c[j - 1] - 1,
                                  red=c[j] > o[j], black=c[j] < o[j], oc=c[j] / o[j] - 1))
        # ---------- signals inside disposal (and up to 5 days after release) ----------
        base = c[a]
        lo = a + 1; hi = a + n + 5
        def fwd(j, k):  # close-to-close return k days after signal close
            return c[j + k] / c[j] - 1 if j + k < len(c) and not np.isnan(c[j + k]) else np.nan
        def maxup(j, k):
            seg = c[j + 1:j + k + 1]; return np.nanmax(seg) / c[j] - 1 if len(seg) else np.nan
        seen = set()
        trough = None
        for j in range(lo, min(hi, len(c) - 11) + 1):
            if np.isnan(c[j]): continue
            phase = 'in' if j <= a + n else 'post'
            p = pos[d].iloc[j]; sl = slope[d].iloc[j]
            cand = []
            if 0 <= p <= 5 and pos[d].iloc[j - 1] > 5: cand.append('浪子回頭_位階≤5')
            if 0 <= p <= 3 and pos[d].iloc[j - 1] > 3: cand.append('浪子回頭_位階≤3')
            dd = c[j] / base - 1
            if dd <= -0.10 and phase == 'in': cand.append('處置後跌10%')
            if dd <= -0.20 and phase == 'in': cand.append('處置後跌20%')
            if trough is not None and c[j] / trough - 1 >= 0.10: cand.append('處置回檔後漲10%')
            if dd <= -0.10 and phase == 'in': trough = c[j] if trough is None else min(trough, c[j])
            for s in cand:
                if s in seen: continue
                seen.add(s)
                r = dict(ev=i, stock_id=d, grp=grp, regime=e.regime, sig=s, date=dates[j], phase=phase,
                         days_to_exit=a + n + 1 - j, pos=p, slope_pos=sl > 0,
                         f1=fwd(j, 1), f3=fwd(j, 3), f5=fwd(j, 5), f10=fwd(j, 10), max10=maxup(j, 10))
                if j <= a + n:   # hold to release
                    r['to_exit_open'] = o[a + n + 1] / c[j] - 1
                    r['to_exit_close'] = c[a + n + 1] / c[j] - 1
                sig_rows.append(r)
        # ---------- 雙刀 (pairs, top-1 correlated same-industry peer) ----------
        peers = pick_peers(d, a, n, R, V, ind, busy, groups.get(ind.get(d, '?'), []))
        if not peers or a < 60: continue
        corr, p_ = peers[0]
        ratio = C[d] / C[p_]
        avg60 = ratio.rolling(60, min_periods=50).mean()
        dev = ratio / avg60 - 1
        cp = C[p_].values
        for lab, j in [('剛入關(公告日收)', a), ('將出關(處置末日收)', a + n)]:
            if np.isnan(dev.iloc[j]): continue
            dv = dev.iloc[j]
            for h in (1, 3, 5, 10):
                k = j + h
                rD = c[k] / c[j] - 1; rP = cp[k] / cp[j] - 1
                direction = -1 if dv > 0 else 1                     # D 偏高 -> 空D多P
                gross = direction * (rD - rP)
                cost = pair_cost(direction, h, j <= a + n, k <= a + n)
                dk_rows.append(dict(ev=i, grp=grp, regime=e.regime, when=lab, h=h, corr=corr, dev=dv,
                                    dev_after=dev.iloc[k], gross=gross, net=gross - cost))

    st = pd.DataFrame(stat_rows); sg = pd.DataFrame(sig_rows); dk = pd.DataFrame(dk_rows)
    st.to_csv(os.path.join(OUT, 'stats_windows_raw.csv'), index=False)
    sg.to_csv(os.path.join(OUT, 'signals_raw.csv'), index=False)
    dk.to_csv(os.path.join(OUT, 'doubleknife_raw.csv'), index=False)

    order = ['處前2', '處前1', '處置1', '處置2', '處置3', '出前4', '出前3', '出前2', '出前1', '出關1', '出關2']
    lines = []
    for metric, f in [('平均漲跌幅%', lambda x: x.ret.mean() * 100), ('紅K%', lambda x: x.red.mean() * 100),
                      ('黑K%', lambda x: x.black.mean() * 100), ('開收差%', lambda x: x.oc.mean() * 100)]:
        t = st.groupby(['grp', 'w']).apply(f, include_groups=False).unstack()[order].round(2)
        t['n'] = st[st.w == '處置1'].groupby('grp').size()
        lines.append(f'## 處置統計 {metric}\n' + t.to_string())
    # signals
    def ss(x):
        out = {'n': len(x)}
        for k in ['f1', 'f3', 'f5', 'f10', 'to_exit_open', 'to_exit_close']:
            if k in x and x[k].notna().sum():
                out[k + '_avg%'] = x[k].mean() * 100; out[k + '_win%'] = (x[k] > 0).mean() * 100
        out['hit+10%in10d'] = (x.max10 >= 0.10).mean() * 100
        return pd.Series(out)
    lines.append('## 訊號回測（訊號日收盤進場，做多）\n' +
                 sg.groupby(['sig', 'regime']).apply(ss, include_groups=False).round(2).to_string())
    lines.append('## 訊號 x 初犯/累犯\n' +
                 sg.groupby(['sig', 'grp']).apply(ss, include_groups=False)[['n', 'f5_avg%', 'f5_win%', 'hit+10%in10d']].round(2).to_string())
    # double knife
    def dks(x):
        return pd.Series({'n': len(x), 'gross_avg%': x.gross.mean() * 100, 'net_avg%': x.net.mean() * 100,
                          'win%': (x.net > 0).mean() * 100, 't': x.net.mean() / (x.net.std() / np.sqrt(len(x))),
                          '|dev|收斂%': ((x.dev_after.abs() < x.dev.abs()).mean() * 100)})
    lines.append('## 雙刀：偏差率反向（偏高空/偏低多），扣成本\n' +
                 dk.groupby(['when', 'regime', 'h']).apply(dks, include_groups=False).round(2).to_string())
    big = dk[dk.dev.abs() >= 0.15]
    lines.append('## 雙刀：只做 |偏差率| ≥ 15%\n' +
                 big.groupby(['when', 'regime', 'h']).apply(dks, include_groups=False).round(2).to_string())
    txt = '\n\n'.join(lines)
    open(os.path.join(OUT, 'godtool_bt.txt'), 'w').write(txt)
    print(txt)

if __name__ == '__main__':
    main()
