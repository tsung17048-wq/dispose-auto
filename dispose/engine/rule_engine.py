"""處置雷達唯一的規則引擎。

所有「會不會列注意、會不會處置、門檻價多少」都從這裡算：
- rules.json 是有生效期間的規則表（依日期取當時版本）
- features() 從行情建出每檔每天的指標（6 日漲幅、起迄漲幅、均量、週轉率）與大盤／同業平均
- clauses() 判斷某一天、某個收盤價與成交量會成立哪幾款
- scan() 從跌停到漲停逐檔位丟進 clauses()，得到明天的價位表
回測重播（replay_test.py）、每日預測（build_app.py）、網頁試算都讀同一份結果。
"""
import json, os, math
import numpy as np, pandas as pd
import calc

HERE = os.path.dirname(__file__)
RJ = json.load(open(os.path.join(HERE, 'rules.json'), encoding='utf-8'))
COM = RJ['common']
AVG60_INCLUDES_TODAY = True   # 由官方公告的「放大 X 倍」校準，見 replay_test.py


def par(market, key, date=None):
    """取參數：先找該市場在該日期生效的版本（versions），再找市場固定差異，最後用共同值。"""
    if date is not None:
        d = pd.Timestamp(date).strftime('%Y-%m-%d')
        for v in RJ.get('versions', []):
            if v['market'] == market and v['from'] <= d < v['to'] and key in v['params']:
                return v['params'][key]
    return RJ.get('market_overrides', {}).get(market, {}).get(key, COM.get(key))


def rule(market, date):
    d = pd.Timestamp(date).strftime('%Y-%m-%d')
    for r in RJ['rules']:
        if r['market'] == market and r['from'] <= d < r['to']:
            return r
    raise KeyError((market, d))


# ---------------------------------------------------------------- features
def features(q, ind_map, pe_map=None):
    """q: quotes (date, stock_id, market, close, chg, volume, shares). Returns per-stock-day frame + market/industry aggregates."""
    p = q.sort_values(['stock_id', 'date']).copy()
    g = p.groupby('stock_id')
    prev = g.close.shift(1)
    # 用交易所公布的漲跌價差算報酬（除權息日不會被當成大跌）
    p['ro'] = np.where(p.chg.notna() & (p.close - p.chg > 0), p.chg / (p.close - p.chg), p.close / prev - 1)
    p['ro'] = p.ro.replace([np.inf, -np.inf], np.nan)
    g = p.groupby('stock_id')
    p['s6'] = g.ro.transform(lambda s: s.rolling(6, min_periods=6).sum())
    p['s5'] = g.ro.transform(lambda s: s.rolling(5, min_periods=5).sum())
    p['close6'] = g.close.shift(5)            # 6 日起迄的起點收盤（第一款舊制價差條款）
    p['cl'] = g.ro.transform(lambda s: np.log1p(s.fillna(0)).cumsum())
    for n, _, _ in COM['c2']:
        p[f'w{n}'] = np.expm1(p.cl - g.cl.shift(n - 1))
    if AVG60_INCLUDES_TODAY:
        p['avg60'] = g.volume.transform(lambda s: s.rolling(60, min_periods=20).mean())
    else:
        p['avg60'] = g.volume.transform(lambda s: s.shift(1).rolling(60, min_periods=20).mean())
    p['avg60_prev'] = g.volume.transform(lambda s: s.shift(1).rolling(60, min_periods=20).mean())
    p['mult'] = p.volume / p.avg60
    p['mult6'] = g.volume.transform(lambda s: s.rolling(6, min_periods=6).mean()) / p.avg60   # 第九款：6 日均量放大倍數
    p['vmax5'] = g.volume.transform(lambda s: s.shift(1).rolling(5, min_periods=1).max())      # 第九、十款重複注意的除外（三）
    p['hi6'] = g.close.transform(lambda s: s.rolling(6, min_periods=6).max())                  # 第十一款：當天是否 6 日最高／最低
    p['lo6'] = g.close.transform(lambda s: s.rolling(6, min_periods=6).min())
    p['turn'] = p.volume / (p.shares * p.market.map(lambda m: par(m, 'turnover_denominator_adj') or 1.0)) if 'shares' in p else np.nan
    p['turn6'] = p.groupby('stock_id').turn.transform(lambda s: s.rolling(6, min_periods=6).sum()) if 'shares' in p else np.nan   # 第十款
    p['ind'] = p.stock_id.map(ind_map)
    pe = pe_map or {}
    p['pe'] = p.stock_id.map(lambda s: pe.get(s, (np.nan, np.nan))[0])
    p['pb'] = p.stock_id.map(lambda s: pe.get(s, (np.nan, np.nan))[1])
    cols = ['s6', 's5'] + [f'w{n}' for n, _, _ in COM['c2']]
    mk = p.groupby(['market', 'date'])[cols + ['mult', 'turn', 'mult6', 'turn6']].mean().add_prefix('m_')
    ik = p.groupby(['market', 'ind', 'date'])[cols].mean().add_prefix('i_')
    ik['i_n'] = p.groupby(['market', 'ind', 'date']).s6.count()
    return p.reset_index(drop=True), mk, ik


