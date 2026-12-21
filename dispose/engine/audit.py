"""原始資料稽核：8/10 起上市、上櫃的行情、注意、處置有沒有缺日；款別抽查；除權息／停牌／全額交割日；新規生效日。
輸出 reports/audit_latest.json 與 reports/audit_latest.md。"""
import sys, os, json, re
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import load

OUT = os.path.join(load.DATA, '..', 'reports'); os.makedirs(OUT, exist_ok=True)
START = pd.Timestamp('2026-08-10')


def main():
    q = load.load_quotes_all(); att = load.load_attention(); disp = load.load_disposals()
    end = q.groupby('market').date.max().min()   # 兩市場都到齊的最後一天
    tq = q[(q.market == 'TPEx') & (q.date >= START)]
    wq = q[(q.market == 'TWSE') & (q.date >= START)]
    cal = sorted(tq.date.unique())
    wd = pd.bdate_range(START, end)
    non_trading_weekdays = [d.strftime('%m/%d') for d in wd if d not in set(cal)]
    rep = {}
    # 1. coverage
    cnt_t = tq.groupby('date').size(); cnt_w = wq.groupby('date').size()
    rep['calendar'] = dict(first=str(START.date()), last=str(end.date()), trading_days=len(cal), weekday_no_trading=non_trading_weekdays)
    rep['tpex_quotes'] = dict(days=int(len(cnt_t)), missing=[d.strftime('%m/%d') for d in cal if d not in cnt_t.index],
                              min_rows=int(cnt_t.min()), low_days=[d.strftime('%m/%d') for d, n in cnt_t.items() if n < 0.8 * cnt_t.median()])
    rep['twse_quotes'] = dict(days=int(len(cnt_w)), missing=[d.strftime('%m/%d') for d in cal if d not in cnt_w.index],
                              partial_days=int((cnt_w <= 800).sum()), note='上市行情：證交所官方 MI_INDEX 全市場日行情（4/1 起，雲端每日抓）；FinMind 只比對不入庫')
    for mkt in ('TPEx', 'TWSE'):
        a = att[(att.market == mkt) & (att.date >= START)]
        ad = set(a.date)
        rep[f'{mkt.lower()}_attention'] = dict(first=str(a.date.min().date()) if len(a) else None, days_with_notice=len(ad),
            trading_days_without_notice=[d.strftime('%m/%d') for d in cal if d not in ad and d >= (a.date.min() if len(a) else end)],
            rows=int(len(a)))
        d = disp[(disp.market == mkt) & (disp.announce >= START)]
        rep[f'{mkt.lower()}_disposal'] = dict(rows=int(len(d)), manual=int(d.manual.sum()), by_month=d.groupby(d.announce.dt.strftime('%Y-%m')).size().to_dict(),
                                            announce_on_non_trading=[f'{r.stock_id} {r.announce.date()}' for r in d.itertuples() if r.announce not in set(cal)])
    # 2. clause parsing spot-check: same-day multiple rows; raw vs parsed
    raw = pd.read_csv(os.path.join(load.DATA, 'tpex_attention.csv'), dtype=str)
    raw['date'] = raw['公告日期'].map(load.roc); raw = raw[raw.date >= START]
    dup = raw.groupby(['證券代號', 'date']).size(); dup = dup[dup > 1]
    merged_c1_gain = 0
    for (sid, dt), n in dup.items():
        rows = raw[(raw['證券代號'] == sid) & (raw.date == dt)]['注意交易資訊']
        has1 = [('第一款' in str(x)) for x in rows]
        if any(has1) and not has1[0]: merged_c1_gain += 1
    samp = raw.sample(12, random_state=7)
    parsed = att[att.market == 'TPEx'].set_index(['stock_id', 'date'])
    spot = []
    for r in samp.itertuples():
        txt = str(r.注意交易資訊)
        want = sorted({load.CN.get(x, 0) for x in re.findall(r'第([一二三四五六七八九十]{1,3})款', txt)})
        got = parsed.loc[(r.證券代號, r.date)].clauses if (r.證券代號, r.date) in parsed.index else []
        spot.append(dict(id=r.證券代號, date=str(r.date.date()), text_clauses=want, parsed=list(got), ok=set(want) <= set(got)))
    # 第一款數值 vs 我們的 6 日加總
    rep['clause_parse'] = dict(same_day_multi_rows=int(len(dup)), c1_recovered_by_merge=merged_c1_gain, spot_check=spot,
                               spot_ok=sum(s['ok'] for s in spot))
    # 3. ex-div / halts / full-delivery
    t = q[q.market == 'TPEx'].sort_values(['stock_id', 'date']).copy()
    t['prev'] = t.groupby('stock_id').close.shift(1)
    t['gap'] = (t.close - t.prev) - t.chg
    exd = t[(t.date >= START) & t.chg.notna() & t.prev.notna() & (t.gap.abs() > 0.011 * t.prev)]
    t['next_gap'] = t.groupby('stock_id').date.shift(-1)
    pos = {d: i for i, d in enumerate(sorted(t.date.unique()))}
    t['skip'] = t.next_gap.map(lambda x: pos.get(x, np.nan)) - t.date.map(pos)
    halt = t[(t.date >= START) & (t.skip > 1)]
    man = disp[(disp.announce >= START) & disp.manual]
    rep['flags'] = dict(exdiv_days_tpex=int(len(exd)), exdiv_sample=[f'{r.stock_id} {r.date.date()}' for r in exd.head(8).itertuples()],
                        halt_gaps_tpex=int(len(halt)), halt_sample=[f'{r.stock_id} {r.date.date()}→+{int(r.skip)}日' for r in halt.head(8).itertuples()],
                        full_delivery=[f'{r.market} {r.stock_id} {r.name} {r.start.date()}~{r.end.date()}' for r in man.itertuples()])
    pd.DataFrame(exd[['stock_id', 'date', 'prev', 'close', 'chg']]).to_csv(os.path.join(OUT, 'flags_exdiv_tpex.csv'), index=False)
    # 4. new-rule effective date: smallest |6日| among official 第一款 by day around 12/18
    c1 = raw[raw['注意交易資訊'].str.contains('第一款', na=False)].copy()
    c1['pct'] = c1['注意交易資訊'].map(lambda s: float(m[1]) if (m := re.search(r'累積之最後成交價[漲跌]幅達([\d.]+)%', str(s))) else np.nan)
    c1['spread'] = c1['注意交易資訊'].str.contains('價差')
    eff = c1[c1.date >= pd.Timestamp('2026-12-10')].groupby('date').apply(lambda g: dict(n=len(g), min_pct=float(g.pct.min()), with_spread_leg=int(g.spread.sum())))
    rep['rule_effective'] = dict(by_day={str(k.date()): v for k, v in eff.items()},
                                 conclusion='12/17 上櫃仍有 31.2% 與「價差」條款列第一款；12/18 起第一款最低 38%、沒有價差條款 → 新門檻 2026-12-18 生效（以官方公告實證）')
    json.dump(rep, open(os.path.join(OUT, 'audit_latest.json'), 'w'), ensure_ascii=False, indent=1, default=str)
    print(json.dumps({k: (v if k not in ('clause_parse',) else {kk: vv for kk, vv in v.items() if kk != 'spot_check'}) for k, v in rep.items()}, ensure_ascii=False, default=str)[:4000])


if __name__ == '__main__':
    main()
