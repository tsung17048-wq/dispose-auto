"""第十三款：當沖占比過高（看「公告日的前一個營業日」，所以前一晚就能知道）。

條文（櫃買異常標準第十四條，115/12/18 起；上市用同一套，以重播驗證）：前一營業日同時符合
  1. 最近 6 個營業日當沖量合計 ÷ 總成交量合計 > 60%
  2. 當天當沖量 ÷ 當天總成交量 > 60%
除外：週轉率 ≤5%、成交金額 ≤5 億、當沖量 ≤5000 張；
      或公告日前 5 個營業日內已列過第十三款，而且這天的當沖量沒有超過之前 5 個營業日的各日當沖量。
資料：證交所 TWTB4U、櫃買 intraday/stat（scripts/fetch_daytrade.py）。

python3 daytrade.py replay  → 用官方注意公告重播，結果寫 reports/daytrade_replay.json
"""
import os, sys, json, glob, re
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import load, rule_engine as RE

DIR = os.path.join(load.DATA, 'daytrade')
TPEX_ADJ = 0.992   # 上櫃官方占比的分母含零股、盤後等成交，比每日行情表的量略大 → 占比乘 0.992（8/10~12/21 重播校準：多報 52 筆降到約 25 筆、漏報 0）
EDGE = 0.61        # 上櫃 60~61% 仍可能因分母差異不成立，標成「剛過門檻」
KEYS = ('c13_ratio6', 'c13_ratio1', 'c13_min_turnover', 'c13_min_value', 'c13_min_lots')


def load_daytrade():
    """每檔每天的當沖成交股數（只收四碼普通股，ETF 不適用第十三款）。"""
    rows = []
    for f in sorted(glob.glob(os.path.join(DIR, '*_2*.json'))):
        j = json.load(open(f, encoding='utf-8')); m = 'TWSE' if os.path.basename(f).startswith('twse') else 'TPEx'
        i, v = j['fields'].index('證券代號'), j['fields'].index('當日沖銷交易成交股數')
        for r in j['data']:
            sid = r[i].strip()
            if re.fullmatch(r'[1-9]\d{3}', sid): rows.append((m, pd.Timestamp(j['date']), sid, load._num(r[v])))
    return pd.DataFrame(rows, columns=['market', 'date', 'stock_id', 'dt'])


def features(p, d=None):
    """p = rule_engine.features() 的行情表。回傳含當沖占比的表；當天沒有當沖資料的市場該日 dt 為 NaN。"""
    d = load_daytrade() if d is None else d
    x = p[p.stock_id.str.match(r'[1-9]')][['market', 'date', 'stock_id', 'close', 'volume', 'value', 'turn']].merge(d, on=['market', 'date', 'stock_id'], how='left')
    have = set(zip(d.market, d.date))
    ok = np.array([(m, t) in have for m, t in zip(x.market, x.date)], dtype=bool)
    x.loc[ok & x.dt.isna(), 'dt'] = 0.0        # 當天有官方表但沒這檔＝不能當沖，當沖量 0
    x = x.sort_values(['stock_id', 'date']).reset_index(drop=True)
    g = x.groupby('stock_id')
    x['r1'] = x.dt / x.volume
    x['r6'] = g.dt.transform(lambda s: s.rolling(6, min_periods=6).sum()) / g.volume.transform(lambda s: s.rolling(6, min_periods=6).sum())
    x.loc[x.market == 'TPEx', ['r1', 'r6']] *= TPEX_ADJ
    x['dtmax5'] = g.dt.transform(lambda s: s.shift(1).rolling(5, min_periods=1).max())
    return x


def reasons(r, market, notice_date, recent13):
    """回傳 (是否成立, 沒過的條件)。notice_date＝公告日（資料日的下一個營業日）。"""
    P = {k: RE.par(market, k, notice_date) for k in KEYS}; miss = []
    if not (r.r6 == r.r6 and r.r6 > P['c13_ratio6']): miss.append('6日占比')
    if not (r.r1 == r.r1 and r.r1 > P['c13_ratio1']): miss.append('當日占比')
    if not (r.turn == r.turn and r.turn > P['c13_min_turnover']): miss.append('週轉率')
    if not (r.value == r.value and r.value > P['c13_min_value']): miss.append('成交金額')
    if not (r.dt == r.dt and r.dt > P['c13_min_lots'] * 1000): miss.append('當沖張數')
    if recent13 and r.dtmax5 == r.dtmax5 and r.dt <= r.dtmax5: miss.append('5日內已公告且當沖量未創高')
    return not miss, miss


def recent13(att13, market, sid, days5):
    return any((market, sid, t) in att13 for t in days5)


