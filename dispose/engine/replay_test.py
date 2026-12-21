"""規則重播測試：拿 8/10 起每天的官方注意、處置公告當標準答案。

A. 注意款別重播（上櫃，行情完整）：用 D 的實際收盤與量，讓 rule_engine 判斷 D 會列哪幾款，和官方 D 的公告比。
B. 處置重播（上市＋上櫃）：用官方注意紀錄，依處置條件判斷 D 晚上會不會公告處置，和官方處置公告比。
結果寫到 reports/replay_latest.json；未達門檻 exit 1（run_daily.sh 就不發布）。
"""
import sys, os, json, re
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import load, rule_engine as RE

OUT = os.path.join(load.DATA, '..', 'reports'); os.makedirs(OUT, exist_ok=True)
START = pd.Timestamp('2026-08-10')
PASS = dict(c1_recall=0.95, c1_precision=0.85, dispose_recall=0.95, dispose_precision=0.90)


def company_maps():
    ind = {}
    for f in ('twse_company.json', 'tpex_company.json'):
        try: js = json.load(open(os.path.join(load.DATA, f)))
        except Exception: continue
        for d in js:
            k = d.get('公司代號') or d.get('SecuritiesCompanyCode'); v = d.get('產業別') or d.get('SecuritiesIndustryCode')
            if k: ind[k] = v
    return ind


def pe_map():
    pe = {}
    for name, a, b, c in (('twse_pe', 'Code', 'PEratio', 'PBratio'), ('tpex_pe', 'SecuritiesCompanyCode', 'PriceEarningRatio', 'PriceBookRatio')):
        f = os.path.join(load.DATA, 'live', f'{name}_latest.json')
        if os.path.exists(f):
            for r in json.load(open(f)) or []:
                pe[r.get(a)] = (load._num(r.get(b)), load._num(r.get(c)))
    return pe


def cap_shares():
    out = {}
    try:
        for d in json.load(open(os.path.join(load.DATA, 'twse_company.json'))):
            out[d['公司代號']] = float(str(d['實收資本額']).replace(',', '')) / (float((re.sub(r'[^0-9.]', '', str(d.get('普通股每股面額') or '')) or '10') or 10) or 10)
    except Exception: pass
    return out


def clause_replay(att, q, mkt='TPEx', start=START, disp=None):
    q = q[q.market == mkt].copy()
    if 'shares' not in q: q['shares'] = np.nan
    q['shares'] = q.shares.fillna(q.stock_id.map(cap_shares()))
    p, mk, ik = RE.features(q, company_maps(), pe_map())
    p = p[p.date >= start]
    off = att[(att.market == mkt) & (att.date >= start)].set_index(['stock_id', 'date'])
    # 30 營業日內是否已列第一款（看滿 30 個營業日，不受處置歸零影響）
    cal = sorted(q.date.unique()); pos = {d: i for i, d in enumerate(cal)}
    c1days = att[(att.market == mkt) & att.c1].groupby('stock_id').date.apply(lambda s: sorted(pos[d] for d in s if d in pos)).to_dict()
    c2d = RE.c2_only_disposals(att, disp) if disp is not None else {}
    # 每檔每天：前 5 個營業日官方列過的款別（第九～十一款的除外要用）
    offc = att[att.market == mkt].groupby(['stock_id', 'date']).clauses.apply(lambda x: set().union(*map(set, x))).to_dict()
    rows = []
    for r in p.itertuples():
        if r.s6 != r.s6: continue
        key = (mkt, r.date)
        m = mk.loc[key] if key in mk.index else None
        ikey = (mkt, r.ind, r.date)
        i = ik.loc[ikey] if ikey in ik.index else None
        i_n = int(i.i_n) if i is not None else 0
        d0 = pos.get(r.date, 0)
        had = any(d0 - 29 <= x < d0 for x in c1days.get(r.stock_id, []))
        w = {n: getattr(r, f'w{n}') for n, _, _ in RE.COM['c2']}
        mw = {n: m[f'm_w{n}'] for n, _, _ in RE.COM['c2']} if m is not None else {}
        iw = {n: i[f'i_w{n}'] for n, _, _ in RE.COM['c2']} if i is not None else {}
        pred = RE.clauses(mkt, r.date, price=r.close, s6=r.s6, close6=r.close6, m6=m.m_s6 if m is not None else 0,
                          i6=i.i_s6 if i is not None else np.nan, ind_n=i_n, pe=r.pe, w=w, mw=mw, iw=iw,
                          vol=r.volume, avg60=r.avg60, m_mult=m.m_mult if m is not None else 1, turn=r.turn,
                          m_turn=m.m_turn if m is not None else 0, had_c1_30=had, up_today=(r.ro or 0) > 0,
                          c2_disp_60=RE.c2_disp_flag(c2d.get((mkt, r.stock_id)), r.date, pos))
        recent = set().union(*[offc.get((r.stock_id, cal[k]), set()) for k in range(max(0, d0 - 5), d0)]) if d0 else set()
        pred |= RE.extra_clauses(mkt, r.date, price=r.close, vol=r.volume, value=getattr(r, 'value', np.nan), avg60=r.avg60, mult6=r.mult6,
                                 m_mult=m.m_mult if m is not None else 1, m_mult6=m.m_mult6 if m is not None else 1, turn=r.turn,
                                 m_turn=m.m_turn if m is not None else 0, turn6=r.turn6, m_turn6=m.m_turn6 if m is not None else 0,
                                 close6=r.close6, hi6=r.hi6, lo6=r.lo6, vmax5=r.vmax5, recent=recent, today=pred)
        o = off.loc[(r.stock_id, r.date)] if (r.stock_id, r.date) in off.index else None
        oc = set(o.clauses) if o is not None else set()
        if pred & {1, 2, 3, 4, 9, 10, 11} or oc & {1, 2, 3, 4, 9, 10, 11}:
            info = str(o['info']) if o is not None else ''
            mx = re.search(r'放大([\d.]+)倍', info)
            rows.append(dict(stock_id=r.stock_id, date=r.date, pred=sorted(pred), off=sorted(oc & set(range(1, 14))),
                             s6=r.s6, mult=r.mult, mult_prev=r.volume / r.avg60_prev if r.avg60_prev else np.nan,
                             off_mult=float(mx[1]) if mx else np.nan, regime='post' if r.date >= pd.Timestamp('2026-12-18') else 'pre'))
    df = pd.DataFrame(rows)
    res = {}
    for c in (1, 2, 3, 4, 9, 10, 11):
        P = df.pred.map(lambda x: c in x); O = df.off.map(lambda x: c in x)
        tp = int((P & O).sum()); fp = int((P & ~O).sum()); fn = int((~P & O).sum())
        res[f'c{c}'] = dict(tp=tp, fp=fp, fn=fn, precision=round(tp / max(tp + fp, 1), 4), recall=round(tp / max(tp + fn, 1), 4))
    k = df.dropna(subset=['off_mult'])
    res['avg60_calib'] = dict(n=len(k), err_incl_today=round(float((k.mult - k.off_mult).abs().median()), 3),
                              err_excl_today=round(float((k.mult_prev - k.off_mult).abs().median()), 3))
    df.to_csv(os.path.join(OUT, 'replay_clauses.csv' if mkt == 'TPEx' else f'replay_clauses_{mkt}.csv'), index=False)
    return res, df


