"""官方（證交所 MI_INDEX）vs FinMind 已存檔的上市行情，逐日逐檔比對。FinMind 只比對、不入庫。
輸出 reports/finmind_compare.json。"""
import sys, json
sys.path.insert(0, '/mnt/project-files/dispose/engine')
import load, pandas as pd
o = load.load_twse_official(); f = load.load_finmind_quotes()
m = o.merge(f, on=['date', 'stock_id'], suffixes=('_o', '_f'))
res = dict(official_rows=len(o), official_days=int(o.date.nunique()), official_from=str(o.date.min().date()), official_to=str(o.date.max().date()),
           finmind_rows=len(f), overlap=len(m))
for k, tol in (('close', 0.001), ('open', 0.001), ('high', 0.001), ('low', 0.001), ('volume', 0.5), ('chg', 0.001)):
    d = (m[k + '_o'] - m[k + '_f']).abs()
    ok = d <= tol
    res[k + '_match'] = round(float(ok.mean()) * 100, 2)
    bad = m[~ok][['date', 'stock_id', k + '_o', k + '_f']].head(8)
    res[k + '_examples'] = [[str(r[0].date()), r[1], r[2], r[3]] for r in bad.itertuples(index=False)]
json.dump(res, open('/mnt/project-files/dispose/reports/finmind_compare.json', 'w'), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in res.items() if 'examples' not in k}, ensure_ascii=False))