def att13_set(att):
    return {(a.market, a.stock_id, a.date) for a in att[att.clauses.map(lambda c: 13 in c)].itertuples()}


def next_list(x, att, asof, nxt, cal):
    """資料日 asof 收盤後，推算下一個營業日 nxt 會公告第十三款的名單；另附差一點的。
    某市場當天的當沖資料還沒公布 → 該市場列在 pending。"""
    a13 = att13_set(att); t = x[x.date == asof]; hit, near = [], []
    pend = [m for m in ('TWSE', 'TPEx') if not t[t.market == m].dt.notna().any()]
    days5 = [d for d in cal if d <= asof][-5:]
    for r in t[t.r1.notna() & (t.r1 > 0.5) & (t.r6 > 0.5)].itertuples():
        ok, miss = reasons(r, r.market, nxt, recent13(a13, r.market, r.stock_id, days5))
        rec = dict(id=r.stock_id, market=r.market, r6=round(r.r6, 4), r1=round(r.r1, 4), dt_lots=int(r.dt / 1000), turn=None if r.turn != r.turn else round(r.turn, 4),
                   value=None if r.value != r.value else round(r.value / 1e8, 2), miss=miss,
                   edge=bool(ok and r.market == 'TPEx' and min(r.r6, r.r1) < EDGE))
        if ok: hit.append(rec)
        elif len(miss) == 1: near.append(rec)
    key = lambda r: -r['r1']
    return dict(data_date=asof.strftime('%Y-%m-%d'), notice_date=nxt.strftime('%Y-%m-%d'), pending=pend, hit=sorted(hit, key=key), near=sorted(near, key=key))


def replay():
    import replay_test as RT
    q = load.load_quotes_all(); q = q[q.date >= '2026-07-01'].copy(); q['shares'] = q.shares.fillna(q.stock_id.map(RT.cap_shares()))
    p, _, _ = RE.features(q, RT.company_maps(), RT.pe_map()); att = load.load_attention(); x = features(p)
    a13 = att13_set(att); info = {(a.market, a.stock_id, a.date): a.info for a in att.itertuples()}
    res, detail, err = {}, [], []
    for m in ('TWSE', 'TPEx'):
        cal = sorted(x[(x.market == m)].date.unique()); have = set(x[(x.market == m) & x.r6.notna()].date.unique())
        for i, d in enumerate(cal[1:], 1):
            y = cal[i - 1]
            if y not in have or d < pd.Timestamp('2026-08-10'): continue
            k = ('12/18 前' if d < pd.Timestamp('2026-12-18') else '12/18 起'); s = res.setdefault((m, k), dict(days=0, tp=0, fp=0, fn=0)); s['days'] += 1
            t = x[(x.market == m) & (x.date == y)]; days5 = cal[max(0, i - 5):i]
            off = {z[1] for z in a13 if z[0] == m and z[2] == d and re.match('[1-9]', z[1])}; pred = set()
            for r in t.itertuples():
                if not (r.r1 == r.r1 and (r.r1 > .5 or r.stock_id in off)): continue
                ok, miss = reasons(r, m, d, recent13(a13, m, r.stock_id, days5))
                if ok: pred.add(r.stock_id)
                if ok != (r.stock_id in off): detail.append(dict(market=m, date=str(d)[:10], id=r.stock_id, pred=ok, miss=miss, r6=round(r.r6, 4), r1=round(r.r1, 4), turn=r.turn, value=r.value, lots=r.dt / 1000, dtmax5=r.dtmax5 / 1000))
                if r.stock_id in off:
                    z = re.search(r'(?:比率|比率達)\s*([\d.]+)%.*?(?:比率|成交量)達?\s*([\d.]+)%[^%]*第十三款', info[(m, r.stock_id, d)].split('第十二款')[-1])
                    if z: err.append(max(abs(r.r1 * 100 - float(z[2])), 0))
            s['tp'] += len(pred & off); s['fp'] += len(pred - off); s['fn'] += len(off - pred)
    out = {f'{m} {k}': dict(v, precision=round(v['tp'] / max(1, v['tp'] + v['fp']), 4), recall=round(v['tp'] / max(1, v['tp'] + v['fn']), 4)) for (m, k), v in res.items()}
    out['ratio_error_pct_points'] = dict(n=len(err), median=float(np.median(err)) if err else None, p95=float(np.percentile(err, 95)) if err else None)
    return out, detail


if __name__ == '__main__':
    out, detail = replay()
    json.dump(dict(summary=out, detail=detail), open(os.path.join(load.DATA, '..', 'reports', 'daytrade_replay.json'), 'w'), ensure_ascii=False, indent=1, default=float)
    print(json.dumps(out, ensure_ascii=False, indent=1))
