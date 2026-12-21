"""櫃買三大法人每日買賣超 → wide DataFrame (股數)。data/tpex_insti/i_YYYYMMDD.json"""
import os, glob, json, pandas as pd
D = os.path.join(os.path.dirname(__file__), '..', 'data', 'tpex_insti')
def load_insti():
    rows = []
    for f in sorted(glob.glob(os.path.join(D, 'i_*.json'))):
        dt = pd.Timestamp(os.path.basename(f)[2:10])
        js = json.load(open(f))
        for r in js['tables'][0]['data']:
            n = lambda k: float(str(r[k]).replace(',', '') or 0)
            rows.append((dt, r[0].strip(), n(10), n(13), n(22), n(23)))
    df = pd.DataFrame(rows, columns=['date', 'stock_id', 'foreign', 'trust', 'dealer', 'total'])
    return {k: df.pivot_table(index='date', columns='stock_id', values=k) for k in ['foreign', 'trust', 'dealer', 'total']}