# ---------------------------------------------------------------- clauses
def _beats(x, m, i, diff, use_ind, up):
    """漲（跌）幅要比大盤和同業都多 diff。"""
    if up:
        ok = x - m >= diff
        if use_ind and i == i: ok = ok and x - i >= diff
    else:
        ok = m - x >= diff
        if use_ind and i == i: ok = ok and i - x >= diff
    return ok


def clauses(market, date, *, price, s6, close6, m6, i6, ind_n, pe, w=None, mw=None, iw=None,
            vol=None, avg60=None, m_mult=1.0, turn=None, m_turn=0.0, had_c1_30=False, up_today=True, c2_disp_60=False):
    """回傳一組成立的款別 {1,2,3,4}。s6 = 含當天的 6 日漲跌幅加總；w/mw/iw = {30:..,60:..,90:..} 起迄漲幅。"""
    R = rule(market, date)['c1']; out = set()
    if price is None or price != price: return out
    exempt_price = price < COM['min_price']
    pe_bad = pe != pe or pe <= 0 or pe >= par(market, 'c1_pe_market_only', date)
    use_ind = (not pe_bad) and (ind_n or 0) >= COM['min_industry_peers']
    # 第一款
    if not exempt_price and s6 == s6:
        for up in (True, False):
            x = s6 if up else s6
            if (up and x > R['cum']) or (not up and x < -R['cum']):
                if _beats(x, m6, i6, R['diff'], use_ind, up): out.add(1)
            if R.get('alt_cum') and close6 == close6 and close6:
                if ((up and x > R['alt_cum']) or (not up and x < -R['alt_cum'])) and abs(price - close6) >= R['alt_spread']:
                    if _beats(x, m6, i6, R['diff'], use_ind, up): out.add(1)
    # 第二款：30/60/90 日起迄漲跌幅
    if w and not exempt_price:
        pe2_bad = pe != pe or pe <= 0 or pe >= par(market, 'c2_pe_market_only', date)
        use_ind2 = (not pe2_bad) and (ind_n or 0) >= COM['min_industry_peers']
        def _ex(up, cum, diff):   # 除外：6 日漲跌沒超過 cum、或比大盤多不到 diff、或方向相反
            v = s6 if up else -s6; mv = m6 if up else -m6
            return v <= cum or v - mv < diff
        def exempt(up):
            if had_c1_30 and _ex(up, par(market, 'c2_exempt_cum', date), par(market, 'c2_exempt_diff', date)): return True
            # 60 日內最近一次處置只因第二款 → 6 日漲跌沒超過 10%、或差不到 5%、或方向相反就不列
            if c2_disp_60 and par(market, 'c2_disp_exempt', date) and _ex(up, par(market, 'c2_disp_exempt_cum', date), par(market, 'c2_disp_exempt_diff', date)): return True
            return False
        for n, th, df in par(market, 'c2', date):
            x = w.get(n)
            if x is None or x != x: continue
            mm = (mw or {}).get(n, 0) or 0; ii = (iw or {}).get(n, np.nan)
            if x > th and up_today and not exempt(True) and _beats(x, mm, ii, df, use_ind2, True): out.add(2); break
            if x < -th and not up_today and not exempt(False) and _beats(x, mm, ii, df, use_ind2, False): out.add(2); break
    # 第三、四款：6 日漲跌 25%＋差 20%，再加量或週轉率
    if not exempt_price and s6 == s6 and (s6 > par(market, 'c34_cum', date) or s6 < -par(market, 'c34_cum', date)) and _beats(s6, m6, i6, par(market, 'c34_diff', date), use_ind, s6 > 0):
        if vol is not None and avg60 and avg60 == avg60:
            mult = vol / avg60
            big_enough = (turn is not None and turn == turn and turn >= par(market, 'c3_min_turnover', date)) and vol >= (par(market, 'c3_min_lots', date) or 0) * 1000
            if mult >= COM['c3_mult'] and mult - (m_mult or 1) >= COM['c3_mult_vs_mkt'] and big_enough: out.add(3)
        if turn is not None and turn == turn and turn >= par(market, 'c4_turnover', date) and turn - (m_turn or 0) >= par(market, 'c4_vs_mkt', date): out.add(4)
    return out


