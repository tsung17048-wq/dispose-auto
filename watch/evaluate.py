"""盤中判斷：把昨晚算好的逐檔位表（watch.json）和現在的價、量比對。規則不在這裡重算，全部來自 rule_engine 的結果。

狀態 level：
  4 現在收盤就進處置   3 接近進處置（價差 2% 內，或量到 80%）
  2 現在收盤就列注意   1 接近列注意   0 其他
"""
NEAR = 0.02        # 價格離門檻 2% 以內算接近
NEAR_VOL = 0.8     # 爆量路徑：價格已符合、量到門檻八成算接近
CN = '零一二三四五六七八九十'


def at(rec, px):
    """px 落在哪一段：回傳 (只看價格就成立的款別, 第三四款的價格條件是否成立)。超出漲跌停取最近一段。"""
    t = rec.get('table') or []
    if not t: return set(), False
    best = min(t, key=lambda s: 0 if s[0] - 1e-9 <= px <= s[1] + 1e-9 else min(abs(px - s[0]), abs(px - s[1])))
    return set(best[2]), bool(best[3])


def _hit(cl, rec):
    return bool((rec['trig1'] and 1 in cl) or (rec['trig18'] and any(1 <= c <= 8 for c in cl)))


def _nearest(rec, px, want):
    """離現價最近、會成立的檔位（往上、往下都找）。"""
    out = None
    for lo, hi, cl, ok in rec.get('table') or []:
        if not want(set(cl)): continue
        x = lo if lo > px else hi if hi < px else px
        if out is None or abs(x - px) < abs(out - px): out = x
    return out


def names(cl): return '、'.join('第' + CN[c] + '款' for c in sorted(cl))


def evaluate(rec, px, vol=None, ref=None):
    """rec=watch.json 的一檔；px=現價；vol=累積成交量（張）；ref=今天的參考價。"""
    if px is None: return dict(level=0, state='還沒成交', now=[], target=None, dist=None, vol_need=None, vol_pct=None, exdiv=False)
    exdiv = bool(ref and abs(ref - rec['close']) > 1e-6)     # 參考價≠昨收：除權息／減資，門檻要重算，不下判斷
    cl, ok34 = at(rec, px)
    v3, v4 = rec.get('vol3'), rec.get('vol4'); vs = [v for v in (v3, v4) if v]
    if ok34 and vol is not None:
        if v3 and vol >= v3: cl.add(3)
        if v4 and vol >= v4: cl.add(4)
    need = min(vs) if ok34 and vs else None
    vp = vol / need if need and vol is not None else None
    can = rec['trig1'] or rec['trig18']
    p_d = _nearest(rec, px, lambda c: _hit(c, rec)) if can else None
    p_n = _nearest(rec, px, bool)
    near = lambda t: t is not None and abs(t / px - 1) <= NEAR + 1e-9
    volnear = vp is not None and vp >= NEAR_VOL
    if exdiv: lv, st = 0, '除權息或減資，門檻不適用'
    elif _hit(cl, rec): lv, st = 4, '現在收盤就進處置'
    elif can and (near(p_d) or (rec['trig18'] and volnear)): lv, st = 3, '接近進處置'
    elif cl: lv, st = 2, '現在收盤就列注意'
    elif near(p_n) or volnear: lv, st = 1, '接近列注意'
    else: lv, st = 0, ''
    tgt = p_d if p_d is not None else p_n
    return dict(level=lv, state=st, now=sorted(cl), now_text=names(cl), target=tgt, target_kind='處置' if p_d is not None else '注意' if p_n is not None else None,
                dist=None if tgt is None else round(tgt / px - 1, 4), vol_need=need, vol_pct=None if vp is None else round(vp, 3), exdiv=exdiv)
