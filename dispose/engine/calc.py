"""進處置價 calculator: price needed tomorrow to be listed 注意, and whether that completes a disposal trigger."""
import numpy as np, pandas as pd

# thresholds by notice-rule version
RULES = {   # 第一款; b = alternative leg with absolute price spread (deleted 2026-12-18)
    ('TWSE', 'pre_20261218'): dict(c1_cum=0.32, c1_diff=0.20, c1b_cum=0.25, c1b_spread=50.0),
    ('TPEx', 'pre_20261218'): dict(c1_cum=0.30, c1_diff=0.20, c1b_cum=0.23, c1b_spread=40.0),
    ('TWSE', 'post_20261218'): dict(c1_cum=0.35, c1_diff=0.30, c1b_cum=None),
    ('TPEx', 'post_20261218'): dict(c1_cum=0.35, c1_diff=0.30, c1b_cum=None),
}
def rule_for(market, date):
    import pandas as pd
    return RULES[(market, 'post_20261218' if pd.Timestamp(date) >= pd.Timestamp('2026-12-18') else 'pre_20261218')]
C34_CUM, C34_DIFF = 0.25, 0.20          # 第三、四款 price leg (unchanged 12/18)
C3_VOL_MULT, C4_TURNOVER = 5.0, 0.10

def tick(p):
    return 0.01 if p < 10 else 0.05 if p < 50 else 0.1 if p < 100 else 0.5 if p < 500 else 1 if p < 1000 else 5

def round_up_tick(p):
    t = tick(p); return np.ceil(p / t - 1e-9) * t

def round_dn_tick(p):
    t = tick(p); return np.floor(p / t + 1e-9) * t

def limit_up(c):  return round_dn_tick(c * 1.10)
def limit_dn(c):  return round_up_tick(c * 0.90)

def needed_prices(close, last5_pct, mkt5_pct=0.0, ind5_pct=0.0, market='TWSE', date='2026-12-19'):
    """last5_pct: sum of the stock's last 5 daily % changes (as fraction). mkt5/ind5: same for market / industry.
    Assumes market & industry flat tomorrow. Returns dict of up/down price thresholds (None if beyond limit)."""
    R = rule_for(market, date); out = {}
    def need(cum, diff, sign):
        if sign > 0: r = max(cum - last5_pct, diff + max(mkt5_pct, ind5_pct) - last5_pct)
        else:        r = min(-cum - last5_pct, -diff + min(mkt5_pct, ind5_pct) - last5_pct)
        return r
    for sign, key in [(1, 'up'), (-1, 'dn')]:
        r1 = need(R['c1_cum'], R['c1_diff'], sign) + sign * 1e-6
        r34 = need(C34_CUM, C34_DIFF, sign) + sign * 1e-6
        p1 = close * (1 + r1); p34 = close * (1 + r34)
        lim = limit_up(close) if sign > 0 else limit_dn(close)
        fix = round_up_tick if sign > 0 else round_dn_tick
        ok = (lambda p: p <= lim) if sign > 0 else (lambda p: p >= lim)
        out[f'c1_{key}'] = fix(p1) if ok(fix(p1)) else None
        out[f'c34_{key}'] = fix(p34) if ok(fix(p34)) else None
        out[f'c1_{key}_ret'] = r1; out[f'c34_{key}_ret'] = r34
    return out

def notice_state(flags_c1, flags_c18):
    """flags since last disposal announcement (oldest→newest, trading days up to today).
    Returns what one more notice tomorrow would complete."""
    c1 = list(flags_c1); c18 = list(flags_c18)
    def tail_true(a):
        n = 0
        for x in reversed(a):
            if not x: break
            n += 1
        return n
    s = dict(c1_streak=tail_true(c1), c18_streak=tail_true(c18),
             c18_in9=sum(c18[-9:]), c18_in29=sum(c18[-29:]))
    s['trig_if_c1'] = s['c1_streak'] >= 2 or s['c18_streak'] >= 4 or s['c18_in9'] >= 5 or s['c18_in29'] >= 11
    s['trig_if_c18'] = s['c18_streak'] >= 4 or s['c18_in9'] >= 5 or s['c18_in29'] >= 11
    # days to disposal if notice every day from tomorrow (c1 each day)
    s['min_days'] = min(max(1, 3 - s['c1_streak']), max(1, 5 - s['c18_streak']), max(1, 6 - s['c18_in9']), max(1, 12 - s['c18_in29']))
    return s