def dispose_replay(att, disp, cal_by_mkt):
    rd = RE.RJ['dispose']; out = {}; miss = {}
    for mkt, cal in cal_by_mkt.items():
        a = att[att.market == mkt]; d = disp[(disp.market == mkt) & ~disp.manual]
        first = a.date.min()
        ev_start = max(START, cal[min(len(cal) - 1, next(i for i, x in enumerate(cal) if x >= first) + 29)])
        pred = set()
        for sid, g in a.groupby('stock_id'):
            c1 = set(g[g.c1].date); c18 = set(g[g.c1to8].date)
            anns = set(d[d.stock_id == sid].announce); ri = -1
            for ti, t in enumerate(cal):
                if t < first: continue
                w = cal[max(ri + 1, ti - 29): ti + 1]
                run = lambda n, S: len(w) >= n and all(x in S for x in w[-n:])
                tr = run(rd['c1_run'], c1) or run(rd['any_run'], c18) or sum(x in c18 for x in w[-10:]) >= rd['in10'] or sum(x in c18 for x in w[-30:]) >= rd['in30']
                if tr and t >= ev_start: pred.add((sid, t))
                if t in anns or tr: ri = ti
        act = {(r.stock_id, r.announce) for r in d.itertuples() if ev_start <= r.announce <= cal[-1]}
        tp = len(pred & act)
        out[mkt] = dict(start=str(ev_start.date()), end=str(cal[-1].date()), actual=len(act), predicted=len(pred), hit=tp,
                        recall=round(tp / max(len(act), 1), 4), precision=round(tp / max(len(pred), 1), 4))
        miss[mkt] = dict(missed=[f'{s} {t.date()}' for s, t in sorted(act - pred)], extra=[f'{s} {t.date()}' for s, t in sorted(pred - act)])
    return out, miss


def main():
    att = load.load_attention(); disp = load.load_disposals(); q = load.load_quotes_all()
    q = q[q.date >= pd.Timestamp('2026-03-01')]
    tcal = sorted(q[q.market == 'TPEx'].date.unique())
    cres, _ = clause_replay(att, q, disp=disp)
    # 上市款別重播：官方注意 8/3 起 → 從 9/1 起算（前面要留 6 日、30 日窗口）；只回報、不擋發布
    try: twres, _ = clause_replay(att, q, 'TWSE', pd.Timestamp('2026-09-01'), disp=disp)
    except Exception as e: twres = dict(error=str(e))
    dres, dmiss = dispose_replay(att, disp, {'TPEx': tcal, 'TWSE': tcal})
    ok = (cres['c1']['recall'] >= PASS['c1_recall'] and cres['c1']['precision'] >= PASS['c1_precision'] and
          all(v['recall'] >= PASS['dispose_recall'] and v['precision'] >= PASS['dispose_precision'] for v in dres.values()))
    rep = dict(run=pd.Timestamp.now(tz='Asia/Taipei').strftime('%Y-%m-%d %H:%M'), passed=bool(ok), thresholds=PASS,
               clauses_tpex=cres, clauses_twse=twres, dispose=dres, dispose_detail=dmiss,
               note='第一～四款用 D 當天實際收盤與量重播（上櫃）；處置用官方注意紀錄重播；上市款別重播 9/1 起（官方注意 8/3 起、官方行情 4/1 起），只回報不擋發布；人工管制撮合（全額交割）不列入。本益比用最新一筆代替歷史值。')
    json.dump(rep, open(os.path.join(OUT, 'replay_latest.json'), 'w'), ensure_ascii=False, indent=1)
    print(json.dumps(dict(passed=ok, c=cres, tw=twres, d=dres), ensure_ascii=False))
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