def c2_only_disposals(att, disp):
    """每筆處置是否「只因第二款」：上次處置後到這次公告之間、列入處置計算的注意（一～八款）全都只有第二款。回傳 {stock_id: [(announce, bool)]}"""
    out = {}
    a = att[att.c1to8] if 'c1to8' in att else att
    for (mkt, sid), d in disp.sort_values('announce').groupby(['market', 'stock_id']):
        rows = a[(a.market == mkt) & (a.stock_id == sid)]; prev = pd.Timestamp('1900-01-01'); lst = []
        for t in d.announce:
            r = rows[(rows.date > prev) & (rows.date <= t)]
            cs = [set(c) & set(range(1, 9)) for c in r.clauses]
            lst.append((t, bool(cs) and all(c == {2} for c in cs))); prev = t
        out[(mkt, sid)] = lst
    return out


def c2_disp_flag(lst, date, cal_pos):
    """date 之前最近一次處置在 60 個營業日內、且只因第二款。"""
    past = [x for x in (lst or []) if x[0] < date]
    if not past: return False
    t, only2 = past[-1]
    return bool(only2) and cal_pos.get(date, 0) - cal_pos.get(t, -999) <= 59


def c11_spread(price):
    """第十一款價差門檻：1000～2000 元 300 元，2000 元以上每 1000 元加 150 元；1000 元以下不適用。"""
    if price is None or price != price or price <= 1000: return None
    return 300 + 150 * max(0, math.ceil((price - 2000) / 1000))


def extra_clauses(market, date, *, price, vol, value, avg60, mult6, m_mult, m_mult6, turn, m_turn, turn6, m_turn6,
                  close6, hi6, lo6, vmax5, recent=frozenset(), today=frozenset()):
    """第九～十一款（只用價量）。recent＝前 5 個營業日官方已列過的款別；today＝今天已成立的一～四款。
    重複注意的除外只做得到（三）「當日量沒超過前 5 日各日量」，當沖比例那兩項沒有資料。"""
    out = set(); X = {k: par(market, k, date) for k in ('c9_mult', 'c9_vs_mkt', 'c9_min_turnover', 'c9_min_lots', 'c9_min_value', 'c10_turn6', 'c10_turn6_vs_mkt', 'c10_turn', 'c10_turn_vs_mkt', 'c10_min_value')}
    lots = (vol or 0) / 1000
    # 第九款：6 日均量與當日量都放大 5 倍，且比全市場平均多 4 倍
    if avg60 and avg60 == avg60 and mult6 == mult6 and vol:
        m = vol / avg60
        if (mult6 >= X['c9_mult'] and mult6 - (m_mult6 or 1) >= X['c9_vs_mkt'] and m >= X['c9_mult'] and m - (m_mult or 1) >= X['c9_vs_mkt']
                and not (3 in recent or 3 in today)
                and not ((turn is not None and turn == turn and turn <= X['c9_min_turnover']) or lots <= X['c9_min_lots'] or (value or 0) <= X['c9_min_value'])
                and not (9 in recent and vmax5 == vmax5 and vol <= vmax5)):
            out.add(9)
    # 第十款：6 日累積週轉率 >50%（比全市場多 40%）＋當日週轉率 ≥10%（多 5%），成交金額 5 億以上
    if turn6 == turn6 and turn == turn and turn6 is not None:
        if (turn6 > X['c10_turn6'] and turn6 - (m_turn6 or 0) >= X['c10_turn6_vs_mkt'] and turn >= X['c10_turn'] and turn - (m_turn or 0) >= X['c10_turn_vs_mkt']
                and not (4 in recent or 4 in today) and (value or 0) >= X['c10_min_value']
                and not (10 in recent and vmax5 == vmax5 and vol <= vmax5)):
            out.add(10)
    # 第十一款：千元以上股，6 日起迄價差 ≥ 門檻，且當天是 6 日最高（漲）或最低（跌）
    th = c11_spread(price)
    if th and close6 == close6 and 11 not in recent:
        if price - close6 >= th and price >= hi6 - 1e-9: out.add(11)
        elif close6 - price >= th and price <= lo6 + 1e-9: out.add(11)
    return out


