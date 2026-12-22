"""證交所「基本市況報導」即時行情（mis.twse.com.tw，上市＋上櫃都有）。不用帳號密碼。只供畫面比對，不存檔、不入庫。"""
import json, ssl, time, urllib.parse, urllib.request
URL = 'https://mis.twse.com.tw/stock/api/getStockInfo.jsp?json=1&delay=0&ex_ch='
BATCH = 50          # 一次查幾檔
GAP = 2.0           # 兩次查詢至少隔幾秒（官網限制約每 5 秒 3 次）
CTX = ssl.create_default_context()
CTX.verify_flags &= ~getattr(ssl, 'VERIFY_X509_STRICT', 0)   # Python 3.13 起的嚴格格式檢查會誤擋證交所憑證；憑證鏈與網域仍照常驗證


def num(x):
    try: v = float(x)
    except (TypeError, ValueError): return None
    return v if v > 0 else None


def parse(row):
    """官方一列 → 價、量。兩筆撮合之間 z 會是「-」，這時 px=None，由 merge() 沿用上一個成交價。"""
    first = lambda s: num((s or '').split('_')[0])
    v = row.get('v')
    return dict(id=row.get('c'), date=row.get('d'), time=row.get('t'), px=num(row.get('z')), ref=num(row.get('y')), up=num(row.get('u')), dn=num(row.get('w')),
                high=num(row.get('h')), low=num(row.get('l')), bid=first(row.get('b')), ask=first(row.get('a')), vol=None if v in (None, '', '-') else float(v))


def merge(old, new):
    """沒有新成交價時沿用同一天的上一個；都沒有但今天已有成交量，就用最佳買／賣價暫代並標記 est。"""
    new['est'] = False
    if new['px'] is None and new['vol']:
        if old and old.get('px') and old.get('date') == new['date'] and not old.get('est'): new['px'] = old['px']
        else: new['px'] = new['bid'] or new['ask']; new['est'] = new['px'] is not None
    return new


def fetch(stocks):
    """stocks=[(代號, 市場)]，最多 BATCH 檔。連不上或官網回錯誤會丟例外。"""
    ch = '|'.join(f"{'tse' if m == 'TWSE' else 'otc'}_{s}.tw" for s, m in stocks)
    req = urllib.request.Request(URL + urllib.parse.quote(ch), headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=15, context=CTX) as r: j = json.loads(r.read().decode('utf-8'))
    if j.get('rtcode') != '0000': raise RuntimeError(f"官網回應 {j.get('rtcode')} {j.get('rtmessage')}")
    return [parse(x) for x in j.get('msgArray', []) if x.get('c')]
