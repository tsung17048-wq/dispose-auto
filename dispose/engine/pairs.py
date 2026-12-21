"""處置後配對交易研究：處置股 D vs 同產業高連動未處置股 P.

Design (no look-ahead):
- Peer pool: same exchange industry code, not under attention/disposal in [announce-10, end+6],
  avg daily traded value >= MIN_VALUE in the formation window, enough history.
- Formation window: daily returns over trading days [a-130, a-11] (ends before the run-up).
  Rank peers by correlation, keep top K.
- Trades are evaluated as spread = r(D) - r(P basket); a 'long D / short P' pair earns +spread.
- Execution: entry at announce-day close (continuous trading for both), or day-1 open.
  Fill rules: can't BUY at a locked limit-up close, can't SELL at a locked limit-down close
  -> exit slides to the next day's open. Costs per leg per side and borrow fees below.
"""
import os, sys, json, numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import load
from calc import limit_up, limit_dn

FEE = 0.001425 * 0.6          # broker fee per side (6折)
TAX = 0.003                   # sell tax
SLIP_D_AUCTION = 0.004        # D traded inside disposal (call auction, thin book)
SLIP_D_NORMAL = 0.0015
SLIP_P = 0.001
BORROW_D_ANNUAL = 0.08        # hot disposal names: 借券費率 high + 融券手續費
BORROW_P_ANNUAL = 0.025
SBL_FEE = 0.0008              # 融券手續費 on short sale value
MIN_VALUE = 20e6              # NTD/day, peer liquidity (shortable)
K = 3

def industry_map():
    d = json.load(open(os.path.join(load.DATA, 'tpex_company.json')))
    m = {r['SecuritiesCompanyCode']: 'O' + r['SecuritiesIndustryCode'] for r in d}
    f = os.path.join(load.DATA, 'twse_company.json')
    if os.path.exists(f):
        for r in json.load(open(f)): m[r['公司代號']] = 'L' + r['產業別']
    return m

def wide(q):
    q = q.sort_values(['stock_id', 'date'])
    C = q.pivot(index='date', columns='stock_id', values='close')
    O = q.pivot(index='date', columns='stock_id', values='open')
    H = q.pivot(index='date', columns='stock_id', values='high')
    L = q.pivot(index='date', columns='stock_id', values='low')
    V = q.pivot(index='date', columns='stock_id', values='value')
    return C, O, H, L, V

def busy_mask(ev, att, dates):
    """stock -> set of date indices touched by attention/disposal (for peer exclusion)."""
    pos = {d: i for i, d in enumerate(dates)}
    busy = {}
    for _, r in att.iterrows():
        if r.date in pos: busy.setdefault(r.stock_id, set()).add(pos[r.date])
    for _, r in ev.iterrows():
        s = dates.searchsorted(r.announce); e = dates.searchsorted(r.end, side='right') if pd.notna(r.end) else s + 1
        busy.setdefault(r.stock_id, set()).update(range(s, e))
    return busy

def pick_peers(d, a, n, R, V, ind, busy, members):
    lo, hi = a - 130, a - 11
    if lo < 0: return []
    rd = R[d].iloc[lo:hi]
    if rd.notna().sum() < 80: return []
    out = []
    for p in members:
        if p == d or p not in R.columns: continue
        b = busy.get(p, set())
        if any(i in b for i in range(a - 10, a + n + 7)): continue
        if V[p].iloc[lo:hi].mean() < MIN_VALUE: continue
        rp = R[p].iloc[lo:hi]
        ok = rd.notna() & rp.notna()
        if ok.sum() < 80: continue
        c = np.corrcoef(rd[ok], rp[ok])[0, 1]
        out.append((c, p))
    out.sort(reverse=True)
    return out[:K]

def locked_up(c, prev, h, l):  return prev > 0 and c >= limit_up(prev) - 1e-9 and h == c
def locked_dn(c, prev, h, l):  return prev > 0 and c <= limit_dn(prev) + 1e-9 and l == c

