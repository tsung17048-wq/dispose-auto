"""盤中處置預警：在自己電腦上跑，瀏覽器看畫面（http://127.0.0.1:8765）。只用 Python 內建套件。

- 門檻：每晚 GitHub 算好的 watch.json（抓不到就用上次存的，再不行用程式附的那份）
- 報價：證交所基本市況報導即時行情（上市＋上櫃），只比對、不存檔
用法：python app.py [--port 8765] [--no-open] [--demo]   （--demo 用假報價，只為了看畫面）
"""
import argparse, datetime as dt, json, os, random, sys, threading, time, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import evaluate as EV, quotes as Q

SRC = 'https://raw.githubusercontent.com/tsung17048-wq/dispose-auto/main/dispose/data/app/watch.json'
CACHE = os.path.join(HERE, 'watch.json')
TPE = dt.timezone(dt.timedelta(hours=8))
S = dict(watch=None, quotes={}, err=None, last_ok=None, log=[], level={}, src=None, demo=False)
LOCK = threading.Lock()


def now(): return dt.datetime.now(TPE)


def valid(w): return isinstance(w, dict) and w.get('next_day') and w.get('stocks')


def load_watch():
    """GitHub 和本機兩份取資料日較新的。"""
    best, src = None, None
    try:
        w = json.load(open(CACHE, encoding='utf-8'))
        if valid(w): best, src = w, '本機'
    except Exception: pass
    try:
        with urllib.request.urlopen(SRC, timeout=20) as r: raw = r.read()
        w = json.loads(raw)
        if valid(w) and (best is None or (w['next_day'], w.get('built', '')) >= (best['next_day'], best.get('built', ''))):
            best, src = w, 'GitHub'
            tmp = CACHE + '.tmp'
            with open(tmp, 'wb') as f: f.write(raw)
            os.replace(tmp, CACHE)
    except Exception as e: print('抓 GitHub 門檻失敗，用本機的：', e)
    with LOCK:
        if best and (S['watch'] is None or best['next_day'] != S['watch']['next_day']):
            S['quotes'].clear(); S['level'].clear(); S['log'].clear()
        if best: S['watch'], S['src'] = best, src


def is_today(w): return bool(w) and w['next_day'] == now().strftime('%Y-%m-%d')


def universe(w):
    """要看的股票：候選股＋今天第十三款名單。"""
    u = {r['id']: r['market'] for r in w['stocks']}
    for r in w.get('d13', {}).get('hit', []): u.setdefault(r['id'], r['market'])
    return list(u.items())


def note_change(rec, q, e):
    """狀態升級才記一筆（同一檔降回去再升上來會再記）。"""
    old = S['level'].get(rec['id']); S['level'][rec['id']] = e['level']
    if e['level'] >= 1 and e['level'] > (old or 0):
        S['log'].insert(0, dict(t=q.get('time') or now().strftime('%H:%M:%S'), id=rec['id'], name=rec['name'], level=e['level'], state=e['state'], px=q['px'], now=e.get('now_text', '')))
        del S['log'][200:]


def apply(rows):
    with LOCK:
        w = S['watch']; recs = {r['id']: r for r in w['stocks']}; day = w['next_day'].replace('-', '')
        for n in rows:
            q = Q.merge(S['quotes'].get(n['id']), n); S['quotes'][n['id']] = q
            if n['id'] in recs and q['date'] == day: note_change(recs[n['id']], q, EV.evaluate(recs[n['id']], q['px'], q['vol'], q['ref']))
        S['last_ok'] = now().strftime('%H:%M:%S'); S['err'] = None


def demo_rows(chunk):
    recs = {r['id']: r for r in S['watch']['stocks']}; out = []
    for sid, _ in chunk:
        r = recs.get(sid)
        if not r: continue
        old = S['quotes'].get(sid); px = (old or {}).get('px') or r['close']
        px = min(r['limit_up'], max(r['limit_dn'], px * (1 + random.gauss(0.001, 0.008))))
        t = EV_tick(px); out.append(dict(id=sid, date=S['watch']['next_day'].replace('-', ''), time=now().strftime('%H:%M:%S'), px=round(round(px / t) * t, 2), ref=r['close'], up=r['limit_up'],
                        dn=r['limit_dn'], high=None, low=None, bid=None, ask=None, vol=((old or {}).get('vol') or 0) + int((r['vol'] or 0) * random.random() * .05)))
    return out


def EV_tick(p): return 0.01 if p < 10 else 0.05 if p < 50 else 0.1 if p < 100 else 0.5 if p < 500 else 1 if p < 1000 else 5


