"""Refresh FinMind daily prices for TWSE candidate stocks (cloud can't reach www.twse for history).
Candidates: today's |change|>=4%, official near-disposal list, active disposals, stocks noticed in the last 30 days."""
import os, sys, json, time, glob, datetime as dt, requests
DATA = '/mnt/project-files/dispose/data'; LIVE = f'{DATA}/live'; OUT = f'{DATA}/finmind'
os.makedirs(OUT, exist_ok=True)
def jl(n):
    try: return json.load(open(f'{LIVE}/{n}_latest.json'))
    except Exception: return []
cand = set()
for r in jl('twse_quotes'):
    try:
        c = float(r['ClosingPrice']); ch = float(r['Change'])
        if len(r['Code']) == 4 and abs(ch / (c - ch)) >= 0.04: cand.add(r['Code'])
    except Exception: pass
cand |= {r['Code'] for r in jl('twse_notetrans') if r.get('Code')}
cand |= {r['Code'] for r in jl('twse_punish') if len(r.get('Code', '')) == 4}
for f in sorted(glob.glob(f'{LIVE}/twse_notice_2*.json'))[-30:]:
    cand |= {r['Code'] for r in json.load(open(f)) if len(r.get('Code', '')) == 4}
# 新制（8/10 起）所有上市處置股：統計表要完整的處置前後行情
try:
    import csv
    for r in csv.DictReader(open(f'{DATA}/twse_punish.csv', encoding='utf-8')):
        c = str(r.get('證券代號', '')).strip()
        if len(c) == 4 and c.isdigit(): cand.add(c)
except Exception as e: print('punish list', e)
for f in sorted(glob.glob(f'{LIVE}/twse_punish_2*.json')):
    cand |= {r['Code'] for r in json.load(open(f)) if len(r.get('Code', '')) == 4}
cand |= set(sys.argv[1:])
today = dt.date.today().isoformat()
start = (dt.date.today() - dt.timedelta(days=180)).isoformat()
n = 0
def _cov(sid):
    try: return min(x['date'] for x in json.load(open(f'{OUT}/{sid}.json')))
    except Exception: return '9999'
for sid in sorted(cand, key=lambda s: (_cov(s) <= '2026-07-15', s)):   # 先補沒有 7 月中以前資料的
    f = f'{OUT}/{sid}.json'
    if os.path.exists(f) and dt.date.fromtimestamp(os.path.getmtime(f)).isoformat() == today: continue
    r = requests.get('https://api.finmindtrade.com/api/v4/data', params=dict(dataset='TaiwanStockPrice', data_id=sid, start_date=start), timeout=30)
    j = r.json()
    if j.get('status') != 200: print('stop', sid, j.get('msg'), flush=True); break
    old = []
    if os.path.exists(f):
        try: old = json.load(open(f))
        except Exception: pass
    merged = {x['date']: x for x in old}; merged.update({x['date']: x for x in j['data']})
    json.dump([merged[k] for k in sorted(merged)], open(f, 'w')); n += 1
    time.sleep(1.5)
print('updated', n, 'of', len(cand), flush=True)