def build(q, ev, att):
    C, O, H, L, V = wide(q)
    dates = C.index
    R = C.pct_change(fill_method=None)
    mkt = R.mean(axis=1)
    ind = industry_map()
    groups = {}
    for s in C.columns: groups.setdefault(ind.get(s, '?'), []).append(s)
    indret = {g: R[m].mean(axis=1) for g, m in groups.items()}
    busy = busy_mask(ev, att, dates)
    rows, daily = [], []
    for i, e in ev.iterrows():
        d = e.stock_id
        if d not in C.columns or e.announce not in dates: continue
        a = dates.get_loc(e.announce)
        end = dates.searchsorted(e.end, side='right') - 1 if pd.notna(e.end) else a
        n = end - a
        if n < 1 or a + n + 6 >= len(dates): continue
        g = ind.get(d, '?')
        peers = pick_peers(d, a, n, R, V, ind, busy, groups.get(g, []))
        if not peers: continue
        P = [p for _, p in peers]
        # was D already inside a disposal on announce day (stacked 再次處置)?
        prior = ev[(ev.stock_id == d) & (ev.announce < e.announce)]
        in_disp = bool(((prior.start <= e.announce) & (prior.end >= e.announce)).any())
        cD = C[d].values; oD = O[d].values; hD = H[d].values; lD = L[d].values
        cP = C[P].mean(axis=1).values  # price-relative basket via returns below
        def basket_ret(i0, px0, i1, px1):
            # px: 'c' or 'o' ; average of member returns (equal weight)
            a0 = (C if px0 == 'c' else O)[P].iloc[i0].values; a1 = (C if px1 == 'c' else O)[P].iloc[i1].values
            return np.nanmean(a1 / a0 - 1)
        def dret(i0, px0, i1, px1):
            a0 = cD[i0] if px0 == 'c' else oD[i0]; a1 = cD[i1] if px1 == 'c' else oD[i1]
            return a1 / a0 - 1
        r = dict(ev=i, stock_id=d, name=e['name'], industry=g, announce=e.announce, regime=e.regime,
                 second=e.second, minutes=e.minutes, n=n, in_disp_at_entry=in_disp,
                 peers=','.join(P), corr_pre=np.mean([c for c, _ in peers]), corr_top=peers[0][0])
        # pre-run (6 days into announce) relative strength
        r['D_pre6'] = cD[a] / cD[a - 6] - 1
        r['P_pre6'] = basket_ret(a - 6, 'c', a, 'c')
        r['mkt_pre6'] = (1 + mkt.iloc[a - 5:a + 1]).prod() - 1
        r['D_lockup0'] = locked_up(cD[a], cD[a - 1], hD[a], lD[a])
        # windows: (label, entry idx, entry px, exit idx, exit px)
        W = [('c0_cn', a, 'c', a + n, 'c'),            # 公告日收 -> 處置末日收
             ('c0_c1', a, 'c', a + 1, 'c'),            # 處置第1天
             ('o1_cn', a + 1, 'o', a + n, 'c'),
             ('c0_ox', a, 'c', a + n + 1, 'o'),        # -> 出關日開
             ('c0_cx', a, 'c', a + n + 1, 'c'),        # -> 出關日收
             ('cn_cx5', a + n, 'c', a + n + 5, 'c'),   # 出關前一日收 -> 出關後第5天
             ('ox_cx3', a + n + 1, 'o', a + n + 3, 'c')]
        for lab, i0, p0, i1, p1 in W:
            rD = dret(i0, p0, i1, p1); rP = basket_ret(i0, p0, i1, p1)
            r[f'D_{lab}'] = rD; r[f'P_{lab}'] = rP; r[f'S_{lab}'] = rD - rP
            r[f'I_{lab}'] = (1 + indret[g].iloc[i0 + 1:i1 + 1]).prod() - 1 if p0 == 'c' else np.nan
            r[f'M_{lab}'] = (1 + mkt.iloc[i0 + 1:i1 + 1]).prod() - 1 if p0 == 'c' else np.nan
        # exit-day lock check for the main window (c0 -> cn): need to BUY D if short D, SELL D if long D
        r['D_lockup_n'] = locked_up(cD[a + n], cD[a + n - 1], hD[a + n], lD[a + n])
        r['D_lockdn_n'] = locked_dn(cD[a + n], cD[a + n - 1], hD[a + n], lD[a + n])
        r['D_lockup_1'] = locked_up(cD[a + 1], cD[a], hD[a + 1], lD[a + 1])
        r['D_lockdn_1'] = locked_dn(cD[a + 1], cD[a], hD[a + 1], lD[a + 1])
        # daily return co-movement inside disposal vs formation
        rd = R[d].iloc[a + 1:a + n + 1].values; rp = R[P].iloc[a + 1:a + n + 1].mean(axis=1).values
        for k in range(n):
            daily.append(dict(ev=i, regime=e.regime, second=e.second, k=k + 1, rD=rd[k], rP=rp[k],
                              rI=indret[g].iloc[a + 1 + k], rM=mkt.iloc[a + 1 + k]))
        rd0 = R[d].iloc[a - 130:a - 10].values; rp0 = R[P].iloc[a - 130:a - 10].mean(axis=1).values
        ok = ~np.isnan(rd0) & ~np.isnan(rp0)
        r['beta_pre'] = np.cov(rd0[ok], rp0[ok])[0, 1] / np.var(rp0[ok]) if ok.sum() > 30 else np.nan
        rows.append(r)
    return pd.DataFrame(rows), pd.DataFrame(daily)

def pair_cost(direction, days, d_in_auction_entry, d_in_auction_exit):
    """direction +1 = long D short P ; -1 = short D long P. Returns cost as fraction of one leg notional
    (pair P&L measured as rD - rP per unit per leg)."""
    sD_in = SLIP_D_AUCTION if d_in_auction_entry else SLIP_D_NORMAL
    sD_out = SLIP_D_AUCTION if d_in_auction_exit else SLIP_D_NORMAL
    c = 4 * FEE + 2 * TAX + sD_in + sD_out + 2 * SLIP_P + SBL_FEE
    yrs = max(days, 1) * 1.4 / 365
    c += (BORROW_P_ANNUAL if direction > 0 else BORROW_D_ANNUAL) * yrs
    return c