def poller():
    last_load = 0; wait = Q.GAP
    while True:
        try:
            t = now(); hm = t.strftime('%H:%M')
            if time.time() - last_load > (600 if not is_today(S['watch']) else 1800): load_watch(); last_load = time.time()
            if not S['watch']: S['err'] = '沒有門檻資料'; time.sleep(30); continue
            u = universe(S['watch'])
            for i in range(0, len(u), Q.BATCH):
                chunk = u[i:i + Q.BATCH]
                apply(demo_rows(chunk) if S['demo'] else Q.fetch(chunk)); wait = Q.GAP
                time.sleep(0.2 if S['demo'] else Q.GAP)
            # 盤中一直抓；盤外 5 分鐘看一次
            if not S['demo'] and not (t.weekday() < 5 and '08:59' <= hm <= '13:36'): time.sleep(300 if not '08:50' <= hm < '08:59' else 20)
        except Exception as e:
            print(now().strftime('%H:%M:%S'), type(e).__name__, e)
            S['err'] = '證交所即時行情站連不上或暫時擋住查詢，已放慢'; wait = min(wait * 2, 120); time.sleep(wait)   # 被擋就放慢


def state():
    with LOCK:
        w = S['watch']
        if not w: return dict(ready=False, err=S['err'])
        live = is_today(w) or S['demo']; day = w['next_day'].replace('-', ''); h13 = {r['id']: r for r in w.get('d13', {}).get('hit', [])}; rows = []
        for r in w['stocks']:
            q = S['quotes'].get(r['id']); fresh = bool(q and q['date'] == day)
            e = EV.evaluate(r, q['px'], q['vol'], q['ref']) if fresh else EV.evaluate(r, None)
            if not fresh: e['state'] = '等待報價'
            rows.append(dict(id=r['id'], name=r['name'], market=r['market'], close=r['close'], px=q['px'] if fresh else None, est=bool(fresh and q.get('est')), time=q['time'] if fresh else None,
                             chg=(q['px'] / q['ref'] - 1) * 100 if fresh and q['px'] and q['ref'] else None, vol=q['vol'] if fresh else None, limit_up=r['limit_up'], limit_dn=r['limit_dn'],
                             trig=bool(r['trig1'] or r['trig18']), trig18=r['trig18'], min_days=r['min_days'], in10=r['in10'], in30=r['in30'], c1_streak=r['c1_streak'], c18_streak=r['c18_streak'],
                             s5=r['s5'] * 100, days_if=r['days_if'], in_jail=r['in_jail'], verdict=r['verdict'], always=r['always'], table=r['table'], vol3=r['vol3'], vol4=r['vol4'],
                             recent=r['recent'], d13=r['id'] in h13, **e))
        d13 = dict(w.get('d13', {})); d13['hit'] = [dict(r, in_list=True) for r in d13.get('hit', [])]
        return dict(ready=True, live=live, demo=S['demo'], today=now().strftime('%Y-%m-%d'), clock=now().strftime('%H:%M:%S'), asof=w['asof'], next_day=w['next_day'], built=w.get('built'), src=S['src'],
                    err=S['err'], last_ok=S['last_ok'], rows=rows, d13=d13, log=S['log'][:200], n_quotes=sum(1 for q in S['quotes'].values() if q['date'] == day))


class H(BaseHTTPRequestHandler):
    FILES = {'/': ('index.html', 'text/html'), '/panel.css': ('panel.css', 'text/css'), '/panel.js': ('panel.js', 'text/javascript')}

    def do_GET(self):
        p = self.path.split('?')[0]
        if p == '/state': body, ct = json.dumps(state(), ensure_ascii=False).encode(), 'application/json'
        elif p in self.FILES: body, ct = open(os.path.join(HERE, self.FILES[p][0]), 'rb').read(), self.FILES[p][1]
        else: self.send_error(404); return
        self.send_response(200); self.send_header('Content-Type', ct + '; charset=utf-8'); self.send_header('Cache-Control', 'no-store'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)

    def log_message(self, *a): pass


def main():
    a = argparse.ArgumentParser(); a.add_argument('--port', type=int, default=8765); a.add_argument('--no-open', action='store_true'); a.add_argument('--demo', action='store_true'); a = a.parse_args()
    S['demo'] = a.demo; url = f'http://127.0.0.1:{a.port}'
    try: srv = ThreadingHTTPServer(('127.0.0.1', a.port), H)
    except OSError:
        print('已經在跑了，直接開畫面：', url); a.no_open or webbrowser.open(url); return
    load_watch(); threading.Thread(target=poller, daemon=True).start()
    print('盤中處置預警執行中：', url, '\n關掉這個視窗就會停止。')
    if not a.no_open: webbrowser.open(url)
    try: srv.serve_forever()
    except KeyboardInterrupt: pass


if __name__ == '__main__': main()
