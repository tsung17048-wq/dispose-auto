"""python test_watch.py：檢查盤中判斷與報價解析（不連網）。"""
import evaluate as EV, quotes as Q
R = dict(id='1', close=100, trig1=True, trig18=False, vol3=1000, vol4=2000, limit_up=110, limit_dn=90,
         table=[[90, 104.5, [], False], [105, 107.5, [], True], [108, 110, [1], True]])
def lv(px, vol=0, ref=100, **k): return EV.evaluate({**R, **k}, px, vol, ref)['level']
assert lv(100) == 0
assert lv(106) == 3 and lv(108) == 4 and lv(110) == 4          # 108 離 106 不到 2%
assert lv(105, 1500) == 2                                      # 第三款成立但只差第一款才處置 → 列注意（離 108 超過 2%）
assert lv(105, 1500, trig18=True) == 4 and lv(105, 850, trig18=True) == 3
assert lv(108, trig1=False) == 2 and lv(107, trig1=False) == 1
assert lv(108, ref=95) == 0 and EV.evaluate(R, 108, 0, 95)['exdiv']
assert EV.evaluate(R, None)['level'] == 0
raw = dict(c='2330', d='20261222', t='10:00:00', z='-', y='100.00', u='110.00', w='90.00', b='101.00_100.50_', a='101.50_', v='123')
q = Q.merge(None, Q.parse(raw)); assert q['px'] == 101 and q['est'] and q['vol'] == 123
q2 = Q.merge(None, Q.parse({**raw, 'z': '101.50'})); assert q2['px'] == 101.5 and not q2['est']
assert Q.merge(q2, Q.parse(raw))['px'] == 101.5                 # 沒新成交 → 沿用上一個成交價
assert Q.merge(q2, Q.parse({**raw, 'd': '20261223', 'v': '-', 'b': '-'}))['px'] is None   # 換日不沿用
print('OK')