def c34_price_ok(market, date, *, price, s6, m6, i6, ind_n, pe):
    """第三、四款的價格條件（量另外看）。"""
    if price < COM['min_price'] or s6 != s6: return False
    pe_bad = pe != pe or pe <= 0 or pe >= par(market, 'c1_pe_market_only', date)
    use_ind = (not pe_bad) and (ind_n or 0) >= COM['min_industry_peers']
    return (s6 > par(market, 'c34_cum', date) or s6 < -par(market, 'c34_cum', date)) and _beats(s6, m6, i6, par(market, 'c34_diff', date), use_ind, s6 > 0)


# ---------------------------------------------------------------- price table for tomorrow
def ticks_between(lo, hi):
    out = []; x = calc.round_up_tick(lo)
    while x <= hi + 1e-9:
        out.append(round(x, 2)); x = calc.round_up_tick(x + calc.tick(x) * 0.999)
    return out


def scan(market, date, *, close, s5, close6_next, m6, i6, ind_n, pe, base_w=None, mw=None, iw=None,
         avg60=None, shares=None, m_mult=1.0, m_turn=0.0, had_c1_30=False, c2_disp_60=False):
    """明天每個檔位會成立哪幾款（只看價格的第一、二款）以及第三四款的價格條件。
    base_w: {n: 截至今天的 (n-1) 日累積報酬}，明天的起迄報酬 = (1+base)*(price/close)-1。
    回傳 dict(rows=[(price, ret, [clauses], c34)], c1_up, c1_dn, c2_up, c34_up, c34_dn, vol3, vol4)。"""
    lo, hi = calc.limit_dn(close), calc.limit_up(close)
    rows = []
    for px in ticks_between(lo, hi):
        r = px / close - 1; s6 = s5 + r
        w = {n: (1 + b) * (px / close) - 1 for n, b in (base_w or {}).items() if b == b}
        cl = clauses(market, date, price=px, s6=s6, close6=close6_next, m6=m6, i6=i6, ind_n=ind_n, pe=pe,
                     w=w, mw=mw, iw=iw, had_c1_30=had_c1_30, up_today=px > close, c2_disp_60=c2_disp_60)
        ok34 = c34_price_ok(market, date, price=px, s6=s6, m6=m6, i6=i6, ind_n=ind_n, pe=pe)
        rows.append((px, round(r, 4), sorted(cl), ok34))
    def first(pred, rev=False):
        seq = reversed(rows) if rev else rows
        for px, r, cl, ok in seq:
            if pred(px, cl, ok): return px
        return None
    upside = lambda px: s5 + px / close - 1 > 0      # 漲方向的條件（6 日加總為正）
    res = dict(rows=rows,
        c1_up=first(lambda px, cl, ok: upside(px) and 1 in cl),
        c1_dn=first(lambda px, cl, ok: not upside(px) and 1 in cl, rev=True),
        c2_up=first(lambda px, cl, ok: px > close and 2 in cl),
        c34_up=first(lambda px, cl, ok: upside(px) and ok),
        c34_dn=first(lambda px, cl, ok: not upside(px) and ok, rev=True),
        vol3=None if not avg60 or avg60 != avg60 else int(math.ceil(max(max(COM['c3_mult'], (m_mult or 1) + COM['c3_mult_vs_mkt']) * avg60 / 1000, par(market, 'c3_min_lots', date) or 0, (par(market, 'c3_min_turnover', date) or 0) * (shares or 0) * (par(market, 'turnover_denominator_adj') or 1.0) / 1000))),
        vol4=None if not shares else int(math.ceil((max(par(market, 'c4_turnover', date), (m_turn or 0) + par(market, 'c4_vs_mkt', date))) * shares * (par(market, 'turnover_denominator_adj') or 1.0) / 1000)))
    # 不論漲跌都會列注意（門檻低於跌停）
    res['always'] = all(cl for _, _, cl, _ in rows) if rows else False
    return res
