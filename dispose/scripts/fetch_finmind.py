import sys, os, time, json, requests
sys.path.insert(0, '/mnt/project-files/dispose/engine'); import load
OUT = '/mnt/project-files/dispose/data/finmind'
ids = sorted(set(load.load_disposals().stock_id) | set(sys.argv[1:]))
for sid in ids:
    f = os.path.join(OUT, f'{sid}.json')
    if os.path.exists(f): continue
    for k in range(3):
        r = requests.get('https://api.finmindtrade.com/api/v4/data', params=dict(dataset='TaiwanStockPrice', data_id=sid, start_date='2024-09-01', end_date='2026-12-18'), timeout=30)
        j = r.json()
        if j.get('status') == 200: json.dump(j['data'], open(f, 'w')); break
        print(sid, j.get('msg'), flush=True); time.sleep(120)
    time.sleep(1)
print('done', flush=True)
